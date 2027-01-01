"""Authorized, bounded AI advisory endpoints over persisted deterministic findings and path results."""

from __future__ import annotations

import re
import threading
from collections.abc import Callable
from typing import Any, Literal
from uuid import UUID

import ai_config
import ai_provider
import alternatives
import bundles
import components
import drawings
import paths
import recommendations
import store
from access import audit, membership, transaction
from contracts import Wire
from fastapi import APIRouter, HTTPException, Request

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
    recommendation_prompt_version: str = ai_provider.PROMPT_VERSION_G03
    g04_prompt_version: str = ai_provider.PROMPT_VERSION_G04
    advisory_only: Literal[True] = True
    reason_code: str | None = None


class ExplainRequest(Wire):
    bundle_id: UUID | None = None


class PathExplainRequest(Wire):
    bundle_id: UUID | None = None
    obstacle_id: UUID | None = None


class IntelligenceRequest(Wire):
    base_run_id: UUID | None = None
    bundle_id: UUID | None = None
    base_bundle_id: UUID | None = None
    mapping_version: int | None = None


class CompareExplainRequest(Wire):
    baseline_id: UUID
    candidate_id: UUID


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


G03Status = Literal[
    "available",
    "disabled",
    "unavailable",
    "invalid_output",
    "timeout",
    "error",
    "insufficient_evidence",
]


class FocusedRecommendationResponse(Wire):
    version: Literal["3"] = "3"
    advisory_only: Literal[True] = True
    status: G03Status
    reason_code: str | None = None
    guidance: recommendations.FocusedGuidance
    recommendation: ai_provider.RenderedRecommendation | None = None
    provenance: Provenance


class PrioritiesSummaryResponse(Wire):
    version: Literal["3"] = "3"
    advisory_only: Literal[True] = True
    status: G03Status
    reason_code: str | None = None
    worklist: recommendations.EvaluationWorklist
    summary: ai_provider.RenderedPrioritiesSummary | None = None
    provenance: Provenance


class ComparisonSummaryResponse(Wire):
    version: Literal["3"] = "3"
    advisory_only: Literal[True] = True
    status: G03Status
    reason_code: str | None = None
    intelligence: recommendations.RevisionIntelligence
    summary: ai_provider.RenderedComparisonSummary | None = None
    provenance: Provenance


class DrawingCheckExplanation(Wire):
    version: Literal["4"] = "4"
    advisory_only: Literal[True] = True
    status: G03Status
    reason_code: str | None = None
    check_report: drawings.DrawingCheckReport
    explanation: ai_provider.RenderedG04Explanation | None = None
    provenance: Provenance


class AlternativesExplanation(Wire):
    version: Literal["4"] = "4"
    advisory_only: Literal[True] = True
    status: G03Status
    reason_code: str | None = None
    comparison: alternatives.StructuralComparisonReport
    explanation: ai_provider.RenderedG04Explanation | None = None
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
        """SELECT f.id, f.left_id, f.right_id, f.status, f.severity, f.gap_mm, f.deficit_mm, f.overlap_mm3, f.evaluation,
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
               WHERE id = %s AND project_id = %s AND model_id = %s AND revision_id = %s""",
            (bundle_id, project, pr["model_id"], key),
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
    context: Any,
    reauthorize_fn: Callable[[Any, UUID], bool],
    skip_code: str | None = None,
    mode: Literal["explain", "recommend", "g04"] = "explain",
) -> tuple[str, str | None, bool, Any, Provenance]:
    prompt_ver = (
        ai_provider.PROMPT_VERSION_G04
        if mode == "g04"
        else ai_provider.PROMPT_VERSION_G03
        if mode == "recommend"
        else ai_provider.PROMPT_VERSION
    )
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
            Provenance(prompt_version=prompt_ver, verified=False),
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
            Provenance(
                provider=cfg.provider,
                model=cfg.model,
                prompt_version=prompt_ver,
                verified=False,
            ),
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
            Provenance(prompt_version=prompt_ver, verified=False),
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
            Provenance(
                provider=cfg.provider,
                model=cfg.model,
                prompt_version=prompt_ver,
                verified=False,
            ),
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
            Provenance(
                provider=cfg.provider,
                model=cfg.model,
                prompt_version=prompt_ver,
                verified=False,
            ),
        )

    try:
        result = (
            provider.analyze_g04(context)
            if mode == "g04"
            else provider.recommend(context)
            if mode == "recommend"
            else provider.explain(context)
        )
    finally:
        _release_slot(slot_key)

    explanation = None
    verified = False
    out_status: Literal[
        "available", "unavailable", "invalid_output", "timeout", "error"
    ]
    reason_code = result.reason_code

    if result.status == "ok":
        explanation, verify_err = (
            ai_provider.verify_g04_output(result.raw_text, context)
            if mode == "g04"
            else ai_provider.verify_g03_output(result.raw_text, context)
            if mode == "recommend"
            else ai_provider.verify_output(result.raw_text, context)
        )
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
            prompt_version=prompt_ver,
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


def _load_static_guidance_and_ctx(
    db,
    project: UUID,
    key: UUID,
    run: UUID,
    finding: UUID,
    bundle_id: UUID | None,
) -> tuple[
    recommendations.FocusedGuidance, ai_provider.EvidenceContext, str | None, bool
]:
    row, stale = _load_authorized_finding(db, project, key, run, finding, bundle_id)
    bundle_snap = (
        bundles.fetch(db, project, bundle_id)["snapshot"] if bundle_id else None
    )
    evidence = bundle_snap["static"] if bundle_snap else store.load(db, key, False, run)
    motions = bundle_snap["motions"] if bundle_snap else []
    guidance = recommendations.build_focused_static_guidance(
        project_id=project,
        model_id=row["model_id"],
        revision_id=key,
        run_id=run,
        bundle_id=bundle_id,
        stale=stale,
        evidence=evidence,
        finding_row=row,
        motions=motions,
    )
    _, source_ctx = _extract_facts(row)
    return guidance, source_ctx, guidance.skip_code, stale


def _load_path_guidance_and_ctx(
    db,
    project: UUID,
    key: UUID,
    result: UUID,
    bundle_id: UUID | None,
    obstacle_id: UUID | None,
) -> tuple[
    recommendations.FocusedGuidance, ai_provider.PathEvidenceContext, str | None, bool
]:
    pr, obs_rows, stale = _load_authorized_path_result(
        db, project, key, result, bundle_id, obstacle_id
    )
    bundle_snap = (
        bundles.fetch(db, project, bundle_id)["snapshot"] if bundle_id else None
    )
    static_ev = (
        bundle_snap["static"]
        if bundle_snap
        else store.load(db, key, False, pr["run_id"])
    )
    sibling_motions = bundle_snap["motions"] if bundle_snap else []
    selected_obs = next(
        (
            o["measurement"]
            for o in obs_rows
            if obstacle_id is not None and o["obstacle_id"] == obstacle_id
        ),
        None,
    )
    guidance = recommendations.build_focused_path_guidance(
        project_id=project,
        model_id=pr["model_id"],
        revision_id=key,
        bundle_id=bundle_id,
        stale=stale,
        pr=pr,
        obs_rows=obs_rows,
        selected_obs=selected_obs,
        static_evidence=static_ev,
        sibling_motions=sibling_motions,
    )
    _, source_ctx, path_skip = _extract_path_facts(pr, obs_rows, obstacle_id)
    effective_skip = guidance.skip_code or path_skip
    return guidance, source_ctx, effective_skip, stale


@router.get(
    "/projects/{project}/revisions/{key}/runs/{run}/findings/{finding}/recommendations",
    response_model=recommendations.FocusedGuidance,
)
def get_finding_recommendations(
    request: Request,
    project: UUID,
    key: UUID,
    run: UUID,
    finding: UUID,
    bundle_id: UUID | None = None,
) -> recommendations.FocusedGuidance:
    with transaction(request) as (db, actor):
        membership(db, actor, project)
        guidance, _, _, _ = _load_static_guidance_and_ctx(
            db, project, key, run, finding, bundle_id
        )
        return guidance


@router.post(
    "/projects/{project}/revisions/{key}/runs/{run}/findings/{finding}/recommend",
    response_model=FocusedRecommendationResponse,
)
def recommend_finding(
    request: Request,
    project: UUID,
    key: UUID,
    run: UUID,
    finding: UUID,
    body: ExplainRequest,
) -> FocusedRecommendationResponse:
    with transaction(request) as (db, actor):
        membership(db, actor, project)
        guidance, source_ctx, skip_code, stale = _load_static_guidance_and_ctx(
            db, project, key, run, finding, body.bundle_id
        )
        ai_ctx = recommendations.build_recommend_context(guidance, source_ctx)
        actor_id = actor

    def _reauth(db, _actor) -> bool:
        _, stale_now = _load_authorized_finding(
            db, project, key, run, finding, body.bundle_id
        )
        return stale_now

    status_out, reason_code, stale_after, rec, prov = _execute_bounded_inference(
        request,
        project=project,
        actor_id=actor_id,
        audit_prefix="ai.recommend",
        audit_subject=finding,
        slot_key=(str(actor_id), str(project), str(key), str(run), "rec", str(finding)),
        context=ai_ctx,
        reauthorize_fn=_reauth,
        skip_code=skip_code,
        mode="recommend",
    )
    if reason_code != "ai_busy":
        guidance.stale = stale_after
    else:
        guidance.stale = stale
    return FocusedRecommendationResponse(
        status=status_out,  # type: ignore[arg-type]
        reason_code=reason_code,
        guidance=guidance,
        recommendation=rec,
        provenance=prov,
    )


@router.get(
    "/projects/{project}/revisions/{key}/path-results/{result}/recommendations",
    response_model=recommendations.FocusedGuidance,
)
def get_path_recommendations(
    request: Request,
    project: UUID,
    key: UUID,
    result: UUID,
    bundle_id: UUID | None = None,
    obstacle_id: UUID | None = None,
) -> recommendations.FocusedGuidance:
    with transaction(request) as (db, actor):
        membership(db, actor, project)
        guidance, _, _, _ = _load_path_guidance_and_ctx(
            db, project, key, result, bundle_id, obstacle_id
        )
        return guidance


@router.post(
    "/projects/{project}/revisions/{key}/path-results/{result}/recommend",
    response_model=FocusedRecommendationResponse,
)
def recommend_path_result(
    request: Request,
    project: UUID,
    key: UUID,
    result: UUID,
    body: PathExplainRequest,
) -> FocusedRecommendationResponse:
    with transaction(request) as (db, actor):
        membership(db, actor, project)
        guidance, source_ctx, skip_code, stale = _load_path_guidance_and_ctx(
            db, project, key, result, body.bundle_id, body.obstacle_id
        )
        ai_ctx = recommendations.build_recommend_context(guidance, source_ctx)
        actor_id = actor

    def _reauth(db, _actor) -> bool:
        _, _, stale_now = _load_authorized_path_result(
            db, project, key, result, body.bundle_id, body.obstacle_id
        )
        return stale_now

    status_out, reason_code, stale_after, rec, prov = _execute_bounded_inference(
        request,
        project=project,
        actor_id=actor_id,
        audit_prefix="ai.recommend_path",
        audit_subject=body.obstacle_id or result,
        slot_key=(
            str(actor_id),
            str(project),
            str(key),
            "rec_path",
            str(result),
            str(body.obstacle_id or "whole"),
        ),
        context=ai_ctx,
        reauthorize_fn=_reauth,
        skip_code=skip_code,
        mode="recommend",
    )
    if reason_code != "ai_busy":
        guidance.stale = stale_after
    else:
        guidance.stale = stale
    return FocusedRecommendationResponse(
        status=status_out,  # type: ignore[arg-type]
        reason_code=reason_code,
        guidance=guidance,
        recommendation=rec,
        provenance=prov,
    )


@router.get(
    "/projects/{project}/revisions/{key}/runs/{run}/priorities",
    response_model=recommendations.EvaluationWorklist,
)
def get_priorities(
    request: Request,
    project: UUID,
    key: UUID,
    run: UUID,
    bundle_id: UUID | None = None,
) -> recommendations.EvaluationWorklist:
    with transaction(request) as (db, actor):
        membership(db, actor, project)
        return recommendations.build_evaluation_worklist(
            db,
            project_id=project,
            revision_id=key,
            run_id=run,
            bundle_id=bundle_id,
        )


@router.post(
    "/projects/{project}/revisions/{key}/runs/{run}/priorities/summarize",
    response_model=PrioritiesSummaryResponse,
)
def summarize_priorities(
    request: Request,
    project: UUID,
    key: UUID,
    run: UUID,
    body: ExplainRequest,
) -> PrioritiesSummaryResponse:
    with transaction(request) as (db, actor):
        membership(db, actor, project)
        worklist = recommendations.build_evaluation_worklist(
            db,
            project_id=project,
            revision_id=key,
            run_id=run,
            bundle_id=body.bundle_id,
        )
        ai_ctx = recommendations.build_priorities_context(worklist)
        actor_id = actor

    def _reauth(db, _actor) -> bool:
        refreshed = recommendations.build_evaluation_worklist(
            db,
            project_id=project,
            revision_id=key,
            run_id=run,
            bundle_id=body.bundle_id,
        )
        return refreshed.stale

    status_out, reason_code, stale_after, summary_obj, prov = (
        _execute_bounded_inference(
            request,
            project=project,
            actor_id=actor_id,
            audit_prefix="ai.priorities",
            audit_subject=body.bundle_id or run,
            slot_key=(
                str(actor_id),
                str(project),
                str(key),
                str(run),
                "priorities",
                str(body.bundle_id or "static"),
            ),
            context=ai_ctx,
            reauthorize_fn=_reauth,
            skip_code=worklist.skip_code,
            mode="recommend",
        )
    )
    if reason_code != "ai_busy":
        worklist.stale = stale_after
    return PrioritiesSummaryResponse(
        status=status_out,  # type: ignore[arg-type]
        reason_code=reason_code,
        worklist=worklist,
        summary=summary_obj,
        provenance=prov,
    )


@router.get(
    "/projects/{project}/revisions/{key}/runs/{run}/intelligence/{base_key}",
    response_model=recommendations.RevisionIntelligence,
)
def get_revision_intelligence(
    request: Request,
    project: UUID,
    key: UUID,
    run: UUID,
    base_key: UUID,
    base_run_id: UUID | None = None,
    bundle_id: UUID | None = None,
    base_bundle_id: UUID | None = None,
    mapping_version: int | None = None,
) -> recommendations.RevisionIntelligence:
    with transaction(request) as (db, actor):
        membership(db, actor, project)
        return recommendations.build_revision_intelligence(
            db,
            project_id=project,
            revision_id=key,
            run_id=run,
            base_revision_id=base_key,
            base_run_id=base_run_id,
            bundle_id=bundle_id,
            base_bundle_id=base_bundle_id,
            mapping_version=mapping_version,
        )


@router.post(
    "/projects/{project}/revisions/{key}/runs/{run}/intelligence/{base_key}/summarize",
    response_model=ComparisonSummaryResponse,
)
def summarize_revision_intelligence(
    request: Request,
    project: UUID,
    key: UUID,
    run: UUID,
    base_key: UUID,
    body: IntelligenceRequest,
) -> ComparisonSummaryResponse:
    with transaction(request) as (db, actor):
        membership(db, actor, project)
        intel = recommendations.build_revision_intelligence(
            db,
            project_id=project,
            revision_id=key,
            run_id=run,
            base_revision_id=base_key,
            base_run_id=body.base_run_id,
            bundle_id=body.bundle_id,
            base_bundle_id=body.base_bundle_id,
            mapping_version=body.mapping_version,
        )
        ai_ctx = recommendations.build_comparison_context(intel)
        actor_id = actor

    def _reauth(db, _actor) -> bool:
        refreshed = recommendations.build_revision_intelligence(
            db,
            project_id=project,
            revision_id=key,
            run_id=run,
            base_revision_id=base_key,
            base_run_id=body.base_run_id,
            bundle_id=body.bundle_id,
            base_bundle_id=body.base_bundle_id,
            mapping_version=body.mapping_version,
        )
        return refreshed.stale_target

    status_out, reason_code, stale_after, summary_obj, prov = (
        _execute_bounded_inference(
            request,
            project=project,
            actor_id=actor_id,
            audit_prefix="ai.compare_summary",
            audit_subject=body.bundle_id or key,
            slot_key=(
                str(actor_id),
                str(project),
                str(key),
                str(run),
                "intel",
                str(base_key),
                str(body.bundle_id or body.base_run_id or "none"),
            ),
            context=ai_ctx,
            reauthorize_fn=_reauth,
            skip_code=intel.skip_code,
            mode="recommend",
        )
    )
    if reason_code != "ai_busy":
        intel.stale_target = stale_after
    return ComparisonSummaryResponse(
        status=status_out,  # type: ignore[arg-type]
        reason_code=reason_code,
        intelligence=intel,
        summary=summary_obj,
        provenance=prov,
    )


def _load_drawing_check_report(
    db, project: UUID, key: UUID, check_id: UUID
) -> drawings.DrawingCheckReport:
    components.revision(db, project, key)
    r = components.require(
        db.execute(
            """SELECT id,seq,project_id,model_id,revision_id,bundle_id,source_filename,
               source_digest,source_format,overall_status,report,author,created
               FROM drawing_checks WHERE project_id=%s AND revision_id=%s AND id=%s""",
            (project, key, check_id),
        ).fetchone()
    )
    rep = r["report"]
    return drawings.DrawingCheckReport(
        id=r["id"],
        seq=r["seq"],
        project_id=r["project_id"],
        model_id=r["model_id"],
        revision_id=r["revision_id"],
        bundle_id=r["bundle_id"],
        source_filename=r["source_filename"],
        source_digest=r["source_digest"],
        source_format=r["source_format"],
        overall_status=r["overall_status"],
        verified_count=rep["verified_count"],
        mismatch_count=rep["mismatch_count"],
        missing_count=rep["missing_count"],
        unknown_count=rep["unknown_count"],
        unsupported_count=rep["unsupported_count"],
        items=[drawings.DrawingCheckItem(**it) for it in rep["items"]],
        limitations=rep.get("limitations", drawings.LIMITATIONS_CHECKER),
        author=r["author"],
        created=r["created"],
    )


def _drawing_check_context(
    report: drawings.DrawingCheckReport,
) -> tuple[ai_provider.G04EvidenceContext, str | None]:
    facts: list[ai_provider.EvidenceFact] = [
        ai_provider.EvidenceFact(
            fact_id="fact_check_summary",
            role="overall_status",
            relation=f"overall_status={report.overall_status}",
            statement=(
                f"Drawing check status is {report.overall_status}: {report.verified_count} verified, "
                f"{report.mismatch_count} mismatches, {report.missing_count} missing fields, "
                f"{report.unknown_count} unknown standards."
            ),
        )
    ]
    allowed_nums: list[float] = [
        float(report.verified_count),
        float(report.mismatch_count),
        float(report.missing_count),
        float(report.unknown_count),
    ]
    req_ids = ["fact_check_summary"]
    non_ok = [
        it
        for it in report.items
        if it.status
        in ("mismatch", "missing_required_field", "unreadable", "ambiguous", "unknown")
    ]
    for idx, it in enumerate(non_ok[:8]):
        fid = f"fact_item_{idx + 1}"
        # Never forward raw uploaded DXF text or unvalidated reasons to the model (indirect prompt injection).
        safe_field = (
            it.field_id
            if re.fullmatch(r"[A-Za-z0-9_-]{1,48}", it.field_id)
            else f"FIELD_{idx + 1}"
        )
        safe_expected = re.sub(r"[\x00-\x1f\x7f]+", " ", it.expected_rule).strip()[:120]
        safe_action = re.sub(r"[\x00-\x1f\x7f]+", " ", it.corrective_action).strip()[
            :140
        ]
        safe_obs_nums = (
            re.findall(r"-?\d+(?:\.\d+)?", it.observed_value)
            if it.observed_value
            and it.category
            in ("geometry_extent", "functional_dimension", "tolerance_or_standard")
            else []
        )
        obs_clause = (
            f" Observed numeric token(s): {', '.join(safe_obs_nums[:2])}."
            if safe_obs_nums
            else ""
        )
        facts.append(
            ai_provider.EvidenceFact(
                fact_id=fid,
                role=it.status,
                relation=f"field={safe_field};category={it.category};status={it.status}",
                statement=f"{safe_field} ({it.status}, expected {safe_expected}).{obs_clause} Action: {safe_action}",
            )
        )
        if it.status == "mismatch" and len(req_ids) < 4:
            req_ids.append(fid)
        for num_txt in [
            *re.findall(r"-?\d+(?:\.\d+)?", it.expected_rule),
            *safe_obs_nums[:4],
        ]:
            try:
                allowed_nums.append(float(num_txt))
            except ValueError:
                pass
    limits = [
        ai_provider.LimitationFact(
            limitation_id="lim_checker_scope",
            statement="Bounded ASCII DXF checker covers documented MechDex templates only; unconfigured tolerances and weld standards remain unknown.",
        ),
        ai_provider.LimitationFact(
            limitation_id="lim_advisory",
            statement="Advisory summary only; no drafting release or standards certification is granted.",
        ),
    ]
    skip_code = (
        "unsupported_drawing_format" if report.overall_status == "unsupported" else None
    )
    ctx = ai_provider.G04EvidenceContext(
        subject_id=report.id,
        kind="drawing_check",
        overall_status=report.overall_status,
        facts=facts,
        required_fact_ids=req_ids,
        limitations=limits,
        required_limitation_ids=["lim_checker_scope", "lim_advisory"],
        allowed_numbers=sorted(set(allowed_nums)),
    )
    return ctx, skip_code


def _alternatives_context(
    comp: alternatives.StructuralComparisonReport,
) -> tuple[ai_provider.G04EvidenceContext, str | None]:
    facts: list[ai_provider.EvidenceFact] = [
        ai_provider.EvidenceFact(
            fact_id="fact_comp_status",
            role="comparison_status",
            relation=f"comparison_status={comp.comparison_status}",
            statement=f"Structural comparison status is {comp.comparison_status}: {comp.summary}",
        )
    ]
    req_ids = ["fact_comp_status"]
    allowed_nums: list[float] = []
    if (
        comp.mass_delta_kg is not None
        and comp.baseline.cad_mass_kg is not None
        and comp.candidate.cad_mass_kg is not None
    ):
        facts.append(
            ai_provider.EvidenceFact(
                fact_id="fact_mass_delta",
                role="mass_delta_kg",
                quantity=comp.mass_delta_kg,
                relation="candidate_mass - baseline_mass (kg)",
                statement=f"CAD mass changed from {comp.baseline.cad_mass_kg:g} kg to {comp.candidate.cad_mass_kg:g} kg (delta {comp.mass_delta_kg:+g} kg).",
            )
        )
        allowed_nums.extend(
            [
                comp.baseline.cad_mass_kg,
                comp.candidate.cad_mass_kg,
                comp.mass_delta_kg,
                abs(comp.mass_delta_kg),
            ]
        )
    if comp.baseline.load_magnitude_n is not None:
        allowed_nums.append(comp.baseline.load_magnitude_n)
    if comp.candidate.load_magnitude_n is not None:
        allowed_nums.append(comp.candidate.load_magnitude_n)
    if (
        comp.stress_delta_mpa is not None
        and comp.baseline.max_von_mises_mpa is not None
        and comp.candidate.max_von_mises_mpa is not None
    ):
        facts.append(
            ai_provider.EvidenceFact(
                fact_id="fact_stress_delta",
                role="stress_delta_mpa",
                quantity=comp.stress_delta_mpa,
                relation="candidate_stress - baseline_stress (MPa)",
                statement=(
                    f"Max von Mises stress went from {comp.baseline.max_von_mises_mpa:g} MPa to "
                    f"{comp.candidate.max_von_mises_mpa:g} MPa (delta {comp.stress_delta_mpa:+g} MPa; SF {comp.baseline_safety_factor:g} vs {comp.candidate_safety_factor:g})."
                ),
            )
        )
        req_ids.append("fact_stress_delta")
        allowed_nums.extend(
            [
                comp.baseline.max_von_mises_mpa,
                comp.candidate.max_von_mises_mpa,
                comp.stress_delta_mpa,
                abs(comp.stress_delta_mpa),
            ]
        )
    if (
        comp.displacement_delta_mm is not None
        and comp.baseline.max_displacement_mm is not None
        and comp.candidate.max_displacement_mm is not None
    ):
        facts.append(
            ai_provider.EvidenceFact(
                fact_id="fact_disp_delta",
                role="displacement_delta_mm",
                quantity=comp.displacement_delta_mm,
                unit="mm",
                relation="candidate_displacement - baseline_displacement (mm)",
                statement=(
                    f"Max displacement changed from {comp.baseline.max_displacement_mm:g} mm to "
                    f"{comp.candidate.max_displacement_mm:g} mm (delta {comp.displacement_delta_mm:+g} mm)."
                ),
            )
        )
        allowed_nums.extend(
            [
                comp.baseline.max_displacement_mm,
                comp.candidate.max_displacement_mm,
                comp.displacement_delta_mm,
                abs(comp.displacement_delta_mm),
            ]
        )
    for idx, reason in enumerate(comp.incompatibility_reasons[:4]):
        fid = f"fact_incompat_{idx + 1}"
        facts.append(
            ai_provider.EvidenceFact(
                fact_id=fid,
                role="incompatibility",
                relation="comparability_check",
                statement=reason,
            )
        )
        if len(req_ids) < 3:
            req_ids.append(fid)

    limits = [
        ai_provider.LimitationFact(
            limitation_id="lim_external_fea",
            statement="External simulation evidence only; mass reduction alone never establishes safety or structural adequacy.",
        ),
        ai_provider.LimitationFact(
            limitation_id="lim_human_review",
            statement="Qualified engineering review is required; no design-code certification or fabrication release is granted.",
        ),
    ]
    skip_code = (
        "simulation_evidence_required"
        if comp.comparison_status == "simulation_evidence_required"
        else None
    )
    ctx = ai_provider.G04EvidenceContext(
        subject_id=comp.candidate.id,
        kind="structural_comparison",
        overall_status=comp.comparison_status,
        facts=facts,
        required_fact_ids=req_ids,
        limitations=limits,
        required_limitation_ids=["lim_external_fea", "lim_human_review"],
        allowed_numbers=sorted(set(allowed_nums)),
    )
    return ctx, skip_code


@router.post(
    "/projects/{project}/revisions/{key}/drawings/checks/{check_id}/explain",
    response_model=DrawingCheckExplanation,
)
def explain_drawing_check(
    request: Request,
    project: UUID,
    key: UUID,
    check_id: UUID,
) -> DrawingCheckExplanation:
    with transaction(request) as (db, actor):
        membership(db, actor, project)
        rep = _load_drawing_check_report(db, project, key, check_id)
        ctx, skip_code = _drawing_check_context(rep)
        actor_id = actor

    def _reauth(db, _actor) -> bool:
        _load_drawing_check_report(db, project, key, check_id)
        return False

    status_out, reason_code, _stale, expl, prov = _execute_bounded_inference(
        request,
        project=project,
        actor_id=actor_id,
        audit_prefix="ai.drawing_check",
        audit_subject=check_id,
        slot_key=(
            str(actor_id),
            str(project),
            str(key),
            "drawing_check",
            str(check_id),
        ),
        context=ctx,
        reauthorize_fn=_reauth,
        skip_code=skip_code,
        mode="g04",
    )
    return DrawingCheckExplanation(
        status=status_out,  # type: ignore[arg-type]
        reason_code=reason_code,
        check_report=rep,
        explanation=expl,
        provenance=prov,
    )


@router.post(
    "/projects/{project}/alternatives/compare/explain",
    response_model=AlternativesExplanation,
)
def explain_alternatives_comparison(
    request: Request,
    project: UUID,
    body: CompareExplainRequest,
) -> AlternativesExplanation:
    if body.baseline_id == body.candidate_id:
        raise HTTPException(
            409, "Choose distinct baseline and candidate evidence records."
        )
    with transaction(request) as (db, actor):
        membership(db, actor, project)
        base = alternatives._fetch_evidence_record(db, project, body.baseline_id)
        cand = alternatives._fetch_evidence_record(db, project, body.candidate_id)
        comp = alternatives.evaluate_comparison(project, base, cand)
        ctx, skip_code = _alternatives_context(comp)
        actor_id = actor

    def _reauth(db, _actor) -> bool:
        alternatives._fetch_evidence_record(db, project, body.baseline_id)
        alternatives._fetch_evidence_record(db, project, body.candidate_id)
        return False

    status_out, reason_code, _stale, expl, prov = _execute_bounded_inference(
        request,
        project=project,
        actor_id=actor_id,
        audit_prefix="ai.alternatives",
        audit_subject=body.candidate_id,
        slot_key=(
            str(actor_id),
            str(project),
            "alternatives",
            str(body.baseline_id),
            str(body.candidate_id),
        ),
        context=ctx,
        reauthorize_fn=_reauth,
        skip_code=skip_code,
        mode="g04",
    )
    return AlternativesExplanation(
        status=status_out,  # type: ignore[arg-type]
        reason_code=reason_code,
        comparison=comp,
        explanation=expl,
        provenance=prov,
    )
