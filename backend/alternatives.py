"""Conservative structural alternatives evidence storage and comparison."""

from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

import bindings
import components
import paths
from access import WRITE, audit, membership, transaction
from contracts import Wire
from fastapi import APIRouter, HTTPException, Request
from psycopg.types.json import Jsonb
from pydantic import Field, StrictBool, StrictFloat, StrictInt, model_validator

LIMITATIONS_ALTERNATIVES = (
    "MechDex includes no built-in finite-element solver. External simulation evidence must be independently produced "
    "with matching load cases, restraints, analysis type, material properties, and verified convergence. "
    "Mass reduction alone never implies structural adequacy; human engineering review is required with no code certification."
)

router = APIRouter(prefix="/api/projects/{project}")
Text = Annotated[str, Field(min_length=1, max_length=500, pattern=r"\S")]


class StructuralEvidenceInput(Wire):
    variant_role: Literal["baseline", "candidate"]
    material_id: UUID | None = None
    evidence_source: Literal["imported_external", "geometry_only"]
    solver_name: Annotated[str | None, Field(max_length=120)] = None
    solver_version: Annotated[str | None, Field(max_length=60)] = None
    analysis_type: Annotated[str | None, Field(max_length=80)] = None
    load_case_id: Annotated[str | None, Field(max_length=80)] = None
    load_magnitude_n: StrictFloat | None = Field(default=None, gt=0, le=1e9)
    load_direction: Annotated[str | None, Field(max_length=80)] = None
    boundary_conditions: Annotated[str | None, Field(max_length=300)] = None
    mesh_elements: StrictInt | None = Field(default=None, gt=0, le=100_000_000)
    convergence_verified: StrictBool = False
    convergence_note: Annotated[str | None, Field(max_length=300)] = None
    max_von_mises_mpa: StrictFloat | None = Field(default=None, ge=0, le=1e7)
    max_displacement_mm: StrictFloat | None = Field(default=None, ge=0, le=1e6)
    reference: Text
    request_key: UUID | None = None

    @model_validator(mode="after")
    def validate_source_fields(self) -> StructuralEvidenceInput:
        if self.evidence_source == "imported_external":
            required = (
                self.solver_name,
                self.analysis_type,
                self.load_case_id,
                self.load_magnitude_n,
                self.load_direction,
                self.boundary_conditions,
                self.mesh_elements,
                self.max_von_mises_mpa,
                self.max_displacement_mm,
            )
            if any(
                v is None or (isinstance(v, str) and not v.strip()) for v in required
            ):
                raise ValueError(
                    "Imported external simulation evidence requires solver, analysis_type, load_case_id, "
                    "load_magnitude_n, load_direction, boundary_conditions, mesh_elements, max_von_mises_mpa, and max_displacement_mm."
                )
        return self


class StructuralEvidenceRecord(Wire):
    id: UUID
    seq: int
    project_id: UUID
    model_id: UUID
    revision_id: UUID
    revision_number: int
    model_name: str
    variant_role: Literal["baseline", "candidate"]
    cad_volume_mm3: float
    material_id: UUID | None = None
    material_name: str | None = None
    density_g_cm3: float | None = None
    yield_strength_mpa: float | None = None
    cad_mass_kg: float | None = None
    evidence_source: Literal["imported_external", "geometry_only"]
    solver_name: str | None = None
    solver_version: str | None = None
    analysis_type: str | None = None
    load_case_id: str | None = None
    load_magnitude_n: float | None = None
    load_direction: str | None = None
    boundary_conditions: str | None = None
    mesh_elements: int | None = None
    convergence_verified: bool
    convergence_note: str | None = None
    max_von_mises_mpa: float | None = None
    max_displacement_mm: float | None = None
    evidence_digest: str
    reference: str
    author: UUID
    created: datetime


class StructuralComparisonReport(Wire):
    project_id: UUID
    baseline: StructuralEvidenceRecord
    candidate: StructuralEvidenceRecord
    comparison_status: Literal[
        "comparable_review_required",
        "simulation_evidence_required",
        "incompatible_evidence",
    ]
    summary: str
    missing_inputs: list[str]
    incompatibility_reasons: list[str]
    mass_status: Literal["computed_from_sourced_density", "unknown_missing_density"]
    mass_delta_kg: float | None = None
    mass_change_pct: float | None = None
    stress_delta_mpa: float | None = None
    displacement_delta_mm: float | None = None
    baseline_safety_factor: float | None = None
    candidate_safety_factor: float | None = None
    review_required: bool = True
    limitations: str = LIMITATIONS_ALTERNATIVES


def _norm(s: str | None) -> str:
    return " ".join((s or "").strip().lower().split())


def _cad_volume_for_revision(db, revision_id: UUID) -> float:
    row = db.execute(
        "SELECT COALESCE(SUM((properties->>'volume')::double precision), 0.0) AS vol FROM occurrences WHERE revision_id=%s",
        (revision_id,),
    ).fetchone()
    return float(row["vol"] or 0.0)


_SE_COLS = """se.id, se.seq, se.project_id, se.model_id, se.revision_id, se.variant_role,
 se.material_id, se.evidence_source, se.solver_name, se.solver_version, se.analysis_type,
 se.load_case_id, se.load_magnitude_n, se.load_direction, se.boundary_conditions,
 se.mesh_elements, se.convergence_verified, se.convergence_note, se.max_von_mises_mpa,
 se.max_displacement_mm, se.evidence_digest, se.reference, se.author, se.created"""


def _fetch_evidence_record(
    db, project: UUID, evidence_id: UUID
) -> StructuralEvidenceRecord:
    row = components.require(
        db.execute(
            f"""SELECT {_SE_COLS}, r.number AS revision_number, m.name AS model_name,
               em.name AS material_name, em.density_g_cm3, em.yield_strength_mpa
               FROM structural_evidence se
               JOIN revisions r ON r.id=se.revision_id
               JOIN models m ON m.id=se.model_id
               LEFT JOIN engineering_materials em ON em.id=se.material_id
               WHERE se.project_id=%s AND se.id=%s""",
            (project, evidence_id),
        ).fetchone()
    )
    vol = _cad_volume_for_revision(db, row["revision_id"])
    density = row["density_g_cm3"]
    mass_kg = (
        round((vol / 1000.0) * float(density) / 1000.0, 9)
        if density is not None
        else None
    )
    return StructuralEvidenceRecord(
        **row,
        cad_volume_mm3=round(vol, 9),
        cad_mass_kg=mass_kg,
    )


def evaluate_comparison(
    project: UUID,
    base: StructuralEvidenceRecord,
    cand: StructuralEvidenceRecord,
) -> StructuralComparisonReport:
    if (
        base.cad_mass_kg is not None
        and cand.cad_mass_kg is not None
        and base.cad_mass_kg > 0
    ):
        mass_status: Literal[
            "computed_from_sourced_density", "unknown_missing_density"
        ] = "computed_from_sourced_density"
        mass_delta_kg: float | None = round(cand.cad_mass_kg - base.cad_mass_kg, 9)
        mass_change_pct: float | None = round(
            ((cand.cad_mass_kg - base.cad_mass_kg) / base.cad_mass_kg) * 100.0, 4
        )
    else:
        mass_status = "unknown_missing_density"
        mass_delta_kg = None
        mass_change_pct = None

    missing: list[str] = []
    for label, rec in (("baseline", base), ("candidate", cand)):
        if rec.evidence_source != "imported_external":
            missing.append(
                f"{label}: imported external simulation evidence missing (geometry only)"
            )
        if rec.density_g_cm3 is None:
            missing.append(f"{label}: sourced material density missing")
        if rec.yield_strength_mpa is None:
            missing.append(f"{label}: sourced material yield_strength_mpa missing")

    if (
        base.evidence_source != "imported_external"
        or cand.evidence_source != "imported_external"
    ):
        return StructuralComparisonReport(
            project_id=project,
            baseline=base,
            candidate=cand,
            comparison_status="simulation_evidence_required",
            summary="Simulation evidence required: imported external FEA evidence is absent for one or both variants. Mass difference alone never establishes structural adequacy.",
            missing_inputs=missing,
            incompatibility_reasons=[],
            mass_status=mass_status,
            mass_delta_kg=mass_delta_kg,
            mass_change_pct=mass_change_pct,
        )

    incomp: list[str] = []
    if _norm(base.analysis_type) != _norm(cand.analysis_type):
        incomp.append(
            f"Analysis types differ ({base.analysis_type!r} vs {cand.analysis_type!r})."
        )
    if _norm(base.load_case_id) != _norm(cand.load_case_id):
        incomp.append(
            f"Load cases differ ({base.load_case_id!r} vs {cand.load_case_id!r})."
        )
    if (
        base.load_magnitude_n is None
        or cand.load_magnitude_n is None
        or not math.isclose(
            base.load_magnitude_n, cand.load_magnitude_n, rel_tol=1e-6, abs_tol=1e-6
        )
    ):
        incomp.append(
            f"Applied load magnitudes differ ({base.load_magnitude_n} N vs {cand.load_magnitude_n} N)."
        )
    if _norm(base.load_direction) != _norm(cand.load_direction):
        incomp.append(
            f"Load directions differ ({base.load_direction!r} vs {cand.load_direction!r})."
        )
    if _norm(base.boundary_conditions) != _norm(cand.boundary_conditions):
        incomp.append("Boundary conditions / supports differ between variants.")
    if not base.convergence_verified or not cand.convergence_verified:
        incomp.append("Mesh or solver convergence is not verified on both variants.")
    if base.yield_strength_mpa is None or cand.yield_strength_mpa is None:
        incomp.append(
            "Material yield strength is required on both variants to compare stress safety factors."
        )

    if incomp:
        return StructuralComparisonReport(
            project_id=project,
            baseline=base,
            candidate=cand,
            comparison_status="incompatible_evidence",
            summary="Incompatible simulation evidence: structural comparison withheld because load conditions, supports, analysis assumptions, convergence, or material limits do not match.",
            missing_inputs=missing,
            incompatibility_reasons=incomp,
            mass_status=mass_status,
            mass_delta_kg=mass_delta_kg,
            mass_change_pct=mass_change_pct,
        )

    if (
        base.max_von_mises_mpa is None
        or cand.max_von_mises_mpa is None
        or base.max_displacement_mm is None
        or cand.max_displacement_mm is None
        or base.yield_strength_mpa is None
        or cand.yield_strength_mpa is None
    ):
        raise ValueError("Missing comparable stress, displacement, or yield limit.")
    stress_delta = round(cand.max_von_mises_mpa - base.max_von_mises_mpa, 9)
    disp_delta = round(cand.max_displacement_mm - base.max_displacement_mm, 9)
    sf_base = (
        round(base.yield_strength_mpa / base.max_von_mises_mpa, 6)
        if base.max_von_mises_mpa > 1e-12
        else None
    )
    sf_cand = (
        round(cand.yield_strength_mpa / cand.max_von_mises_mpa, 6)
        if cand.max_von_mises_mpa > 1e-12
        else None
    )
    return StructuralComparisonReport(
        project_id=project,
        baseline=base,
        candidate=cand,
        comparison_status="comparable_review_required",
        summary=(
            "Comparable external simulation evidence recorded under matching load case and supports. "
            "Qualified engineering review is still required before selecting a variant."
        ),
        missing_inputs=missing,
        incompatibility_reasons=[],
        mass_status=mass_status,
        mass_delta_kg=mass_delta_kg,
        mass_change_pct=mass_change_pct,
        stress_delta_mpa=stress_delta,
        displacement_delta_mm=disp_delta,
        baseline_safety_factor=sf_base,
        candidate_safety_factor=sf_cand,
    )


@router.get("/alternatives", response_model=list[StructuralEvidenceRecord])
def list_structural_evidence(
    request: Request, project: UUID
) -> list[StructuralEvidenceRecord]:
    with transaction(request) as (db, actor):
        membership(db, actor, project)
        rows = db.execute(
            f"""SELECT {_SE_COLS}, r.number AS revision_number, m.name AS model_name,
               em.name AS material_name, em.density_g_cm3, em.yield_strength_mpa
               FROM structural_evidence se
               JOIN revisions r ON r.id=se.revision_id
               JOIN models m ON m.id=se.model_id
               LEFT JOIN engineering_materials em ON em.id=se.material_id
               WHERE se.project_id=%s ORDER BY se.seq DESC LIMIT 100""",
            (project,),
        ).fetchall()
        out: list[StructuralEvidenceRecord] = []
        vols: dict[UUID, float] = {}
        for row in rows:
            rid = row["revision_id"]
            if rid not in vols:
                vols[rid] = _cad_volume_for_revision(db, rid)
            vol = vols[rid]
            dens = row["density_g_cm3"]
            mass_kg = (
                round((vol / 1000.0) * float(dens) / 1000.0, 9)
                if dens is not None
                else None
            )
            out.append(
                StructuralEvidenceRecord(
                    **row,
                    cad_volume_mm3=round(vol, 9),
                    cad_mass_kg=mass_kg,
                )
            )
        return out


@router.post(
    "/revisions/{key}/structural-evidence",
    response_model=StructuralEvidenceRecord,
    status_code=201,
)
def record_structural_evidence(
    request: Request,
    project: UUID,
    key: UUID,
    body: StructuralEvidenceInput,
) -> StructuralEvidenceRecord:
    with transaction(request) as (db, actor):
        membership(db, actor, project, WRITE, exclusive=True)
        rev = components.revision(db, project, key)
        if body.material_id is not None:
            components.require(
                db.execute(
                    "SELECT id FROM engineering_materials WHERE project_id=%s AND id=%s",
                    (project, body.material_id),
                ).fetchone()
            )
        payload = body.model_dump(mode="json", exclude={"request_key"})
        digest = hashlib.sha256(
            json.dumps(
                payload, sort_keys=True, separators=(",", ":"), allow_nan=False
            ).encode()
        ).hexdigest()
        replay_digest = paths.fingerprint([str(project), str(key), digest])
        prior = bindings.replay(
            db, actor, body.request_key, "structural_evidence", replay_digest
        )
        if prior:
            return _fetch_evidence_record(db, project, prior)
        inserted = db.execute(
            """INSERT INTO structural_evidence(
                project_id,model_id,revision_id,variant_role,material_id,evidence_source,
                solver_name,solver_version,analysis_type,load_case_id,load_magnitude_n,
                load_direction,boundary_conditions,mesh_elements,convergence_verified,
                convergence_note,max_von_mises_mpa,max_displacement_mm,evidence_digest,
                reference,raw_payload,author
               ) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
               RETURNING id""",
            (
                project,
                rev["model_id"],
                key,
                body.variant_role,
                body.material_id,
                body.evidence_source,
                body.solver_name,
                body.solver_version,
                body.analysis_type,
                body.load_case_id,
                body.load_magnitude_n,
                body.load_direction,
                body.boundary_conditions,
                body.mesh_elements,
                body.convergence_verified,
                body.convergence_note,
                body.max_von_mises_mpa,
                body.max_displacement_mm,
                digest,
                body.reference,
                Jsonb(payload),
                actor,
            ),
        ).fetchone()
        bindings.remember(
            db,
            actor,
            body.request_key,
            "structural_evidence",
            replay_digest,
            inserted["id"],
        )
        audit(db, actor, "alternatives.record", project, inserted["id"])
        return _fetch_evidence_record(db, project, inserted["id"])


@router.get("/alternatives/compare", response_model=StructuralComparisonReport)
def compare_structural_alternatives(
    request: Request,
    project: UUID,
    baseline_id: UUID,
    candidate_id: UUID,
) -> StructuralComparisonReport:
    if baseline_id == candidate_id:
        raise HTTPException(
            409, "Choose distinct baseline and candidate evidence records."
        )
    with transaction(request) as (db, actor):
        membership(db, actor, project)
        base = _fetch_evidence_record(db, project, baseline_id)
        cand = _fetch_evidence_record(db, project, candidate_id)
        return evaluate_comparison(project, base, cand)
