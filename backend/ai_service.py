"""Authorized, bounded AI advisory endpoint over persisted deterministic findings."""

from __future__ import annotations

import threading
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request

import ai_config
import ai_provider
from access import audit, membership, transaction
from contracts import Wire

router = APIRouter(prefix="/api")

_inflight_guard = threading.Lock()
_inflight_keys: set[tuple[str, str, str, str, str]] = set()
_active_count = 0


def _acquire_slot(cap: int, inflight_key: tuple[str, str, str, str, str]) -> str | None:
    global _active_count
    with _inflight_guard:
        if inflight_key in _inflight_keys:
            return "duplicate"
        if _active_count >= cap:
            return "busy"
        _inflight_keys.add(inflight_key)
        _active_count += 1
    return None


def _release_slot(inflight_key: tuple[str, str, str, str, str]) -> None:
    global _active_count
    with _inflight_guard:
        if inflight_key in _inflight_keys:
            _inflight_keys.discard(inflight_key)
            _active_count = max(0, _active_count - 1)


class AIStatus(Wire):
    enabled: bool
    status: Literal["ready", "disabled", "unavailable", "invalid_config"]
    provider: str | None = None
    model: str | None = None
    prompt_version: str = ai_provider.PROMPT_VERSION
    advisory_only: Literal[True] = True
    reason_code: str | None = None


class ExplainRequest(Wire):
    bundle_id: UUID | None = None


class DeterministicFacts(Wire):
    check_type: Literal["static_pair_clearance"] = "static_pair_clearance"
    status: Literal["clear", "contact", "clash", "clearance", "incomplete"]
    outcome: Literal["pass", "fail", "review", "incomplete", "unknown"]
    severity: Literal["high", "medium", "review", "none", "low"]
    geometric: Literal["clash", "contact", "separated", "unknown"]
    gap_mm: float
    required_minimum_mm: float | None = None
    deficit_mm: float | None = None
    spare_mm: float | None = None
    overlap_mm3: float
    contact_allowed: bool | None = None
    tolerance_mm: float | None = None
    contact_tolerance_mm: float | None = None
    volume_tolerance_mm3: float | None = None
    rule_scope: Literal["occurrence", "class", "model", "project"] | None = None
    rule_version: int | None = None
    basis: str


class Provenance(Wire):
    provider: str | None = None
    model: str | None = None
    prompt_version: str = ai_provider.PROMPT_VERSION
    latency_ms: int = 0
    prompt_tokens: int | None = None
    output_tokens: int | None = None
    verified: bool = False


class FindingExplanation(Wire):
    version: Literal["1"] = "1"
    advisory_only: Literal[True] = True
    status: Literal[
        "available", "disabled", "unavailable", "invalid_output", "timeout", "error"
    ]
    reason_code: str | None = None
    finding_id: UUID
    project_id: UUID
    model_id: UUID
    revision_id: UUID
    run_id: UUID
    bundle_id: UUID | None = None
    stale: bool = False
    deterministic: DeterministicFacts
    explanation: ai_provider.AdvisoryContent | None = None
    provenance: Provenance


def _extract_facts(row: dict) -> tuple[DeterministicFacts, ai_provider.EvidenceContext]:
    ev = row["evaluation"] or {}
    rule = ev.get("rule") or {}
    gap = float(row["gap_mm"])
    minimum = float(rule["minimum_mm"]) if rule.get("minimum_mm") is not None else None
    deficit = float(row["deficit_mm"]) if row["deficit_mm"] is not None else None
    overlap = float(row["overlap_mm3"])
    outcome = (
        ev.get("outcome")
        if ev.get("outcome") in ("pass", "fail", "review", "incomplete")
        else "unknown"
    )
    geometric = (
        ev.get("geometric")
        if ev.get("geometric") in ("clash", "contact", "separated")
        else "unknown"
    )
    spare = (
        float(f"{(gap - minimum):.12g}")
        if minimum is not None and gap > minimum and outcome == "pass"
        else None
    )
    basis = ai_provider.sanitize_basis(ev.get("basis"))
    rule_scope = (
        rule.get("scope")
        if rule.get("scope") in ("occurrence", "class", "model", "project")
        else None
    )
    facts = DeterministicFacts(
        status=row["status"],
        outcome=outcome,
        severity=row["severity"],
        geometric=geometric,
        gap_mm=gap,
        required_minimum_mm=minimum,
        deficit_mm=deficit,
        spare_mm=spare,
        overlap_mm3=overlap,
        contact_allowed=rule.get("contact_allowed")
        if isinstance(rule.get("contact_allowed"), bool)
        else None,
        tolerance_mm=float(rule["tolerance_mm"])
        if rule.get("tolerance_mm") is not None
        else None,
        contact_tolerance_mm=(
            float(ev["contact_tolerance_mm"])
            if ev.get("contact_tolerance_mm") is not None
            else None
        ),
        volume_tolerance_mm3=(
            float(ev["volume_tolerance_mm3"])
            if ev.get("volume_tolerance_mm3") is not None
            else None
        ),
        rule_scope=rule_scope,
        rule_version=int(rule["version"]) if rule.get("version") is not None else None,
        basis=basis,
    )
    # Anonymize component labels; exclude STEP data, paths, project/model/file names and free-text notes.
    context = ai_provider.EvidenceContext(
        finding_id=row["id"],
        status=facts.status,
        outcome=facts.outcome,
        severity=facts.severity,
        geometric=facts.geometric,
        gap_mm=facts.gap_mm,
        required_minimum_mm=facts.required_minimum_mm,
        deficit_mm=facts.deficit_mm,
        spare_mm=facts.spare_mm,
        overlap_mm3=facts.overlap_mm3,
        contact_allowed=facts.contact_allowed,
        tolerance_mm=facts.tolerance_mm,
        contact_tolerance_mm=facts.contact_tolerance_mm,
        volume_tolerance_mm3=facts.volume_tolerance_mm3,
        rule_scope=facts.rule_scope,
        basis=facts.basis,
        components=["Part A", "Part B"],
    )
    return facts, context


def _load_authorized_finding(
    db, project: UUID, key: UUID, run: UUID, finding: UUID, bundle_id: UUID | None
):
    row = db.execute(
        """SELECT f.id, f.status, f.severity, f.gap_mm, f.deficit_mm, f.overlap_mm3, f.evaluation,
                  r.model_id, v.configuration
           FROM findings f
           JOIN validation_runs v ON v.id = f.run_id AND v.revision_id = f.revision_id
           JOIN revisions r ON r.id = v.revision_id
           JOIN models m ON m.id = r.model_id
           WHERE m.project_id = %s AND r.id = %s AND v.id = %s AND f.id = %s""",
        (project, key, run, finding),
    ).fetchone()
    if not row:
        raise HTTPException(404, "Record not found")
    if bundle_id is not None:
        bundle = db.execute(
            """SELECT id FROM validation_bundles
               WHERE id = %s AND project_id = %s AND model_id = %s AND revision_id = %s AND run_id = %s""",
            (bundle_id, project, row["model_id"], key, run),
        ).fetchone()
        if not bundle:
            raise HTTPException(404, "Record not found")
    latest_run = db.execute(
        """SELECT id FROM validation_runs
           WHERE revision_id = %s
           ORDER BY evaluated_at DESC NULLS LAST, id DESC
           LIMIT 1""",
        (key,),
    ).fetchone()
    stale = bool(latest_run and latest_run["id"] != run)
    if bundle_id is not None:
        latest_bundle = db.execute(
            "SELECT id FROM validation_bundles WHERE revision_id = %s ORDER BY seq DESC LIMIT 1",
            (key,),
        ).fetchone()
        if latest_bundle and latest_bundle["id"] != bundle_id:
            stale = True
    return row, stale


@router.get("/ai/status", response_model=AIStatus)
def ai_status() -> AIStatus:
    cfg, err = ai_config.load_config()
    if err is not None:
        return AIStatus(
            enabled=False,
            status="invalid_config",
            provider=cfg.provider,
            model=cfg.model,
            reason_code=err,
        )
    if not cfg.enabled:
        return AIStatus(
            enabled=False,
            status="disabled",
            provider=None,
            model=None,
            reason_code="feature_disabled",
        )
    provider = ai_provider.build_provider(cfg)
    if provider is None:
        return AIStatus(
            enabled=True,
            status="unavailable",
            provider=cfg.provider,
            model=cfg.model,
            reason_code="unsupported_provider",
        )
    health = provider.health()
    return AIStatus(
        enabled=True,
        status="ready" if health["status"] == "ready" else "unavailable",
        provider=cfg.provider,
        model=cfg.model,
        reason_code=health["reason_code"],
    )


@router.post(
    "/projects/{project}/revisions/{key}/runs/{run}/findings/{finding}/explain",
    response_model=FindingExplanation,
)
def explain_finding(
    request: Request,
    project: UUID,
    key: UUID,
    run: UUID,
    finding: UUID,
    body: ExplainRequest,
) -> FindingExplanation:
    with transaction(request) as (db, actor):
        membership(db, actor, project)
        row, stale = _load_authorized_finding(
            db, project, key, run, finding, body.bundle_id
        )
        model_id = row["model_id"]
        facts, context = _extract_facts(row)
        actor_id = actor

    cfg, err = ai_config.load_config()
    if err is not None:
        with transaction(request) as (db, actor):
            membership(db, actor, project)
            audit(db, actor, "ai.explain.unavailable", project, finding)
        return FindingExplanation(
            status="unavailable",
            reason_code=err,
            finding_id=finding,
            project_id=project,
            model_id=model_id,
            revision_id=key,
            run_id=run,
            bundle_id=body.bundle_id,
            stale=stale,
            deterministic=facts,
            provenance=Provenance(
                provider=cfg.provider, model=cfg.model, verified=False
            ),
        )

    if not cfg.enabled:
        with transaction(request) as (db, actor):
            membership(db, actor, project)
            audit(db, actor, "ai.explain.disabled", project, finding)
        return FindingExplanation(
            status="disabled",
            reason_code="feature_disabled",
            finding_id=finding,
            project_id=project,
            model_id=model_id,
            revision_id=key,
            run_id=run,
            bundle_id=body.bundle_id,
            stale=stale,
            deterministic=facts,
            provenance=Provenance(verified=False),
        )

    provider = ai_provider.build_provider(cfg)
    if provider is None:
        with transaction(request) as (db, actor):
            membership(db, actor, project)
            audit(db, actor, "ai.explain.unavailable", project, finding)
        return FindingExplanation(
            status="unavailable",
            reason_code="unsupported_provider",
            finding_id=finding,
            project_id=project,
            model_id=model_id,
            revision_id=key,
            run_id=run,
            bundle_id=body.bundle_id,
            stale=stale,
            deterministic=facts,
            provenance=Provenance(
                provider=cfg.provider, model=cfg.model, verified=False
            ),
        )

    slot_key = (str(actor_id), str(project), str(key), str(run), str(finding))
    slot_err = _acquire_slot(cfg.max_concurrent, slot_key)
    if slot_err == "duplicate":
        raise HTTPException(409, "Explanation already in progress")
    if slot_err == "busy":
        return FindingExplanation(
            status="unavailable",
            reason_code="ai_busy",
            finding_id=finding,
            project_id=project,
            model_id=model_id,
            revision_id=key,
            run_id=run,
            bundle_id=body.bundle_id,
            stale=stale,
            deterministic=facts,
            provenance=Provenance(
                provider=cfg.provider, model=cfg.model, verified=False
            ),
        )

    try:
        result = provider.explain(context)
    finally:
        _release_slot(slot_key)

    explanation = None
    verified = False
    out_status: Literal[
        "available", "unavailable", "invalid_output", "timeout", "error"
    ]
    reason_code = result.reason_code

    if result.status == "ok":
        explanation, verify_err = ai_provider.verify_output(result.raw_text, context)
        if explanation is not None:
            out_status = "available"
            verified = True
            reason_code = None
        else:
            out_status = "invalid_output"
            reason_code = verify_err or "output_validation_failed"
    else:
        out_status = result.status

    # Mandatory post-inference reauthorization and freshness check before returning any output.
    with transaction(request) as (db, actor):
        membership(db, actor, project)
        _, stale_after = _load_authorized_finding(
            db, project, key, run, finding, body.bundle_id
        )
        audit(db, actor, "ai.explain." + out_status, project, finding)

    return FindingExplanation(
        status=out_status,
        reason_code=reason_code,
        finding_id=finding,
        project_id=project,
        model_id=model_id,
        revision_id=key,
        run_id=run,
        bundle_id=body.bundle_id,
        stale=stale_after,
        deterministic=facts,
        explanation=explanation,
        provenance=Provenance(
            provider=cfg.provider,
            model=cfg.model,
            prompt_version=ai_provider.PROMPT_VERSION,
            latency_ms=result.latency_ms,
            prompt_tokens=result.prompt_tokens,
            output_tokens=result.output_tokens,
            verified=verified,
        ),
    )
