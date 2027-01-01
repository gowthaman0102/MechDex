"""Traceable model-derived bill of materials, sourced materials, and safe CSV export."""

from __future__ import annotations

import csv
import io
from collections import defaultdict
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

import bindings
import components
import paths
from access import EXPORT, WRITE, audit, membership, transaction
from contracts import Point, Wire
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import Field, StrictFloat

LIMITATIONS_BOM = (
    "Quantities are derived exclusively from imported STEP leaf solid occurrences, CAD geometry, confirmed component classes, "
    "and sourced project materials. Mass and cost remain unknown whenever sourced density, unit rate, or currency are missing. "
    "Filenames and AI predictions never determine procurement quantities."
)

router = APIRouter(prefix="/api/projects/{project}")
ShortText = Annotated[str, Field(min_length=1, max_length=80, pattern=r"\S")]
RefText = Annotated[str, Field(min_length=1, max_length=500, pattern=r"\S")]


class MaterialCreate(Wire):
    name: ShortText
    density_g_cm3: StrictFloat = Field(gt=0, le=30)
    yield_strength_mpa: StrictFloat | None = Field(default=None, gt=0, le=1e6)
    elastic_modulus_gpa: StrictFloat | None = Field(default=None, gt=0, le=1e4)
    unit_cost: StrictFloat | None = Field(default=None, ge=0, le=1e9)
    currency: Annotated[str | None, Field(pattern=r"^[A-Z]{3}$")] = None
    source_reference: RefText


class MaterialRecord(Wire):
    id: UUID
    seq: int
    project_id: UUID
    name: str
    density_g_cm3: float
    yield_strength_mpa: float | None = None
    elastic_modulus_gpa: float | None = None
    unit_cost: float | None = None
    currency: str | None = None
    source_reference: str
    author: UUID
    created: datetime


class ClassMaterialAssign(Wire):
    material_id: UUID
    reason: RefText
    request_key: UUID | None = None


class ClassMaterialLink(Wire):
    id: UUID
    seq: int
    project_id: UUID
    class_id: UUID
    material_id: UUID
    reason: str
    author: UUID
    created: datetime


class BomLineItem(Wire):
    line_id: str
    specification: str
    status: Literal["eligible_group", "unresolved_identity"]
    unresolved_reason: str | None = None
    class_id: UUID | None = None
    class_name: str | None = None
    source_product_id: str | None = None
    source_product_name: str | None = None
    quantity: int
    unit: Literal["each"] = "each"
    source_unit: str
    signature: str
    envelope_size_mm: Point
    unit_volume_mm3: float
    total_volume_mm3: float
    unit_volume_cm3: float
    total_volume_cm3: float
    material_id: UUID | None = None
    material_name: str | None = None
    density_g_cm3: float | None = None
    material_source: str | None = None
    mass_status: Literal["computed", "unknown_missing_density"]
    unit_mass_kg: float | None = None
    total_mass_kg: float | None = None
    cost_status: Literal["computed", "unknown_missing_rate"]
    unit_cost: float | None = None
    total_cost: float | None = None
    currency: str | None = None
    occurrence_ids: list[UUID]
    occurrence_labels: list[str]
    assembly_paths: list[str]


class ModelBom(Wire):
    project_id: UUID
    model_id: UUID
    revision_id: UUID
    revision_number: int
    filename: str
    source_digest: str
    eligible_groups_count: int
    unresolved_items_count: int
    total_included_occurrences: int
    reconciled_quantity_sum: int
    assembly_containers_excluded_from_count: bool = True
    total_volume_mm3: float
    total_known_mass_kg: float | None = None
    missing_density_groups_count: int
    missing_cost_groups_count: int
    groups: list[BomLineItem]
    unresolved_items: list[BomLineItem]
    limitations: str = LIMITATIONS_BOM


def csv_safe_cell(val: object) -> str:
    """Neutralize spreadsheet formula injection while preserving Unicode text."""
    if val is None:
        return ""
    s = str(val).replace("\x00", "")
    stripped = s.lstrip(" \t\r\n")
    if s and (
        s[0] in ("=", "+", "-", "@", "\t", "\r", "\n")
        or (stripped and stripped[0] in ("=", "+", "-", "@"))
    ):
        return "'" + s
    return s


def _trace_path_str(comp: components.Component) -> str:
    if not comp.trace or not comp.trace.path:
        return comp.label
    parts = [n.instance_name or n.product_name or n.instance for n in comp.trace.path]
    return " / ".join(parts)


def compute_revision_bom(db, project: UUID, key: UUID) -> ModelBom:
    rev_meta = components.require(
        db.execute(
            """SELECT r.id, r.model_id, r.number, r.filename, r.digest
               FROM revisions r JOIN models m ON m.id=r.model_id
               WHERE m.project_id=%s AND r.id=%s""",
            (project, key),
        ).fetchone()
    )
    items = components.components(db, key)
    class_rows = {
        r["id"]: r["name"]
        for r in db.execute(
            "SELECT id, name FROM component_classes WHERE project_id=%s",
            (project,),
        ).fetchall()
    }
    mat_by_class = {
        r["class_id"]: r
        for r in db.execute(
            """SELECT DISTINCT ON (cm.class_id) cm.class_id, em.*
               FROM class_materials cm
               JOIN engineering_materials em ON em.id=cm.material_id
               WHERE cm.project_id=%s
               ORDER BY cm.class_id, cm.seq DESC""",
            (project,),
        ).fetchall()
    }

    eligible_buckets: dict[tuple, list[components.Component]] = defaultdict(list)
    unresolved_buckets: list[components.Component] = []
    seen_ids: set[UUID] = set()

    for comp in items:
        if comp.id in seen_ids:
            continue
        seen_ids.add(comp.id)
        has_confirmed_class = (
            comp.classification == "confirmed" and comp.class_id is not None
        )
        leaf_node = comp.trace.path[-1] if (comp.trace and comp.trace.path) else None
        has_source = bool(
            comp.trace
            and comp.trace.identity == "source"
            and leaf_node
            and (leaf_node.product_id or leaf_node.product_name)
        )
        src_pid = (
            (leaf_node.product_id or leaf_node.product_name)
            if has_source and leaf_node
            else None
        )
        if not has_confirmed_class and not has_source:
            unresolved_buckets.append(comp)
            continue
        bucket_key = (
            comp.class_id,
            src_pid,
            comp.signature,
            comp.source_unit,
        )
        eligible_buckets[bucket_key].append(comp)

    def _build_line(
        comps: list[components.Component],
        status: Literal["eligible_group", "unresolved_identity"],
        line_idx: int,
    ) -> BomLineItem:
        first = comps[0]
        leaf = first.trace.path[-1] if (first.trace and first.trace.path) else None
        has_src = bool(first.trace and first.trace.identity == "source" and leaf)
        src_pid = leaf.product_id if has_src and leaf else None
        src_pname = leaf.product_name if has_src and leaf else None
        cls_id = first.class_id if first.classification == "confirmed" else None
        cls_name = class_rows.get(cls_id) if cls_id else None
        mat = mat_by_class.get(cls_id) if cls_id else None

        qty = len(comps)
        u_vol_mm3 = round(float(first.volume), 9)
        t_vol_mm3 = round(u_vol_mm3 * qty, 9)
        u_vol_cm3 = round(u_vol_mm3 / 1000.0, 9)
        t_vol_cm3 = round(t_vol_mm3 / 1000.0, 9)

        if mat:
            dens = float(mat["density_g_cm3"])
            u_mass = round((u_vol_cm3 * dens) / 1000.0, 9)
            t_mass = round((t_vol_cm3 * dens) / 1000.0, 9)
            mass_status: Literal["computed", "unknown_missing_density"] = "computed"
            if mat["unit_cost"] is not None and mat["currency"]:
                u_cost = float(mat["unit_cost"])
                t_cost = round(u_cost * qty, 4)
                cost_status: Literal["computed", "unknown_missing_rate"] = "computed"
                currency = mat["currency"]
            else:
                u_cost = None
                t_cost = None
                cost_status = "unknown_missing_rate"
                currency = None
        else:
            dens = None
            u_mass = None
            t_mass = None
            mass_status = "unknown_missing_density"
            u_cost = None
            t_cost = None
            cost_status = "unknown_missing_rate"
            currency = None

        spec_parts = [p for p in (cls_name, src_pid or src_pname) if p]
        spec = (
            " / ".join(dict.fromkeys(spec_parts))
            if spec_parts
            else f"Unresolved ({first.label})"
        )
        reason = None
        if status == "unresolved_identity":
            reason = "Missing confirmed component class and authoritative STEP source identity; excluded from specification grouping."
        return BomLineItem(
            line_id=f"{'G' if status == 'eligible_group' else 'U'}{line_idx:03d}",
            specification=spec,
            status=status,
            unresolved_reason=reason,
            class_id=cls_id,
            class_name=cls_name,
            source_product_id=src_pid,
            source_product_name=src_pname,
            quantity=qty,
            source_unit=first.source_unit,
            signature=first.signature,
            envelope_size_mm=first.size,
            unit_volume_mm3=u_vol_mm3,
            total_volume_mm3=t_vol_mm3,
            unit_volume_cm3=u_vol_cm3,
            total_volume_cm3=t_vol_cm3,
            material_id=mat["id"] if mat else None,
            material_name=mat["name"] if mat else None,
            density_g_cm3=dens,
            material_source=mat["source_reference"] if mat else None,
            mass_status=mass_status,
            unit_mass_kg=u_mass,
            total_mass_kg=t_mass,
            cost_status=cost_status,
            unit_cost=u_cost,
            total_cost=t_cost,
            currency=currency,
            occurrence_ids=[c.id for c in comps],
            occurrence_labels=[c.label for c in comps],
            assembly_paths=[_trace_path_str(c) for c in comps],
        )

    groups = [
        _build_line(comps, "eligible_group", idx + 1)
        for idx, (_k, comps) in enumerate(
            sorted(
                eligible_buckets.items(), key=lambda kv: (-len(kv[1]), kv[1][0].label)
            )
        )
    ]
    unresolved = [
        _build_line([comp], "unresolved_identity", idx + 1)
        for idx, comp in enumerate(unresolved_buckets)
    ]
    all_lines = [*groups, *unresolved]
    reconciled = sum(line.quantity for line in all_lines)
    total_vol = round(sum(line.total_volume_mm3 for line in all_lines), 9)
    missing_dens = sum(1 for line in all_lines if line.mass_status != "computed")
    missing_cost = sum(1 for line in all_lines if line.cost_status != "computed")
    total_mass = (
        round(sum(line.total_mass_kg or 0.0 for line in all_lines), 9)
        if all_lines and missing_dens == 0
        else None
    )

    return ModelBom(
        project_id=project,
        model_id=rev_meta["model_id"],
        revision_id=key,
        revision_number=rev_meta["number"],
        filename=rev_meta["filename"],
        source_digest=rev_meta["digest"],
        eligible_groups_count=len(groups),
        unresolved_items_count=len(unresolved),
        total_included_occurrences=len(items),
        reconciled_quantity_sum=reconciled,
        total_volume_mm3=total_vol,
        total_known_mass_kg=total_mass,
        missing_density_groups_count=missing_dens,
        missing_cost_groups_count=missing_cost,
        groups=groups,
        unresolved_items=unresolved,
    )


@router.get("/materials", response_model=list[MaterialRecord])
def list_materials(request: Request, project: UUID) -> list[MaterialRecord]:
    with transaction(request) as (db, actor):
        membership(db, actor, project)
        rows = db.execute(
            "SELECT * FROM engineering_materials WHERE project_id=%s ORDER BY seq",
            (project,),
        ).fetchall()
        return [MaterialRecord(**r) for r in rows]


@router.post("/materials", response_model=MaterialRecord, status_code=201)
def create_material(
    request: Request, project: UUID, body: MaterialCreate
) -> MaterialRecord:
    if (body.unit_cost is None) != (body.currency is None):
        raise HTTPException(
            422, "Provide both unit_cost and 3-letter ISO currency together."
        )
    with transaction(request) as (db, actor):
        membership(db, actor, project, WRITE, exclusive=True)
        row = db.execute(
            """INSERT INTO engineering_materials(
                project_id,name,density_g_cm3,yield_strength_mpa,elastic_modulus_gpa,
                unit_cost,currency,source_reference,author
               ) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)
               ON CONFLICT(project_id,name) DO NOTHING RETURNING *""",
            (
                project,
                body.name,
                body.density_g_cm3,
                body.yield_strength_mpa,
                body.elastic_modulus_gpa,
                body.unit_cost,
                body.currency,
                body.source_reference,
                actor,
            ),
        ).fetchone()
        if not row:
            raise HTTPException(409, "Material name already defined in project.")
        audit(db, actor, "material.create", project, row["id"])
        return MaterialRecord(**row)


@router.post(
    "/classes/{cls}/material", response_model=ClassMaterialLink, status_code=201
)
def assign_class_material(
    request: Request,
    project: UUID,
    cls: UUID,
    body: ClassMaterialAssign,
) -> ClassMaterialLink:
    with transaction(request) as (db, actor):
        membership(db, actor, project, WRITE, exclusive=True)
        components.require(
            db.execute(
                "SELECT id FROM component_classes WHERE project_id=%s AND id=%s",
                (project, cls),
            ).fetchone()
        )
        components.require(
            db.execute(
                "SELECT id FROM engineering_materials WHERE project_id=%s AND id=%s",
                (project, body.material_id),
            ).fetchone()
        )
        digest = paths.fingerprint(
            [str(project), str(cls), str(body.material_id), body.reason]
        )
        prior = bindings.replay(db, actor, body.request_key, "class_material", digest)
        if prior:
            existing = db.execute(
                "SELECT * FROM class_materials WHERE project_id=%s AND id=%s",
                (project, prior),
            ).fetchone()
            if existing:
                return ClassMaterialLink(**existing)
        row = db.execute(
            """INSERT INTO class_materials(project_id,class_id,material_id,reason,author)
               VALUES(%s,%s,%s,%s,%s) RETURNING *""",
            (project, cls, body.material_id, body.reason, actor),
        ).fetchone()
        bindings.remember(
            db, actor, body.request_key, "class_material", digest, row["id"]
        )
        audit(db, actor, "material.assign", project, row["id"])
        return ClassMaterialLink(**row)


@router.get("/revisions/{key}/bom", response_model=ModelBom)
def get_revision_bom(request: Request, project: UUID, key: UUID) -> ModelBom:
    with transaction(request) as (db, actor):
        membership(db, actor, project)
        return compute_revision_bom(db, project, key)


@router.get(
    "/revisions/{key}/bom.csv",
    response_class=Response,
    responses={200: {"content": {"text/csv": {"schema": {"type": "string"}}}}},
)
def download_revision_bom_csv(request: Request, project: UUID, key: UUID) -> Response:
    with transaction(request) as (db, actor):
        membership(db, actor, project, EXPORT)
        bom = compute_revision_bom(db, project, key)
        buf = io.StringIO(newline="")
        writer = csv.writer(buf, lineterminator="\r\n")
        writer.writerow(
            [
                "line_id",
                "status",
                "specification",
                "quantity",
                "unit",
                "class_name",
                "source_product_id",
                "source_unit",
                "envelope_x_mm",
                "envelope_y_mm",
                "envelope_z_mm",
                "unit_volume_mm3",
                "total_volume_mm3",
                "material_name",
                "density_g_cm3",
                "mass_status",
                "total_mass_kg",
                "cost_status",
                "total_cost",
                "currency",
                "occurrence_ids",
                "assembly_paths",
                "revision_id",
                "revision_number",
            ]
        )
        for line in (*bom.groups, *bom.unresolved_items):
            writer.writerow(
                [
                    csv_safe_cell(line.line_id),
                    csv_safe_cell(line.status),
                    csv_safe_cell(line.specification),
                    line.quantity,
                    line.unit,
                    csv_safe_cell(line.class_name),
                    csv_safe_cell(line.source_product_id),
                    csv_safe_cell(line.source_unit),
                    line.envelope_size_mm[0],
                    line.envelope_size_mm[1],
                    line.envelope_size_mm[2],
                    line.unit_volume_mm3,
                    line.total_volume_mm3,
                    csv_safe_cell(line.material_name),
                    "" if line.density_g_cm3 is None else line.density_g_cm3,
                    line.mass_status,
                    "" if line.total_mass_kg is None else line.total_mass_kg,
                    line.cost_status,
                    "" if line.total_cost is None else line.total_cost,
                    csv_safe_cell(line.currency),
                    csv_safe_cell(";".join(str(uid) for uid in line.occurrence_ids)),
                    csv_safe_cell(";".join(line.assembly_paths)),
                    str(bom.revision_id),
                    bom.revision_number,
                ]
            )
        writer.writerow(
            [
                "RECONCILIATION",
                "summary",
                f"eligible_groups={bom.eligible_groups_count}; unresolved={bom.unresolved_items_count}",
                bom.reconciled_quantity_sum,
                "each",
                "",
                "",
                "",
                "",
                "",
                "",
                "",
                bom.total_volume_mm3,
                "",
                "",
                "computed"
                if bom.total_known_mass_kg is not None
                else "unknown_missing_density",
                "" if bom.total_known_mass_kg is None else bom.total_known_mass_kg,
                "",
                "",
                "",
                "",
                csv_safe_cell(bom.filename),
                str(bom.revision_id),
                bom.revision_number,
            ]
        )
        audit(db, actor, "bom.export", project, key)
        return Response(
            buf.getvalue().encode("utf-8"),
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="MechDex-BOM-{key}-R{bom.revision_number}.csv"',
                "X-Content-Type-Options": "nosniff",
                "Cache-Control": "private, no-store",
            },
        )
