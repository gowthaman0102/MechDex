"""Authorized, bounded AI advisory endpoints over persisted deterministic findings and path results."""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request

import ai_config
import ai_provider
import paths
from access import audit, membership, transaction
from contracts import Wire

router = APIRouter(prefix="/api")

_inflight_guard = threading.Lock()
_inflight_keys: set[tuple[str, ...]] = set()
_active_count = 0


def _acquire_slot(cap: int, inflight_key: tuple[str, ...]) -> str | None:
    global _active_count
    with _inflight_guard:
        if inflight_key in _inflight_keys:
            return "duplicate"
        if _active_count >= cap:
            return "busy"
        _inflight_keys.add(inflight_key)
        _active_count += 1
    return None


def _release_slot(inflight_key: tuple[str, ...]) -> None:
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


class PathExplainRequest(Wire):
    bundle_id: UUID | None = None
    obstacle_id: UUID | None = None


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


class PathDeterministicFacts(Wire):
    check_type: Literal["saved_path_check"] = "saved_path_check"
    kind: Literal["installation", "removal", "maintenance", "tool"]
    subject_scope: Literal["obstacle", "whole_path"]
    envelope_mode: Literal["moving_occurrence", "stationary_envelope"]
    frame: Literal["world", "local"]
    trajectory: str
    travel_mm: float | None = None
    envelope_shape: Literal["box", "cylinder"] | None = None
    whole_path_outcome: Literal["clear", "blocked", "review", "incomplete"]
    whole_path_reason: str | None = None
    retryable: bool
    obstacle_id: UUID | None = None
    selected_role: Literal["mount", "obstacle"] | None = None
    selected_geometric: Literal["clash", "contact", "separated"] | None = None
    selected_outcome: Literal["blocked", "clear", "review", "incomplete"] | None = None
    minimum_gap_mm: float | None = None
    start_gap_mm: float | None = None
    end_gap_mm: float | None = None
    required_minimum_mm: float | None = None
    deficit_mm: float | None = None
    spare_mm: float | None = None
    swept_overlap_mm3: float | None = None
    first_contact_mm: float | None = None
    contact_interval_mm: tuple[float, float] | None = None
    contact_method: str | None = None
    permitted_interface: bool | None = None
    contact_allowed: bool | None = None
    tolerance_mm: float | None = None
    contact_tolerance_mm: float
    volume_tolerance_mm3: float
    rule_scope: Literal["occurrence", "class", "model", "project"] | None = None
    rule_version: int | None = None
    basis: str | None = None
    obstacle_count: int
    blocked_count: int
    review_count: int
    incomplete_count: int
    clear_count: int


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


class PathExplanation(Wire):
    version: Literal["2"] = "2"
    advisory_only: Literal[True] = True
    status: Literal[
        "available",
        "disabled",
        "unavailable",
        "invalid_output",
        "timeout",
        "error",
        "insufficient_evidence",
    ]
    reason_code: str | None = None
    result_id: UUID
    obstacle_id: UUID | None = None
    project_id: UUID
    model_id: UUID
    revision_id: UUID
    run_id: UUID
    spec_id: UUID
    bundle_id: UUID | None = None
    stale: bool = False
    deterministic: PathDeterministicFacts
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
    rule_version = int(rule["version"]) if rule.get("version") is not None else None
    rule_id = str(rule["id"]) if rule.get("id") is not None else None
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
        rule_version=rule_version,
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
        rule_version=facts.rule_version,
        rule_id=rule_id,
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


def _classify_path_reason(raw_reason: str | None) -> tuple[str | None, str | None]:
    if not raw_reason:
        return None, None
    if raw_reason in ai_provider.ALLOWED_PATH_REASONS:
        return raw_reason, ai_provider.ALLOWED_PATH_REASONS[raw_reason]
    low = raw_reason.lower()
    if "timeout" in low or "failed" in low:
        return "Calculation failed", "failed_to_compute_retryable"
    if "target" in low or "mapping" in low:
        return "Target unresolved", "missing_target_binding"
    if "rule" in low:
        return "Missing or unresolved margin rule", "missing_margin_rule"
    if "supported" in low or "envelope" in low or "stroke" in low or "frame" in low:
        return "Unsupported path specification", "unsupported_path_spec"
    return "Insufficient path evidence", "insufficient_path_evidence"


def _extract_path_facts(
    pr: dict, obs_rows: list[dict], obstacle_id: UUID | None
) -> tuple[PathDeterministicFacts, ai_provider.PathEvidenceContext, str | None]:
    inputs = pr.get("inputs") or {}
    spec = (inputs.get("spec") or {}).get("normalized") or {}
    kind = spec.get("kind") or "installation"
    travel = float(spec["travel"]) if spec.get("travel") is not None else None
    env = spec.get("envelope")
    env_shape = (
        env.get("shape")
        if isinstance(env, dict) and env.get("shape") in ("box", "cylinder")
        else None
    )
    envelope_mode: Literal["moving_occurrence", "stationary_envelope"] = (
        "moving_occurrence"
        if kind in ("installation", "removal") or (travel and travel > 0)
        else "stationary_envelope"
    )
    counts = {"blocked": 0, "review": 0, "incomplete": 0, "clear": 0}
    selected = None
    for row in obs_rows:
        m = row["measurement"]
        counts[m["outcome"]] = counts.get(m["outcome"], 0) + 1
        if obstacle_id is not None and row["obstacle_id"] == obstacle_id:
            selected = m

    safe_reason, reason_code = _classify_path_reason(pr.get("reason"))
    skip_code: str | None = None
    if pr.get("retryable"):
        skip_code = "failed_to_compute_retryable"
    elif not obs_rows or pr.get("overlay") is None:
        skip_code = reason_code or "insufficient_path_evidence"

    resolution = (
        (inputs.get("resolution") or {}).get(str(obstacle_id), {})
        if obstacle_id
        else {}
    )
    rule = resolution.get("rule") or {}
    basis_raw = resolution.get("basis")
    basis = ai_provider.sanitize_basis(basis_raw) if basis_raw else None
    rule_scope = (
        rule.get("scope")
        if rule.get("scope") in ("occurrence", "class", "model", "project")
        else None
    )
    rule_version = int(rule["version"]) if rule.get("version") is not None else None
    rule_id = str(rule["id"]) if rule.get("id") is not None else None
    minimum = float(rule["minimum_mm"]) if rule.get("minimum_mm") is not None else None
    min_gap = float(selected["minimum_gap_mm"]) if selected else None
    deficit = (
        float(selected["deficit_mm"])
        if selected and selected.get("deficit_mm") is not None
        else None
    )
    spare = (
        float(f"{(min_gap - minimum):.12g}")
        if selected
        and minimum is not None
        and min_gap is not None
        and min_gap > minimum
        and selected["outcome"] == "clear"
        else None
    )
    interval_raw = selected.get("contact_interval_mm") if selected else None
    interval = (
        (float(interval_raw[0]), float(interval_raw[1]))
        if isinstance(interval_raw, list) and len(interval_raw) == 2
        else None
    )
    contact_mm = float(
        inputs.get("contact_mm") if inputs.get("contact_mm") is not None else 1e-7
    )
    volume_mm3 = float(
        inputs.get("volume_mm3") if inputs.get("volume_mm3") is not None else 1e-6
    )
    tolerance_mm = (
        float(rule["tolerance_mm"]) if rule.get("tolerance_mm") is not None else None
    )

    facts = PathDeterministicFacts(
        kind=kind,
        subject_scope="obstacle" if selected is not None else "whole_path",
        envelope_mode=envelope_mode,
        frame=spec.get("frame") if spec.get("frame") in ("world", "local") else "world",
        trajectory=str(spec.get("trajectory") or "linear"),
        travel_mm=travel,
        envelope_shape=env_shape,
        whole_path_outcome=pr["outcome"],
        whole_path_reason=safe_reason,
        retryable=bool(pr["retryable"]),
        obstacle_id=obstacle_id if selected else None,
        selected_role=selected["role"] if selected else None,
        selected_geometric=selected["geometric"] if selected else None,
        selected_outcome=selected["outcome"] if selected else None,
        minimum_gap_mm=min_gap,
        start_gap_mm=float(selected["start_gap_mm"]) if selected else None,
        end_gap_mm=float(selected["end_gap_mm"]) if selected else None,
        required_minimum_mm=minimum,
        deficit_mm=deficit,
        spare_mm=spare,
        swept_overlap_mm3=float(selected["swept_overlap_mm3"]) if selected else None,
        first_contact_mm=(
            float(selected["first_contact_mm"])
            if selected and selected.get("first_contact_mm") is not None
            else None
        ),
        contact_interval_mm=interval,
        contact_method=(
            ai_provider.sanitize_contact_method(selected.get("contact_method"))
            if selected
            else None
        ),
        permitted_interface=(
            bool(selected["permitted_interface"]) if selected else None
        ),
        contact_allowed=(
            bool(rule["contact_allowed"])
            if isinstance(rule.get("contact_allowed"), bool)
            else None
        ),
        tolerance_mm=tolerance_mm,
        contact_tolerance_mm=contact_mm,
        volume_tolerance_mm3=volume_mm3,
        rule_scope=rule_scope,
        rule_version=rule_version,
        basis=basis,
        obstacle_count=len(obs_rows),
        blocked_count=counts["blocked"],
        review_count=counts["review"],
        incomplete_count=counts["incomplete"],
        clear_count=counts["clear"],
    )
    context = ai_provider.PathEvidenceContext(
        result_id=pr["id"],
        obstacle_id=facts.obstacle_id,
        kind=facts.kind,
        subject_scope=facts.subject_scope,
        envelope_mode=facts.envelope_mode,
        frame=facts.frame,
        trajectory=facts.trajectory,
        travel_mm=facts.travel_mm,
        envelope_shape=facts.envelope_shape,
        whole_path_outcome=facts.whole_path_outcome,
        whole_path_reason=facts.whole_path_reason,
        retryable=facts.retryable,
        obstacle_count=facts.obstacle_count,
        blocked_count=facts.blocked_count,
        review_count=facts.review_count,
        incomplete_count=facts.incomplete_count,
        clear_count=facts.clear_count,
        selected_role=facts.selected_role,
        selected_geometric=facts.selected_geometric,
        selected_outcome=facts.selected_outcome,
        minimum_gap_mm=facts.minimum_gap_mm,
        start_gap_mm=facts.start_gap_mm,
        end_gap_mm=facts.end_gap_mm,
        required_minimum_mm=facts.required_minimum_mm,
        deficit_mm=facts.deficit_mm,
        spare_mm=facts.spare_mm,
        swept_overlap_mm3=facts.swept_overlap_mm3,
        first_contact_mm=facts.first_contact_mm,
        contact_interval_mm=facts.contact_interval_mm,
        contact_method=facts.contact_method,
        permitted_interface=facts.permitted_interface,
        contact_allowed=facts.contact_allowed,
        tolerance_mm=facts.tolerance_mm,
        contact_tolerance_mm=facts.contact_tolerance_mm,
        volume_tolerance_mm3=facts.volume_tolerance_mm3,
        rule_scope=facts.rule_scope,
        rule_version=facts.rule_version,
        rule_id=rule_id,
        basis=facts.basis,
    )
    return facts, context, skip_code


def _load_authorized_path_result(
    db,
    project: UUID,
    key: UUID,
    result: UUID,
    bundle_id: UUID | None,
    obstacle_id: UUID | None,
):
    pr = db.execute(
        """SELECT pr.id, pr.project_id, pr.revision_id, pr.spec_id, pr.run_id,
                  pr.configuration, pr.inputs, pr.outcome, pr.reason, pr.overlay,
                  pr.retryable, pr.created, r.model_id, ps.series AS spec_series,
                  ps.version AS spec_version
           FROM path_results pr
           JOIN revisions r ON r.id = pr.revision_id
           JOIN models m ON m.id = r.model_id
           JOIN path_specs ps ON ps.id = pr.spec_id
           WHERE m.project_id = %s AND pr.project_id = %s AND pr.revision_id = %s AND pr.id = %s""",
        (project, project, key, result),
    ).fetchone()
    if not pr:
        raise HTTPException(404, "Record not found")

    if bundle_id is not None:
        bundle = db.execute(
            """SELECT id, seq, snapshot FROM validation_bundles
               WHERE id = %s AND project_id = %s AND model_id = %s AND revision_id = %s AND run_id = %s""",
            (bundle_id, project, pr["model_id"], key, pr["run_id"]),
        ).fetchone()
        if not bundle:
            raise HTTPException(404, "Record not found")
        motions = (bundle["snapshot"] or {}).get("motions") or []
        if not any(str(m.get("id")) == str(result) for m in motions):
            raise HTTPException(404, "Record not found")

    obs_rows = db.execute(
        """SELECT obstacle_id, rule_id, measurement
           FROM path_obstacles
           WHERE project_id = %s AND revision_id = %s AND result_id = %s
           ORDER BY obstacle_id""",
        (project, key, result),
    ).fetchall()
    if obstacle_id is not None and not any(
        r["obstacle_id"] == obstacle_id for r in obs_rows
    ):
        raise HTTPException(404, "Record not found")

    latest_run = db.execute(
        """SELECT id FROM validation_runs
           WHERE revision_id = %s
           ORDER BY evaluated_at DESC NULLS LAST, id DESC
           LIMIT 1""",
        (key,),
    ).fetchone()
    stale = bool(latest_run and latest_run["id"] != pr["run_id"])
    if bundle_id is not None:
        latest_bundle = db.execute(
            "SELECT id FROM validation_bundles WHERE revision_id = %s ORDER BY seq DESC LIMIT 1",
            (key,),
        ).fetchone()
        if latest_bundle and latest_bundle["id"] != bundle_id:
            stale = True

    newer_spec = db.execute(
        "SELECT 1 FROM path_specs WHERE series = %s AND version > %s",
        (pr["spec_series"], pr["spec_version"]),
    ).fetchone()
    newer_result = db.execute(
        "SELECT 1 FROM path_results WHERE spec_id = %s AND created > %s",
        (pr["spec_id"], pr["created"]),
    ).fetchone()
    if (
        newer_spec
        or newer_result
        or (
            not stale
            and paths.snapshot(db, project, key, pr["spec_id"])["configuration"]
            != pr["configuration"]
        )
    ):
        stale = True

    return pr, obs_rows, stale


def _execute_bounded_inference(
    request: Request,
    *,
    project: UUID,
    actor_id: UUID,
    audit_prefix: str,
    audit_subject: UUID,
    slot_key: tuple[str, ...],
    context: ai_provider.AnyEvidenceContext,
    reauthorize_fn: Callable[[Any, UUID], bool],
    skip_code: str | None = None,
) -> tuple[str, str | None, bool, ai_provider.AdvisoryContent | None, Provenance]:
    if skip_code is not None:
        with transaction(request) as (db, actor):
            membership(db, actor, project)
            stale_after = reauthorize_fn(db, actor)
            audit(db, actor, f"{audit_prefix}.insufficient", project, audit_subject)
        return (
            "insufficient_evidence",
            skip_code,
            stale_after,
            None,
            Provenance(verified=False),
        )

    cfg, err = ai_config.load_config()
    if err is not None:
        with transaction(request) as (db, actor):
            membership(db, actor, project)
            stale_after = reauthorize_fn(db, actor)
            audit(db, actor, f"{audit_prefix}.unavailable", project, audit_subject)
        return (
            "unavailable",
            err,
            stale_after,
            None,
            Provenance(provider=cfg.provider, model=cfg.model, verified=False),
        )

    if not cfg.enabled:
        with transaction(request) as (db, actor):
            membership(db, actor, project)
            stale_after = reauthorize_fn(db, actor)
            audit(db, actor, f"{audit_prefix}.disabled", project, audit_subject)
        return (
            "disabled",
            "feature_disabled",
            stale_after,
            None,
            Provenance(verified=False),
        )

    provider = ai_provider.build_provider(cfg)
    if provider is None:
        with transaction(request) as (db, actor):
            membership(db, actor, project)
            stale_after = reauthorize_fn(db, actor)
            audit(db, actor, f"{audit_prefix}.unavailable", project, audit_subject)
        return (
            "unavailable",
            "unsupported_provider",
            stale_after,
            None,
            Provenance(provider=cfg.provider, model=cfg.model, verified=False),
        )

    slot_err = _acquire_slot(cfg.max_concurrent, slot_key)
    if slot_err == "duplicate":
        raise HTTPException(409, "Explanation already in progress")
    if slot_err == "busy":
        return (
            "unavailable",
            "ai_busy",
            False,
            None,
            Provenance(provider=cfg.provider, model=cfg.model, verified=False),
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

    with transaction(request) as (db, actor):
        membership(db, actor, project)
        stale_after = reauthorize_fn(db, actor)
        audit(db, actor, f"{audit_prefix}.{out_status}", project, audit_subject)

    return (
        out_status,
        reason_code,
        stale_after,
        explanation,
        Provenance(
            provider=cfg.provider,
            model=cfg.model,
            prompt_version=ai_provider.PROMPT_VERSION,
            latency_ms=result.latency_ms,
            prompt_tokens=result.prompt_tokens,
            output_tokens=result.output_tokens,
            verified=verified,
        ),
    )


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

    def _reauth(db, _actor) -> bool:
        _, stale_now = _load_authorized_finding(
            db, project, key, run, finding, body.bundle_id
        )
        return stale_now

    status_out, reason_code, stale_after, explanation, prov = (
        _execute_bounded_inference(
            request,
            project=project,
            actor_id=actor_id,
            audit_prefix="ai.explain",
            audit_subject=finding,
            slot_key=(str(actor_id), str(project), str(key), str(run), str(finding)),
            context=context,
            reauthorize_fn=_reauth,
        )
    )
    return FindingExplanation(
        status=status_out,
        reason_code=reason_code,
        finding_id=finding,
        project_id=project,
        model_id=model_id,
        revision_id=key,
        run_id=run,
        bundle_id=body.bundle_id,
        stale=stale_after
        if prov.verified or status_out != "unavailable" or reason_code != "ai_busy"
        else stale,
        deterministic=facts,
        explanation=explanation,
        provenance=prov,
    )


@router.post(
    "/projects/{project}/revisions/{key}/path-results/{result}/explain",
    response_model=PathExplanation,
)
def explain_path_result(
    request: Request,
    project: UUID,
    key: UUID,
    result: UUID,
    body: PathExplainRequest,
) -> PathExplanation:
    with transaction(request) as (db, actor):
        membership(db, actor, project)
        pr, obs_rows, stale = _load_authorized_path_result(
            db, project, key, result, body.bundle_id, body.obstacle_id
        )
        model_id = pr["model_id"]
        run_id = pr["run_id"]
        spec_id = pr["spec_id"]
        facts, context, skip_code = _extract_path_facts(pr, obs_rows, body.obstacle_id)
        actor_id = actor

    def _reauth(db, _actor) -> bool:
        _, _, stale_now = _load_authorized_path_result(
            db, project, key, result, body.bundle_id, body.obstacle_id
        )
        return stale_now

    status_out, reason_code, stale_after, explanation, prov = (
        _execute_bounded_inference(
            request,
            project=project,
            actor_id=actor_id,
            audit_prefix="ai.explain_path",
            audit_subject=body.obstacle_id or result,
            slot_key=(
                str(actor_id),
                str(project),
                str(key),
                "path",
                str(result),
                str(body.obstacle_id or "whole"),
            ),
            context=context,
            reauthorize_fn=_reauth,
            skip_code=skip_code,
        )
    )
    return PathExplanation(
        status=status_out,
        reason_code=reason_code,
        result_id=result,
        obstacle_id=facts.obstacle_id,
        project_id=project,
        model_id=model_id,
        revision_id=key,
        run_id=run_id,
        spec_id=spec_id,
        bundle_id=body.bundle_id,
        stale=stale_after if reason_code != "ai_busy" else stale,
        deterministic=facts,
        explanation=explanation,
        provenance=prov,
    )
