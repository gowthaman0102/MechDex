"""Shared server-side corrective guidance, priority ranking, and revision intelligence."""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import Field

import ai_provider
import bundles
import components
import dashboard
import run_compare
import store
from contracts import Wire

MAX_WORKLIST_AI_ITEMS = 12
KINDS_ORDER = {
    "static": 0,
    "installation": 1,
    "removal": 2,
    "maintenance": 3,
    "tool": 4,
}
SEVERITY_ORDER = {"high": 0, "review": 1, "medium": 2, "low": 3, "none": 4}


def _fmt(val: float | None) -> str:
    if val is None:
        return "unavailable"
    rounded = round(val, 9)
    return "0" if abs(rounded) <= 1e-12 else f"{rounded:g}"


class ActionOption(Wire):
    action_id: str
    title: str
    category: Literal[
        "geometry_layout",
        "policy_review",
        "interface_disposition",
        "neighbor_recheck",
        "motion_envelope",
        "evidence_recovery",
        "retain_baseline",
    ]
    rationale: str
    target_condition: str
    assumptions: list[str]
    trade_offs: list[str]
    dependencies: list[str]
    verification_steps: list[str]
    eligible_fact_ids: list[str] = Field(default_factory=list)


class RelatedCheckRef(Wire):
    check_id: UUID
    kind: str
    state: str
    severity: str
    summary: str
    shared_occurrence_ids: list[UUID]
    spec_id: UUID | None = None
    result_id: UUID | None = None
    obstacle_id: UUID | None = None


class FocusedGuidance(Wire):
    subject_scope: Literal["static_pair", "path_obstacle", "path_whole"]
    subject_id: UUID
    project_id: UUID
    model_id: UUID
    revision_id: UUID
    run_id: UUID
    bundle_id: UUID | None = None
    spec_id: UUID | None = None
    obstacle_id: UUID | None = None
    scope_mode: Literal["bundle", "static_only", "single_check"]
    stale: bool = False
    inference_eligible: bool = True
    skip_code: str | None = None
    skip_reason: str | None = None
    condition_summary: str
    controlling_rule: str
    measured_condition: str
    target_condition: str
    affected_occurrences: list[UUID]
    affected_labels: list[str]
    actions: list[ActionOption]
    allowed_action_ids: list[str]
    related_checks: list[RelatedCheckRef]
    limitations: list[str]


class ScopeCoverage(Wire):
    scope_mode: Literal["bundle", "static_only"]
    total_checks: int
    static_checks_count: int
    path_checks_count: int
    obstacle_rows_count: int
    required_count: int
    optional_count: int
    passed_count: int
    failed_count: int
    review_count: int
    incomplete_count: int
    unsupported_count: int
    failed_to_compute_count: int
    blocking_count: int
    unrequested_kinds: list[str]
    ai_subset_limit: int = MAX_WORKLIST_AI_ITEMS
    ai_sent_ids: list[UUID]
    ai_omitted_ids: list[UUID]
    scope_disclosure: str


class WorklistGroup(Wire):
    group_id: str
    title: str
    occurrence_ids: list[UUID]
    occurrence_labels: list[str]
    check_ids: list[UUID]
    has_blockers: bool
    highest_band: str
    check_count: int
    static_count: int
    path_count: int
    note: str


class WorklistPriorityItem(Wire):
    priority_rank: int
    priority_band: Literal[
        "P1_blocker_or_missing_evidence",
        "P2_review_required",
        "P3_optional_issue",
        "P4_clear_retain",
    ]
    check_id: UUID
    kind: str
    spec_id: UUID | None = None
    result_id: UUID | None = None
    obstacle_id: UUID | None = None
    state: str
    severity: str
    required: bool
    blocking: bool
    metric_family: Literal[
        "overlap_mm3", "deficit_mm", "review", "missing_evidence", "clear"
    ]
    metric_value: float | None = None
    obstacle_count: int = 0
    priority_reason: str
    ordering_basis: str
    condition_summary: str
    affected_occurrences: list[UUID]
    affected_labels: list[str]
    related_check_ids: list[UUID]
    primary_action: ActionOption
    allowed_action_ids: list[str]
    inference_eligible: bool = True
    skip_reason: str | None = None


class EvaluationWorklist(Wire):
    project_id: UUID
    model_id: UUID
    revision_id: UUID
    run_id: UUID
    bundle_id: UUID | None = None
    stale: bool
    head: bool
    coverage: ScopeCoverage
    groups: list[WorklistGroup]
    items: list[WorklistPriorityItem]
    inference_eligible: bool
    skip_code: str | None = None
    skip_reason: str | None = None


class ComparisonSummaryCounts(Wire):
    total_compared_rows: int
    resolved_verified: int
    resolved_provisional_or_context: int
    improved_open: int
    persistent_issue: int
    worsened_issue: int
    new_issue: int
    still_clear: int
    review_required: int
    criteria_or_route_changed: int
    incomplete_or_unsupported: int
    unverified_or_dropped: int
    path_obstacle_count_baseline: int
    path_obstacle_count_target: int


class StaticVerificationDelta(Wire):
    delta_id: str
    previous_finding_id: UUID | None = None
    current_finding_id: UUID | None = None
    occurrence_ids: list[UUID]
    occurrence_labels: list[str]
    previous_status: str | None = None
    current_status: str | None = None
    previous_outcome: str | None = None
    current_outcome: str | None = None
    previous_gap_mm: float | None = None
    current_gap_mm: float | None = None
    gap_delta_mm: float | None = None
    previous_deficit_mm: float | None = None
    current_deficit_mm: float | None = None
    deficit_delta_mm: float | None = None
    previous_overlap_mm3: float | None = None
    current_overlap_mm3: float | None = None
    overlap_delta_mm3: float | None = None
    previous_minimum_mm: float | None = None
    current_minimum_mm: float | None = None
    minimum_delta_mm: float | None = None
    criteria_changed: bool = False
    correspondence_status: str
    correspondence_verified: bool
    mapping_event_ids: list[UUID] = Field(default_factory=list)
    verification_status: Literal[
        "verified_resolution",
        "resolved_provisional",
        "context_changed_pass",
        "criteria_changed_pass",
        "criteria_changed",
        "improved_but_open",
        "persistent_issue",
        "worsened_issue",
        "new_issue",
        "new_clear_check",
        "still_clear",
        "review_required",
        "incomplete",
        "unverified_correspondence",
        "dropped_or_unmatched_before",
    ]
    legacy_change: str
    physical_vs_policy_note: str
    reasons: list[str]


class PathVerificationDelta(Wire):
    delta_id: str
    kind: str
    lineage: str
    previous_result_id: UUID | None = None
    current_result_id: UUID | None = None
    spec_id: UUID | None = None
    target_occurrence_before: UUID | None = None
    target_occurrence_after: UUID | None = None
    previous_outcome: str | None = None
    current_outcome: str | None = None
    previous_gap_mm: float | None = None
    current_gap_mm: float | None = None
    gap_delta_mm: float | None = None
    previous_swept_overlap_mm3: float | None = None
    current_swept_overlap_mm3: float | None = None
    swept_overlap_delta_mm3: float | None = None
    previous_contact_interval_mm: tuple[float, float] | None = None
    current_contact_interval_mm: tuple[float, float] | None = None
    route_changed: bool = False
    route_changed_fields: list[str] = Field(default_factory=list)
    criteria_changed: bool = False
    binding_status: str
    inherited_unbound_target: bool = False
    obstacle_verification_ok: bool = True
    missing_obstacles: list[UUID] = Field(default_factory=list)
    obstacle_count_before: int = 0
    obstacle_count_after: int = 0
    verification_status: Literal[
        "verified_resolution",
        "improved_but_open",
        "persistent_issue",
        "worsened_issue",
        "new_issue",
        "new_clear_check",
        "still_clear",
        "review_required",
        "criteria_changed",
        "route_changed",
        "context_changed",
        "incomplete_or_unsupported",
        "unverified_correspondence",
        "dropped_check",
    ]
    legacy_change: str
    physical_vs_policy_note: str
    reasons: list[str]


class RevisionIntelligence(Wire):
    project_id: UUID
    model_id: UUID
    baseline_revision_id: UUID
    target_revision_id: UUID
    baseline_run_id: UUID
    target_run_id: UUID
    baseline_bundle_id: UUID | None = None
    target_bundle_id: UUID | None = None
    baseline_number: int
    target_number: int
    baseline_lineage: Literal["same_revision", "direct_parent", "earlier_revision"]
    scope_mode: Literal["bundle", "static_only"]
    geometry_changed: bool
    classification_changed: bool
    engine_changed: bool
    scope_changed: bool
    stale_target: bool
    mapping_version: int
    summary_counts: ComparisonSummaryCounts
    allowed_assessments: list[str]
    static_deltas: list[StaticVerificationDelta]
    path_deltas: list[PathVerificationDelta]
    new_risks: list[str]
    remaining_checklist: list[str]
    unverified_items: list[str]
    inference_eligible: bool
    skip_code: str | None = None
    skip_reason: str | None = None


def _part_label_map(parts: list[dict[str, Any]]) -> dict[UUID, str]:
    out: dict[UUID, str] = {}
    for idx, p in enumerate(parts):
        pid = UUID(str(p["id"]))
        out[pid] = str(p.get("label") or f"Solid {idx + 1:02}")
    return out


def _neighbor_action(
    neighbor_ids: list[UUID], labels: dict[UUID, str], fact_ids: list[str]
) -> ActionOption | None:
    if not neighbor_ids:
        return None
    names = ", ".join(
        labels.get(oid, f"Occurrence {str(oid)[:8]}") for oid in neighbor_ids[:4]
    )
    return ActionOption(
        action_id="act_recheck_shared_neighbors",
        title="Recheck connected checks sharing affected components",
        category="neighbor_recheck",
        rationale=(
            f"{len(neighbor_ids)} other check(s) share component(s) ({names}). Sharing a component is a reason to recheck adjacent pairs/paths, never proof of a single root cause."
        ),
        target_condition="All related static pairs and path checks remain clear after any layout change",
        assumptions=[
            "Moving or resizing one shared solid can alter gaps on neighboring checks."
        ],
        trade_offs=[
            "Layout adjustments that relieve one finding may reduce clearance on a neighbor."
        ],
        dependencies=[f"Shared component(s): {names}"],
        verification_steps=[
            "After uploading a corrected STEP revision, verify related checks in Revision Comparison and Inspector.",
            "Confirm occurrence mappings before revalidating the target bundle.",
        ],
        eligible_fact_ids=fact_ids,
    )


def _related_checks_for_occurrences(
    occ_ids: set[UUID],
    self_check_id: UUID,
    static_pairs: list[dict[str, Any]],
    motions: list[dict[str, Any]],
    labels: dict[UUID, str],
) -> list[RelatedCheckRef]:
    refs: list[RelatedCheckRef] = []
    for p in static_pairs:
        pid = UUID(str(p["id"]))
        if pid == self_check_id:
            continue
        pair_occs = {UUID(str(p["left_id"])), UUID(str(p["right_id"]))}
        shared = sorted(occ_ids & pair_occs, key=str)
        if shared:
            refs.append(
                RelatedCheckRef(
                    check_id=pid,
                    kind="static",
                    state=str(p["status"]),
                    severity=str(p["severity"]),
                    summary=(
                        f"{labels.get(UUID(str(p['left_id'])), 'Part')} / "
                        f"{labels.get(UUID(str(p['right_id'])), 'Part')}: {p['status']} ({_fmt(float(p['gap']))} mm)"
                    ),
                    shared_occurrence_ids=shared,
                )
            )
    for m in motions:
        mid = UUID(str(m["id"]))
        if mid == self_check_id:
            continue
        target_id = (
            (m.get("inputs") or {})
            .get("spec", {})
            .get("normalized", {})
            .get("target_id")
        )
        m_occs: set[UUID] = set()
        if target_id:
            m_occs.add(UUID(str(target_id)))
        primary_obs: UUID | None = None
        for o in m.get("obstacles") or []:
            oid = UUID(str(o["obstacle_id"]))
            if o.get("outcome") != "clear":
                m_occs.add(oid)
                if primary_obs is None:
                    primary_obs = oid
        if not m_occs and m.get("obstacles"):
            first_obs = UUID(str(m["obstacles"][0]["obstacle_id"]))
            m_occs.add(first_obs)
            primary_obs = first_obs
        shared = sorted(occ_ids & m_occs, key=str)
        if shared:
            refs.append(
                RelatedCheckRef(
                    check_id=mid,
                    kind=str(m["kind"]),
                    state=str(m["outcome"]),
                    severity="high" if m["outcome"] == "blocked" else "review",
                    summary=f"{m['kind']} path: {m['outcome']}",
                    shared_occurrence_ids=shared,
                    spec_id=UUID(str(m["spec_id"])),
                    result_id=mid,
                    obstacle_id=primary_obs,
                )
            )
    return refs


def _pair_num(row: dict[str, Any], short_key: str, long_key: str) -> float | None:
    raw = row.get(short_key)
    if raw is None:
        raw = row.get(long_key)
    return float(raw) if raw is not None else None


def _flat_obs(obs: dict[str, Any]) -> dict[str, Any]:
    meas = obs.get("measurement")
    return dict(meas) if isinstance(meas, dict) else dict(obs)


def build_focused_static_guidance(
    *,
    project_id: UUID,
    model_id: UUID,
    revision_id: UUID,
    run_id: UUID,
    bundle_id: UUID | None,
    stale: bool,
    evidence: dict[str, Any],
    finding_row: dict[str, Any],
    motions: list[dict[str, Any]] | None = None,
) -> FocusedGuidance:
    """Build deterministic corrective guidance for a single static pair finding."""
    parts = evidence.get("parts") or []
    labels = _part_label_map(parts)
    fid = UUID(str(finding_row["id"]))
    occ_left = UUID(str(finding_row["left_id"]))
    occ_right = UUID(str(finding_row["right_id"]))
    affected = [occ_left, occ_right]
    aff_labels = [labels.get(occ_left, "Part A"), labels.get(occ_right, "Part B")]
    ev = finding_row.get("evaluation") or {}
    rule = ev.get("rule")
    outcome = ev.get("outcome") or (
        "incomplete" if finding_row["status"] == "incomplete" else "unknown"
    )
    geometric = ev.get("geometric") or "unknown"
    gap_mm = _pair_num(finding_row, "gap", "gap_mm") or 0.0
    overlap_mm3 = _pair_num(finding_row, "overlap", "overlap_mm3") or 0.0
    deficit_mm = _pair_num(finding_row, "deficit", "deficit_mm")
    req_min = (
        float(rule["minimum_mm"])
        if rule and rule.get("minimum_mm") is not None
        else None
    )
    spare_mm = (
        max(0.0, gap_mm - req_min)
        if outcome == "pass" and req_min is not None and deficit_mm == 0.0
        else None
    )
    tol_mm = float(rule.get("tolerance_mm") or 0.0) if rule else None
    contact_tol = float(ev.get("contact_tolerance_mm") or 1e-7)
    vol_tol = float(ev.get("volume_tolerance_mm3") or 1e-6)

    basis_txt = ai_provider.sanitize_basis(ev.get("basis"))
    rule_desc = (
        f"Required >= {_fmt(req_min)} mm ({basis_txt}, v{rule.get('version')}, tolerance {_fmt(tol_mm)} mm, contact {'allowed' if rule.get('contact_allowed') else 'disallowed'})"
        if rule
        else f"No active rule ({basis_txt})"
    )

    fact_ctx = ai_provider.EvidenceContext(
        finding_id=fid,
        status=str(finding_row["status"]),
        outcome=str(outcome),
        severity=str(finding_row["severity"]),
        geometric=str(geometric),
        gap_mm=gap_mm,
        required_minimum_mm=req_min,
        deficit_mm=deficit_mm,
        spare_mm=spare_mm,
        overlap_mm3=overlap_mm3,
        contact_allowed=bool(rule.get("contact_allowed")) if rule else None,
        tolerance_mm=tol_mm,
        contact_tolerance_mm=contact_tol,
        volume_tolerance_mm3=vol_tol,
        rule_scope=rule.get("scope") if rule else None,
        rule_version=rule.get("version") if rule else None,
        rule_id=str(rule["id"]) if rule and rule.get("id") else None,
        basis=basis_txt,
    )
    fact_ids = [f.fact_id for f in fact_ctx.facts]

    actions: list[ActionOption] = []
    skip_code: str | None = None
    skip_reason: str | None = None
    inference_eligible = True

    related = _related_checks_for_occurrences(
        set(affected), fid, evidence.get("pairs") or [], motions or [], labels
    )
    related_occs = sorted(
        {o for ref in related for o in ref.shared_occurrence_ids}, key=str
    )

    if outcome == "incomplete" or rule is None:
        if not ev or not ev.get("clearance_complete", True):
            inference_eligible = False
            skip_code = "incomplete_clearance_measurement"
            skip_reason = "Static clearance calculation was incomplete; AI synthesis skipped until geometry is valid."
            cond = "Clearance computation incomplete"
            target_cond = "Obtain complete Open CASCADE distance/overlap measurements"
            actions.append(
                ActionOption(
                    action_id="act_retry_computation",
                    title="Inspect STEP solids and rerun validation",
                    category="evidence_recovery",
                    rationale="Measurement completeness flag is false; no verified distance verdict exists.",
                    target_condition=target_cond,
                    assumptions=[
                        "STEP solids must be closed, valid manifold B-rep bodies."
                    ],
                    trade_offs=["Cannot evaluate rules until valid geometry exists."],
                    dependencies=[
                        "Upload corrected STEP revision if solids failed healing."
                    ],
                    verification_steps=[
                        "Check STEP solid validity in CAD export.",
                        "Upload repaired STEP revision or rerun static evaluation.",
                    ],
                    eligible_fact_ids=[
                        i
                        for i in fact_ids
                        if i in ("fact_incomplete_measurement", "fact_missing_rule")
                    ]
                    or fact_ids[:1],
                )
            )
        else:
            cond = f"No active margin rule governs this pair (measured gap {_fmt(gap_mm)} mm)"
            target_cond = (
                "Define and apply an active project, model, class, or pair minimum rule"
            )
            actions.append(
                ActionOption(
                    action_id="act_supply_missing_rule",
                    title="Assign an applicable minimum clearance rule",
                    category="policy_review",
                    rationale="Measured geometry is present, but no active rule resolved for this pair.",
                    target_condition=target_cond,
                    assumptions=[
                        "Policy resolution checks occurrence, confirmed class, model, then project rule."
                    ],
                    trade_offs=[
                        "Assigning a rule changes evaluation criteria, not the physical CAD gap."
                    ],
                    dependencies=[
                        "Owner permission is required to configure clearance rules."
                    ],
                    verification_steps=[
                        "Configure project/model/class/occurrence minimum clearance rule.",
                        "Confirm configuration and run Reevaluate.",
                    ],
                    eligible_fact_ids=[
                        i
                        for i in fact_ids
                        if i in ("fact_missing_rule", "fact_measured_gap")
                    ]
                    or fact_ids[:1],
                )
            )
    elif geometric == "clash":
        cond = f"Hard clash: common overlap volume {_fmt(overlap_mm3)} mm³ (measured gap {_fmt(gap_mm)} mm)"
        target_cond = f"Zero clash overlap (<= {_fmt(vol_tol)} mm³) and >= {_fmt(req_min)} mm clearance"
        actions.append(
            ActionOption(
                action_id="act_resolve_overlap_fit",
                title="Eliminate interfering overlap between solids and restore required clearance",
                category="geometry_layout",
                rationale=(
                    f"Solids overlap by {_fmt(overlap_mm3)} mm³ (> {_fmt(vol_tol)} mm³ threshold). Common volume quantifies occupied space only and cannot determine a directional penetration depth."
                ),
                target_condition=target_cond,
                assumptions=[
                    "Solids represent physical parts not intended to share material space."
                ],
                trade_offs=[
                    "Repositioning or trimming solids may alter gaps with connected neighbors."
                ],
                dependencies=[
                    "May require updating adjacent mates or mounting brackets."
                ],
                verification_steps=[
                    "Inspect conflicting faces in 3D CAD and separate/trim intersecting features.",
                    "Upload corrected STEP revision, verify occurrence mapping, and Reevaluate bundle.",
                ],
                eligible_fact_ids=[
                    i
                    for i in fact_ids
                    if i
                    in (
                        "fact_overlap_volume",
                        "fact_measured_gap",
                        "fact_policy_minimum",
                    )
                ]
                or fact_ids[:1],
            )
        )
        actions.append(
            ActionOption(
                action_id="act_review_policy_vs_design",
                title="Verify component classification and intended assembly contact policy",
                category="policy_review",
                rationale="If overlap reflects an intentional interference fit or superseded rule, verify policy before modifying CAD (policy edits never fix unintended collision).",
                target_condition="Confirmed component class and explicit rule matching engineering intent",
                assumptions=[
                    "Requires owner authority for rules and reviewer confirmation for class links."
                ],
                trade_offs=[
                    "Changing policy never eliminates physical intersection volume."
                ],
                dependencies=["Confirm class mappings in Review before revalidation."],
                verification_steps=[
                    "Inspect applied rule version and component class assignments.",
                    "Revalidate bundle to record immutable snapshot.",
                ],
                eligible_fact_ids=[
                    i
                    for i in fact_ids
                    if i in ("fact_policy_minimum", "fact_overlap_volume")
                ]
                or fact_ids[:1],
            )
        )
    elif outcome == "review":
        cond = f"Geometric contact at {_fmt(gap_mm)} mm (threshold {_fmt(contact_tol)} mm); contact disallowed under rule"
        target_cond = f"Either separate parts to >= {_fmt(req_min)} mm minimum clearance or document explicit allowed-contact policy"
        actions.append(
            ActionOption(
                action_id="act_review_contact_permission",
                title="Verify whether touching geometry is an intended mating interface",
                category="interface_disposition",
                rationale=(
                    f"Parts touch within the {_fmt(contact_tol)} mm geometric contact classification threshold (overlap <= {_fmt(vol_tol)} mm³), not because a clearance threshold failed. Active rule ({_fmt(req_min)} mm minimum) disallows unpermitted contact."
                ),
                target_condition=target_cond,
                assumptions=[
                    "Intended zero-gap mating requires explicit policy permission rather than forcing an artificial gap."
                ],
                trade_offs=[
                    "Allowing contact via policy requires explicit engineering justification and owner rule update; separating parts requires CAD edit."
                ],
                dependencies=["Reviewer sign-off and owner rule version control."],
                verification_steps=[
                    "Inspect touching faces in 3D via Locate pair in 3D.",
                    "If contact is unintentional, widen gap to >= minimum in CAD and upload corrected STEP.",
                    "If contact is intentional mating, update policy contact permission and revalidate.",
                ],
                eligible_fact_ids=[
                    i
                    for i in fact_ids
                    if i
                    in (
                        "fact_contact_classification",
                        "fact_contact_policy",
                        "fact_measured_gap",
                    )
                ]
                or fact_ids[:1],
            )
        )
        actions.append(
            ActionOption(
                action_id="act_investigate_clearance_layout",
                title="Investigate separating touching solids toward minimum clearance",
                category="geometry_layout",
                rationale=f"If touching is unintended, increase separation toward {_fmt(req_min)} mm subject to functional constraints; deficit cannot infer a translation vector.",
                target_condition=f"Measured gap >= {_fmt(req_min)} mm",
                assumptions=["Functional mating does not require direct contact here."],
                trade_offs=["Moving either part may affect adjacent clearances."],
                dependencies=["Recheck shared occurrences in neighbors."],
                verification_steps=[
                    "Upload corrected STEP revision and verify mapped pair gap >= minimum.",
                ],
                eligible_fact_ids=[
                    i
                    for i in fact_ids
                    if i
                    in (
                        "fact_contact_policy",
                        "fact_measured_gap",
                        "fact_contact_classification",
                    )
                ]
                or fact_ids[:1],
            )
        )
    elif outcome == "fail":
        cond = f"Clearance shortfall of {_fmt(deficit_mm)} mm (measured {_fmt(gap_mm)} mm vs {_fmt(req_min)} mm required)"
        target_cond = f"Measured gap >= {_fmt(req_min)} mm (resolve {_fmt(deficit_mm)} mm shortfall)"
        actions.append(
            ActionOption(
                action_id="act_investigate_clearance_layout",
                title=f"Investigate spacing or layout adjustment (resolve {_fmt(deficit_mm)} mm shortfall)",
                category="geometry_layout",
                rationale=(
                    f"Measured gap ({_fmt(gap_mm)} mm) is {_fmt(deficit_mm)} mm below required {_fmt(req_min)} mm. A scalar deficit cannot determine a translation vector; evaluate packaging directions within assembly constraints."
                ),
                target_condition=target_cond,
                assumptions=[
                    "Assembly envelopes allow relocation, reshaping, or fastener adjustment."
                ],
                trade_offs=[
                    "Widening this pair gap may shrink clearances to adjacent components or paths."
                ],
                dependencies=[
                    "Verify movement impact on neighboring occurrences and motion envelopes."
                ],
                verification_steps=[
                    "Evaluate candidate geometry/layout modification in CAD.",
                    "Upload corrected STEP revision, confirm occurrence mapping, and Reevaluate bundle.",
                ],
                eligible_fact_ids=[
                    i
                    for i in fact_ids
                    if i
                    in (
                        "fact_clearance_deficit",
                        "fact_measured_gap",
                        "fact_policy_minimum",
                    )
                ]
                or fact_ids[:1],
            )
        )
        actions.append(
            ActionOption(
                action_id="act_review_policy_vs_design",
                title="Audit applicable clearance rule and pair classification",
                category="policy_review",
                rationale=(
                    f"Verify that rule v{rule.get('version') if rule else '?'} ({_fmt(req_min)} mm, {basis_txt}) is intended for these components before altering CAD; relaxing a rule never increases physical separation."
                ),
                target_condition="Confirmed authoritative rule or documented new rule version",
                assumptions=[
                    "Policy changes require project owner role and justification."
                ],
                trade_offs=[
                    "Lowering policy minimum changes compliance verdict only, keeping physical gap fixed."
                ],
                dependencies=[
                    "Confirmed class assignments affect class-scoped rule precedence."
                ],
                verification_steps=[
                    "Review rule reference and component class assignments in workspace.",
                    "If rule version is updated by owner, revalidate to generate a fresh snapshot.",
                ],
                eligible_fact_ids=[
                    i
                    for i in fact_ids
                    if i in ("fact_policy_minimum", "fact_clearance_deficit")
                ]
                or fact_ids[:1],
            )
        )
    else:  # pass
        spare_txt = (
            f"{_fmt(spare_mm)} mm spare"
            if spare_mm is not None
            else "within policy allowance"
        )
        cond = f"Clearance passes at {_fmt(gap_mm)} mm against {_fmt(req_min)} mm minimum ({spare_txt})"
        target_cond = f"Maintain >= {_fmt(req_min)} mm during any related edits"
        actions.append(
            ActionOption(
                action_id="act_preserve_clear_check",
                title="Retain verified clearance; recheck only if neighboring parts change",
                category="retain_baseline",
                rationale=f"Pair already clears requirement ({_fmt(gap_mm)} mm vs {_fmt(req_min)} mm; deficit {_fmt(deficit_mm)} mm). No defect exists on this pair.",
                target_condition=target_cond,
                assumptions=[
                    "No hidden unmodeled motion sweep touches this pair unless covered in bundle paths."
                ],
                trade_offs=[
                    "Ensure unrelated edits for failing pairs do not consume this spare margin."
                ],
                dependencies=[
                    "Revalidate if either occurrence is moved in a later STEP revision."
                ],
                verification_steps=[
                    "Confirm comparison shows Still clear across subsequent revisions."
                ],
                eligible_fact_ids=[
                    i
                    for i in fact_ids
                    if i
                    in (
                        "fact_clearance_spare",
                        "fact_measured_gap",
                        "fact_unused_comparison_tolerance",
                    )
                ]
                or fact_ids[:1],
            )
        )

    neighbor_opt = _neighbor_action(
        related_occs,
        labels,
        [
            i
            for i in fact_ids
            if i
            in (
                "fact_measured_gap",
                "fact_policy_minimum",
                "fact_overlap_volume",
                "fact_contact_classification",
            )
        ]
        or fact_ids[:1],
    )
    if neighbor_opt and outcome != "pass":
        actions.append(neighbor_opt)

    if stale:
        actions.append(
            ActionOption(
                action_id="act_revalidate_current_scope",
                title="Revalidate current configuration (snapshot is stale or historical)",
                category="evidence_recovery",
                rationale="Rules, mappings, or latest revision state have changed since this run/bundle was recorded.",
                target_condition="Fresh validation bundle matching active configuration",
                assumptions=[
                    "Historical results remain inspectable for baseline reference."
                ],
                trade_offs=["Approval decisions require an up-to-date head bundle."],
                dependencies=["Run Reevaluate from workspace validation panel."],
                verification_steps=[
                    "Confirm current configuration hash and trigger Reevaluate."
                ],
                eligible_fact_ids=fact_ids[:1],
            )
        )

    limitations = [
        "Advisory recommendations only; no action option alters CAD geometry, silently relaxes rules, or grants approval.",
        "Measured scalar shortfalls and overlap volumes cannot specify an unambiguous 3D translation direction.",
        "Checks apply strictly to static solid pair separation; motion paths require separate validation checks.",
    ]
    if stale:
        limitations.append(
            "Evaluation is stale or historical relative to current revision/policy state."
        )

    return FocusedGuidance(
        subject_scope="static_pair",
        subject_id=fid,
        project_id=project_id,
        model_id=model_id,
        revision_id=revision_id,
        run_id=run_id,
        bundle_id=bundle_id,
        scope_mode="bundle" if bundle_id else "static_only",
        stale=stale,
        inference_eligible=inference_eligible,
        skip_code=skip_code,
        skip_reason=skip_reason,
        condition_summary=cond,
        controlling_rule=rule_desc,
        measured_condition=f"Gap {_fmt(gap_mm)} mm · Overlap {_fmt(overlap_mm3)} mm³ · Geometric {geometric} · Deficit {_fmt(deficit_mm)} mm",
        target_condition=target_cond,
        affected_occurrences=affected,
        affected_labels=aff_labels,
        actions=actions[:5],
        allowed_action_ids=[a.action_id for a in actions[:5]],
        related_checks=related,
        limitations=limitations,
    )


def build_focused_path_guidance(
    *,
    project_id: UUID,
    model_id: UUID,
    revision_id: UUID,
    bundle_id: UUID | None,
    stale: bool,
    pr: dict[str, Any],
    obs_rows: list[dict[str, Any]],
    selected_obs: dict[str, Any] | None,
    static_evidence: dict[str, Any],
    sibling_motions: list[dict[str, Any]] | None = None,
) -> FocusedGuidance:
    """Build deterministic corrective guidance for a saved path result or selected obstacle."""
    rid = UUID(str(pr["id"]))
    spec_id = UUID(str(pr["spec_id"]))
    inputs = pr["inputs"]
    norm = inputs["spec"]["normalized"]
    kind = str(pr.get("kind") or norm.get("kind") or "installation")
    env = norm.get("envelope")
    travel = float(norm["travel"]) if norm.get("travel") is not None else None
    moving = env is None or (travel is not None and travel > 0.0)
    envelope_mode = "moving_occurrence" if moving else "stationary_envelope"
    labels = _part_label_map(static_evidence.get("parts") or [])

    flat_obs_rows = [_flat_obs(o) for o in obs_rows]
    sel_flat = _flat_obs(selected_obs) if selected_obs is not None else None

    target_id = UUID(str(norm["target_id"])) if norm.get("target_id") else None
    obs_uuid = UUID(str(sel_flat["obstacle_id"])) if sel_flat else None
    affected: list[UUID] = [x for x in (target_id, obs_uuid) if x is not None]
    if not affected:
        affected = [UUID(str(o["obstacle_id"])) for o in flat_obs_rows[:2]]
    aff_labels = [labels.get(x, f"Occurrence {str(x)[:8]}") for x in affected]

    subject_id = obs_uuid or rid
    subject_scope: Literal["path_obstacle", "path_whole"] = (
        "path_obstacle" if obs_uuid else "path_whole"
    )
    whole_outcome = str(pr["outcome"])
    reason_text = pr.get("reason")
    retryable = bool(pr.get("retryable"))

    reason_lower = (reason_text or "").lower()
    skip_code: str | None = None
    if retryable:
        skip_code = "failed_to_compute_retryable"
    elif (
        "target" in reason_lower
        or "mapping" in reason_lower
        or not norm.get("target_id")
    ):
        skip_code = "missing_target_binding"
    elif any(
        tok in reason_lower
        for tok in (
            "supported",
            "only fixed",
            "curved",
            "rotation",
            "multi-solid",
            "verified box",
        )
    ):
        skip_code = "unsupported_path_spec"
    elif whole_outcome == "incomplete" and not flat_obs_rows:
        skip_code = "incomplete_path_evidence"

    # Also build PathEvidenceContext to inspect catalog facts cleanly
    path_facts_model, ctx = ai_service_path_facts_helper(pr, obs_rows, sel_flat)
    fact_ids = [f.fact_id for f in ctx.facts]

    related = _related_checks_for_occurrences(
        set(affected),
        rid,
        static_evidence.get("pairs") or [],
        sibling_motions or [],
        labels,
    )
    related_occs = sorted(
        {o for r in related for o in r.shared_occurrence_ids}, key=str
    )

    actions: list[ActionOption] = []
    sel_outcome = str(sel_flat["outcome"]) if sel_flat else whole_outcome
    sel_geom = str(sel_flat["geometric"]) if sel_flat else "unknown"
    sel_role = str(sel_flat["role"]) if sel_flat else "path"
    permitted_iface = bool(sel_flat.get("permitted_interface")) if sel_flat else False

    res_entry = (
        inputs["resolution"].get(str(sel_flat["obstacle_id"]), {})
        if sel_flat
        else next(iter(inputs["resolution"].values()), {})
    )
    rule = res_entry.get("rule") if isinstance(res_entry, dict) else None
    basis_txt = ai_provider.sanitize_basis(
        res_entry.get("basis") if isinstance(res_entry, dict) else None
    )
    req_min = (
        float(rule["minimum_mm"])
        if rule and rule.get("minimum_mm") is not None
        else None
    )
    rule_desc = (
        f"Path {kind} rule: >= {_fmt(req_min)} mm ({basis_txt}, v{rule.get('version')}, contact {'allowed' if rule.get('contact_allowed') else 'disallowed'})"
        if rule
        else f"No active {kind} rule ({basis_txt})"
    )

    inference_eligible = skip_code is None
    skip_reason: str | None = None

    if skip_code == "failed_to_compute_retryable":
        skip_reason = "Path evaluation encountered a retryable worker failure; AI synthesis bypassed."
        cond = f"{kind} check failed to compute (retryable): {reason_text or 'CAD timeout/error'}"
        target_cond = "Retry path evaluation with fresh request key"
        actions.append(
            ActionOption(
                action_id="act_retry_computation",
                title="Retry path evaluation cleanly",
                category="evidence_recovery",
                rationale="CAD path computation did not finish; no verified clearance verdict exists.",
                target_condition=target_cond,
                assumptions=[
                    "Original STEP solids and path specification remain valid."
                ],
                trade_offs=[
                    "Cannot assess clearance or approve bundle until path calculation succeeds."
                ],
                dependencies=[
                    "Use Reevaluate / Retry path check with a new request key."
                ],
                verification_steps=[
                    "Run path evaluation or Reevaluate bundle and confirm retryable=false."
                ],
                eligible_fact_ids=[
                    i for i in fact_ids if i == "fact_whole_path_outcome"
                ]
                or fact_ids[:1],
            )
        )
    elif skip_code == "missing_target_binding":
        skip_reason = (
            "Inherited path target binding is unresolved; AI synthesis bypassed."
        )
        cond = f"Unresolved target correspondence on {kind} path ({reason_text or 'missing target binding'})"
        target_cond = "Confirm parent-to-target occurrence mapping and re-evaluate path"
        actions.append(
            ActionOption(
                action_id="act_resolve_mapping_and_revalidate",
                title="Confirm target occurrence correspondence on parent revision",
                category="evidence_recovery",
                rationale="Inherited path specifications never bind automatically across ambiguous or unconfirmed occurrences.",
                target_condition=target_cond,
                assumptions=[
                    "Equivalent physical component exists in the target STEP revision."
                ],
                trade_offs=[
                    "Requires reviewer mapping confirmation before target bundle evaluation can complete."
                ],
                dependencies=[
                    "Inspect parent candidates, propose/confirm mapping link, then re-evaluate."
                ],
                verification_steps=[
                    "Open revision occurrence mapping candidates and propose/confirm target solid.",
                    "Inspect derived path binding and Reevaluate validation bundle.",
                ],
                eligible_fact_ids=[
                    i for i in fact_ids if i == "fact_whole_path_outcome"
                ]
                or fact_ids[:1],
            )
        )
    elif (
        skip_code in ("unsupported_path_spec", "incomplete_path_evidence")
        and not flat_obs_rows
    ):
        skip_reason = f"Path evidence unavailable or outside supported fixed-linear/envelope scope ({reason_text or skip_code})."
        cond = f"Unsupported or uncomputed {kind} specification: {reason_text or whole_outcome}"
        target_cond = "Express check as supported fixed-orientation linear stroke or stationary box/cylinder envelope"
        actions.append(
            ActionOption(
                action_id="act_use_linear_envelope_or_defer",
                title="Replace unsupported motion with supported linear/envelope check or defer to manual CAD",
                category="motion_envelope",
                rationale="Motion kernel evaluates fixed-orientation straight-line strokes and stationary box/cylinder envelopes only.",
                target_condition=target_cond,
                assumptions=[
                    "Curved trajectories and non-zero rotations cannot be approximated safely by a straight axis."
                ],
                trade_offs=[
                    "Curved paths require manual CAD sweep verification outside the automated kernel."
                ],
                dependencies=["Do not treat unsupported checks as cleared."],
                verification_steps=[
                    "Define fixed-linear path segments or mark check as manual verification scope."
                ],
                eligible_fact_ids=[
                    i for i in fact_ids if i == "fact_whole_path_outcome"
                ]
                or fact_ids[:1],
            )
        )
    elif sel_outcome == "incomplete" or rule is None:
        cond = f"Incomplete {kind} verdict on selected {sel_role} ({reason_text or 'missing margin rule'})"
        target_cond = f"Assign an active {kind} path rule and re-evaluate"
        if inference_eligible:
            inference_eligible = False
            skip_code = "incomplete_obstacle_evidence"
            skip_reason = (
                "Selected obstacle lacks complete rule or calculation evidence."
            )
        actions.append(
            ActionOption(
                action_id="act_supply_missing_rule",
                title=f"Configure active {kind} rule or missing inputs",
                category="policy_review",
                rationale=f"No active {kind} path rule resolved for this obstacle ({basis_txt}).",
                target_condition=target_cond,
                assumptions=["Owner permission is needed to create/update path rules."],
                trade_offs=["Rule margin does not move geometry."],
                dependencies=["Run Reevaluate after rule configuration."],
                verification_steps=[
                    f"Add {kind} rule under Path rules and trigger Reevaluate."
                ],
                eligible_fact_ids=[
                    i
                    for i in fact_ids
                    if i
                    in (
                        "fact_path_missing_rule",
                        "fact_whole_path_outcome",
                        "fact_selected_verdict",
                    )
                ]
                or fact_ids[:1],
            )
        )
    elif sel_outcome == "clear":
        if whole_outcome != "clear":
            cond = f"Selected {sel_role} is clear ({'permitted interface' if permitted_iface else 'sufficient margin'}), while overall {kind} path outcome is '{whole_outcome}'"
            target_cond = "Retain this obstacle/mount disposition and resolve blocking obstacles elsewhere on the path"
            actions.append(
                ActionOption(
                    action_id="act_verify_mount_interface"
                    if permitted_iface
                    else "act_preserve_clear_check",
                    title=(
                        "Retain permitted attachment interface; focus remediation on blocking obstacle(s)"
                        if permitted_iface
                        else "Retain clear obstacle clearance; inspect remaining blocking obstacles"
                    ),
                    category="interface_disposition"
                    if permitted_iface
                    else "retain_baseline",
                    rationale=f"One clear {sel_role} never establishes whole-path clearance because overall path outcome is '{whole_outcome}'.",
                    target_condition=target_cond,
                    assumptions=[
                        "Other obstacles along the same path still block clearance."
                    ],
                    trade_offs=[
                        "Modifying target trajectory to clear another blocker may alter clearance here."
                    ],
                    dependencies=[
                        "Select blocked obstacle(s) in Inspector Checks list to view blockers."
                    ],
                    verification_steps=[
                        "Inspect all non-clear obstacles on this path result.",
                        "Revalidate whole path after resolving blockers.",
                    ],
                    eligible_fact_ids=[
                        i
                        for i in fact_ids
                        if i
                        in (
                            "fact_selected_verdict",
                            "fact_whole_path_outcome",
                            "fact_path_spare",
                        )
                    ]
                    or fact_ids[:1],
                )
            )
        else:
            cond = f"Selected {sel_role} and overall {kind} path are clear (minimum gap {_fmt(path_facts_model.minimum_gap_mm)} mm)"
            target_cond = f"Maintain >= {_fmt(req_min)} mm margin across path"
            actions.append(
                ActionOption(
                    action_id="act_preserve_clear_check",
                    title="Retain current path configuration",
                    category="retain_baseline",
                    rationale="Evaluated path satisfies configured margin rules with no collisions.",
                    target_condition=target_cond,
                    assumptions=[
                        "Applies strictly to defined frame, direction/envelope, and static target pose."
                    ],
                    trade_offs=[
                        "Recheck if neighboring parts or mount interfaces move."
                    ],
                    dependencies=[],
                    verification_steps=[
                        "Confirm Still clear in baseline-to-target revision comparisons."
                    ],
                    eligible_fact_ids=[
                        i
                        for i in fact_ids
                        if i
                        in (
                            "fact_path_spare",
                            "fact_selected_verdict",
                            "fact_whole_path_outcome",
                        )
                    ]
                    or fact_ids[:1],
                )
            )
    elif sel_outcome == "review":
        iv_txt = (
            f"contact interval {_fmt(sel_flat['contact_interval_mm'][0])}–{_fmt(sel_flat['contact_interval_mm'][1])} mm"
            if sel_flat and sel_flat.get("contact_interval_mm")
            else "contact interval unknown"
        )
        cond = f"Selected {sel_role} makes geometric contact without a matching permitted interface ({iv_txt})"
        target_cond = "Either widen clearance above minimum or add an explicit permitted attachment interface"
        actions.append(
            ActionOption(
                action_id="act_review_contact_permission",
                title="Verify interface permission vs unintended touching along path",
                category="interface_disposition",
                rationale=(
                    f"Contact classified at <= {_fmt(ctx.contact_tolerance_mm)} mm gap (swept overlap <= {_fmt(ctx.volume_tolerance_mm3)} mm³); active rule lacks an interface matching this obstacle/phase."
                ),
                target_condition=target_cond,
                assumptions=[
                    "Permitted interfaces apply strictly to intended fastener/mount contacts."
                ],
                trade_offs=[
                    "Adding an explicit interface permits zero-gap contact only at the defined mount face; shifting geometry alters packaging."
                ],
                dependencies=["Owner policy update or CAD layout adjustment required."],
                verification_steps=[
                    "Use Jump to contact pose / Locate obstacle in 3D to inspect touching faces.",
                    "Confirm interface disposition or separate path/part and revalidate bundle.",
                ],
                eligible_fact_ids=[
                    i
                    for i in fact_ids
                    if i
                    in (
                        "fact_path_contact_review",
                        "fact_contact_interval",
                        "fact_contact_interval_unknown",
                        "fact_selected_verdict",
                    )
                ]
                or fact_ids[:1],
            )
        )
    elif moving and sel_geom == "clash":
        iv = sel_flat.get("contact_interval_mm") if sel_flat else None
        fc = sel_flat.get("first_contact_mm") if sel_flat else None
        vol = sel_flat.get("swept_overlap_mm3") if sel_flat else None
        iv_note = (
            f"Proven interference interval {_fmt(iv[0])}–{_fmt(iv[1])} mm (first contact {_fmt(fc)} mm)"
            if iv
            else (
                f"First contact detected at {_fmt(fc)} mm; exact interval bounds unavailable (unknown)"
                if fc is not None
                else "Exact travel contact interval unavailable (unknown)"
            )
        )
        cond = f"Moving {kind} clash: swept common overlap {_fmt(vol)} mm³; {iv_note}"
        target_cond = f"Eliminate swept overlap (<= {_fmt(ctx.volume_tolerance_mm3)} mm³) and clear >= {_fmt(req_min)} mm margin along full stroke"
        actions.append(
            ActionOption(
                action_id="act_inspect_stroke_interval",
                title="Inspect interfering travel zone and modify obstacle/part clearance",
                category="motion_envelope",
                rationale=(
                    f"{iv_note}. Start/end endpoints may appear clear while middle stroke clashes. Swept overlap ({_fmt(vol)} mm³) is whole-sweep volume, never instantaneous penetration or contact duration."
                ),
                target_condition=target_cond,
                assumptions=[
                    "Assumes straight fixed-axis stroke along verified path direction."
                ],
                trade_offs=[
                    "Relocating obstacles or changing stroke direction can introduce new interferences elsewhere."
                ],
                dependencies=[
                    "Verify connected obstacles and static neighbors after any CAD edit."
                ],
                verification_steps=[
                    "Use Jump to contact pose and Locate obstacle in 3D to inspect colliding features.",
                    "Revise interfering CAD geometry or path travel direction/offset, then upload and Reevaluate.",
                ],
                eligible_fact_ids=[
                    i
                    for i in fact_ids
                    if i
                    in (
                        "fact_swept_overlap",
                        "fact_contact_interval",
                        "fact_contact_interval_unknown",
                        "fact_selected_verdict",
                    )
                ]
                or fact_ids[:1],
            )
        )
        actions.append(
            ActionOption(
                action_id="act_review_policy_vs_design",
                title="Review path route definition (frame, direction, travel, offset) and policy margin",
                category="policy_review",
                rationale="Confirm path direction/offset matches true physical assembly motion and rule is correctly scoped before re-cutting metal/CAD.",
                target_condition="Verified physical trajectory matches path specification",
                assumptions=[
                    "Route revisions supersede previous path specification versions cleanly."
                ],
                trade_offs=[
                    "Changing route alters evaluation scope and marks baseline route comparison as Route changed."
                ],
                dependencies=[
                    "Update path specification only when physical insertion/removal direction changes."
                ],
                verification_steps=[
                    "Compare normalized route parameters before and after revision."
                ],
                eligible_fact_ids=[
                    i
                    for i in fact_ids
                    if i
                    in (
                        "fact_envelope_mode",
                        "fact_path_rule",
                        "fact_whole_path_outcome",
                    )
                ]
                or fact_ids[:1],
            )
        )
    elif not moving:  # stationary envelope clash or deficit
        vol = sel_flat.get("swept_overlap_mm3") if sel_flat else None
        gap = sel_flat.get("minimum_gap_mm") if sel_flat else None
        def_mm = sel_flat.get("deficit_mm") if sel_flat else None
        cond = f"Stationary {kind} envelope conflict ({'static overlap ' + _fmt(vol) + ' mm³' if sel_geom == 'clash' else 'shortfall ' + _fmt(def_mm) + ' mm at gap ' + _fmt(gap) + ' mm'})"
        target_cond = f"Zero envelope overlap and >= {_fmt(req_min)} mm margin around {norm.get('envelope', {}).get('shape', 'envelope')}"
        actions.append(
            ActionOption(
                action_id="act_resolve_stationary_envelope_fit",
                title="Resolve stationary access envelope collision or shortfall",
                category="geometry_layout",
                rationale=(
                    "Evaluated pose only (no approach/departure stroke verified). Static envelope clearance failure must be cleared alongside physical tool/hand approach."
                ),
                target_condition=target_cond,
                assumptions=[
                    "Envelope dimensions/origin represent required service or tool space at the static pose."
                ],
                trade_offs=[
                    "Relocating nearby parts vs reducing tool/service envelope size within wrench/ergonomic limits."
                ],
                dependencies=[
                    "Verify mount permitted-interface exemptions remain valid and approach clearance is checked separately."
                ],
                verification_steps=[
                    "Locate obstacle in 3D against stationary translucent envelope.",
                    "Adjust interfering part or verified tool envelope, then Reevaluate bundle.",
                ],
                eligible_fact_ids=[
                    i
                    for i in fact_ids
                    if i
                    in (
                        "fact_swept_overlap",
                        "fact_path_deficit",
                        "fact_envelope_mode",
                        "fact_selected_verdict",
                    )
                ]
                or fact_ids[:1],
            )
        )
    else:  # moving non-clash deficit
        gap = sel_flat.get("minimum_gap_mm") if sel_flat else None
        def_mm = sel_flat.get("deficit_mm") if sel_flat else None
        cond = f"Moving {kind} margin shortfall of {_fmt(def_mm)} mm (min gap {_fmt(gap)} mm vs {_fmt(req_min)} mm)"
        target_cond = f"Minimum swept clearance >= {_fmt(req_min)} mm across stroke"
        actions.append(
            ActionOption(
                action_id="act_investigate_clearance_layout",
                title=f"Increase swept clearance along {kind} path by {_fmt(def_mm)} mm deficit",
                category="motion_envelope",
                rationale=f"Path remains clear of physical intersection but falls {_fmt(def_mm)} mm short of required {_fmt(req_min)} mm margin.",
                target_condition=target_cond,
                assumptions=["Fixed-axis straight translation remains valid."],
                trade_offs=[
                    "Widening gap vs adjusting path rule margin if conservative."
                ],
                dependencies=[
                    "Recheck neighboring components along the swept corridor."
                ],
                verification_steps=[
                    "Upload updated geometry or update path/rule if justified and Reevaluate bundle."
                ],
                eligible_fact_ids=[
                    i
                    for i in fact_ids
                    if i
                    in ("fact_path_deficit", "fact_path_gaps", "fact_selected_verdict")
                ]
                or fact_ids[:1],
            )
        )

    neighbor_opt = _neighbor_action(
        related_occs,
        labels,
        [
            i
            for i in fact_ids
            if i
            in ("fact_selected_verdict", "fact_whole_path_outcome", "fact_path_gaps")
        ]
        or fact_ids[:1],
    )
    if neighbor_opt and sel_outcome != "clear":
        actions.append(neighbor_opt)

    if stale:
        actions.append(
            ActionOption(
                action_id="act_revalidate_current_scope",
                title="Revalidate path and bundle (evaluation is stale or historical)",
                category="evidence_recovery",
                rationale="Revision head, rules, or path specification versions have changed since this path result.",
                target_condition="Up-to-date path evaluation inside current validation bundle",
                assumptions=[],
                trade_offs=["Stale results cannot authorize model approval."],
                dependencies=[],
                verification_steps=[
                    "Run Reevaluate from workspace validation history."
                ],
                eligible_fact_ids=fact_ids[:1],
            )
        )

    lims = [
        "Advisory recommendations only; engine geometry, intervals, and review decisions remain authoritative.",
        "Engine validates straight fixed-orientation translations or stationary envelopes only; arbitrary rotations and multistage paths are unverified.",
    ]
    if envelope_mode == "stationary_envelope":
        lims.append("Stationary envelopes do not verify approach or departure travel.")
    else:
        lims.append(
            "Swept overlap volume is total whole-sweep common volume, never instantaneous penetration or contact duration."
        )
    if (
        sel_flat
        and sel_flat.get("contact_interval_mm") is None
        and sel_geom in ("clash", "contact")
        and moving
    ):
        lims.append("Exact contact interval bounds are missing and therefore unknown.")

    return FocusedGuidance(
        subject_scope=subject_scope,
        subject_id=subject_id,
        project_id=project_id,
        model_id=model_id,
        revision_id=revision_id,
        run_id=UUID(str(pr["run_id"])),
        bundle_id=bundle_id,
        spec_id=spec_id,
        obstacle_id=obs_uuid,
        scope_mode="bundle" if bundle_id else "single_check",
        stale=stale,
        inference_eligible=inference_eligible,
        skip_code=skip_code,
        skip_reason=skip_reason,
        condition_summary=cond,
        controlling_rule=rule_desc,
        measured_condition=(
            f"Whole path: {whole_outcome} · Selected {sel_role}: {sel_outcome} ({sel_geom}) · Min gap {_fmt(path_facts_model.minimum_gap_mm)} mm · Overlap {_fmt(path_facts_model.swept_overlap_mm3)} mm³"
        ),
        target_condition=target_cond,
        affected_occurrences=affected,
        affected_labels=aff_labels,
        actions=actions[:5],
        allowed_action_ids=[a.action_id for a in actions[:5]],
        related_checks=related,
        limitations=lims,
    )


def ai_service_path_facts_helper(
    pr: dict[str, Any],
    obs_rows: list[dict[str, Any]],
    selected_obs: dict[str, Any] | None,
) -> tuple[Any, ai_provider.PathEvidenceContext]:
    """Late-import bridge to keep ai_service deterministic extraction as single source of truth."""
    import ai_service

    pr_norm = dict(pr)
    for k in ("id", "spec_id", "run_id"):
        if k in pr_norm and pr_norm[k] is not None and not isinstance(pr_norm[k], UUID):
            pr_norm[k] = UUID(str(pr_norm[k]))
    rows_norm = []
    for o in obs_rows:
        meas = _flat_obs(o)
        oid = UUID(str(o.get("obstacle_id") or meas["obstacle_id"]))
        rows_norm.append(
            {
                "obstacle_id": oid,
                "rule_id": o.get("rule_id") or meas.get("rule_id"),
                "measurement": meas,
            }
        )
    sel_flat = _flat_obs(selected_obs) if selected_obs is not None else None
    sel_oid = UUID(str(sel_flat["obstacle_id"])) if sel_flat else None
    facts, ctx, _skip = ai_service._extract_path_facts(pr_norm, rows_norm, sel_oid)
    return facts, ctx


def _priority_sort_key(item: dict[str, Any]) -> tuple[Any, ...]:
    """Stable, unit-safe deterministic sort key (never adds mm and mm^3)."""
    tier: int
    state = item["state"]
    req = bool(item["required"])
    sev = str(item["severity"])
    sev_idx = SEVERITY_ORDER.get(sev, 4)

    if state == "passed":
        tier = 3
    elif not req:
        tier = 2
    elif state == "review":
        tier = 1
    else:
        # Required failed or missing mandatory evidence (incomplete/failed_to_compute/unsupported)
        tier = 0

    missing_mandatory = (
        1 if state in ("incomplete", "failed_to_compute", "unsupported") else 0
    )
    if tier == 0 and missing_mandatory:
        # Keep missing mandatory evidence right alongside high blockers cleanly
        sev_idx = min(sev_idx, 1)

    if item["is_clash"]:
        family = 0
        mag = -float(item["overlap_mm3"] or 0.0)
    elif missing_mandatory:
        family = 1
        mag = -1.0 if state == "failed_to_compute" else 0.0
    elif item["deficit_mm"] is not None and item["deficit_mm"] > 0:
        family = 2
        mag = -float(item["deficit_mm"])
    else:
        family = 3
        mag = 0.0

    kind_idx = KINDS_ORDER.get(str(item["kind"]), 9)
    return (tier, sev_idx, family, mag, kind_idx, str(item["check_id"]))


def build_evaluation_worklist(
    db,
    *,
    project_id: UUID,
    revision_id: UUID,
    run_id: UUID,
    bundle_id: UUID | None,
) -> EvaluationWorklist:
    """Build evaluation-wide priority worklist and occurrence groups from saved records."""
    status_obj, rev, *_ = bundles.plan(db, project_id, revision_id)
    model_id = UUID(str(rev["model_id"]))
    bundle_row = None
    if bundle_id is not None:
        bundle_row = bundles.fetch(db, project_id, bundle_id)
        if (
            UUID(str(bundle_row["revision_id"])) != revision_id
            or UUID(str(bundle_row["run_id"])) != run_id
        ):
            raise HTTPException(404, "Bundle does not match revision or run")
        snap = bundle_row["snapshot"]
        static_ev = snap["static"]
        motion_evs = snap["motions"]
        checks_rows = snap["checks"]
        not_req = list(snap["not_requested"])
        stale = status_obj.stale or status_obj.latest != bundle_id
        scope_mode: Literal["bundle", "static_only"] = "bundle"
    else:
        static_ev = store.load(db, revision_id, False, run_id)
        motion_evs = []
        checks_rows = [c.model_dump(mode="json") for c in bundles.checks(static_ev, [])]
        not_req = list(bundles.KINDS)
        stale = bool(status_obj.stale or (status_obj.latest and not status_obj.head))
        scope_mode = "static_only"

    labels = _part_label_map(static_ev.get("parts") or [])
    pairs_by_id = {str(p["id"]): p for p in static_ev.get("pairs") or []}
    motions_by_id = {str(m["id"]): m for m in motion_evs}

    raw_items: list[dict[str, Any]] = []
    obstacle_total = 0

    for chk in checks_rows:
        cid = UUID(str(chk["subject"]))
        kind = str(chk["kind"])
        state = str(chk["state"])
        sev = str(chk["severity"])
        req = bool(chk.get("required", True))
        blocking = state != "passed"

        if kind == "static":
            p = pairs_by_id[str(cid)]
            fg = build_focused_static_guidance(
                project_id=project_id,
                model_id=model_id,
                revision_id=revision_id,
                run_id=run_id,
                bundle_id=bundle_id,
                stale=stale,
                evidence=static_ev,
                finding_row=p,
                motions=motion_evs,
            )
            geom = (p.get("evaluation") or {}).get("geometric") or "unknown"
            raw_items.append(
                {
                    "check_id": cid,
                    "kind": "static",
                    "spec_id": None,
                    "result_id": None,
                    "obstacle_id": None,
                    "state": state,
                    "severity": sev,
                    "required": req,
                    "blocking": blocking,
                    "obstacle_count": 0,
                    "is_clash": geom == "clash",
                    "overlap_mm3": float(p["overlap"]),
                    "deficit_mm": float(p["deficit"])
                    if p.get("deficit") is not None
                    else None,
                    "guidance": fg,
                    "occurrences": set(fg.affected_occurrences),
                    "reason": chk.get("reason"),
                }
            )
        else:
            res_id = UUID(str(chk["result_id"]))
            m = motions_by_id[str(res_id)]
            obs_rows = list(m.get("obstacles") or [])
            obstacle_total += len(obs_rows)
            # Target primary blocker obstacle for guidance cleanly
            blocker_obs = (
                next((o for o in obs_rows if o.get("outcome") == "blocked"), None)
                or next(
                    (
                        o
                        for o in obs_rows
                        if o.get("outcome") in ("incomplete", "review")
                    ),
                    None,
                )
                or (obs_rows[0] if obs_rows else None)
            )
            fg = build_focused_path_guidance(
                project_id=project_id,
                model_id=model_id,
                revision_id=revision_id,
                bundle_id=bundle_id,
                stale=stale,
                pr=m,
                obs_rows=obs_rows,
                selected_obs=blocker_obs,
                static_evidence=static_ev,
                sibling_motions=motion_evs,
            )
            max_vol = max(
                (float(o.get("swept_overlap_mm3") or 0.0) for o in obs_rows),
                default=0.0,
            )
            max_def = max(
                (float(o.get("deficit_mm") or 0.0) for o in obs_rows), default=0.0
            )
            any_clash = any(o.get("geometric") == "clash" for o in obs_rows)
            target_str = (
                (m.get("inputs") or {})
                .get("spec", {})
                .get("normalized", {})
                .get("target_id")
            )
            occ_set: set[UUID] = set()
            if target_str:
                occ_set.add(UUID(str(target_str)))
            for o in obs_rows:
                if o.get("outcome") != "clear":
                    occ_set.add(UUID(str(o["obstacle_id"])))
            if not occ_set and blocker_obs:
                occ_set.add(UUID(str(blocker_obs["obstacle_id"])))
            raw_items.append(
                {
                    "check_id": res_id,
                    "kind": kind,
                    "spec_id": UUID(str(m["spec_id"])),
                    "result_id": res_id,
                    "obstacle_id": UUID(str(blocker_obs["obstacle_id"]))
                    if blocker_obs
                    else None,
                    "state": state,
                    "severity": sev,
                    "required": req,
                    "blocking": blocking,
                    "obstacle_count": len(obs_rows),
                    "is_clash": any_clash,
                    "overlap_mm3": max_vol,
                    "deficit_mm": max_def,
                    "guidance": fg,
                    "occurrences": occ_set,
                    "reason": chk.get("reason"),
                }
            )

    raw_items.sort(key=_priority_sort_key)

    # Connected-component grouping over actual occurrence UUIDs
    parent_map: dict[int, int] = {i: i for i in range(len(raw_items))}

    def find(i: int) -> int:
        while parent_map[i] != i:
            parent_map[i] = parent_map[parent_map[i]]
            i = parent_map[i]
        return i

    def union(i: int, j: int) -> None:
        ri, rj = find(i), find(j)
        if ri != rj:
            parent_map[max(ri, rj)] = min(ri, rj)

    by_occ: dict[UUID, list[int]] = defaultdict(list)
    for idx, it in enumerate(raw_items):
        for oid in it["occurrences"]:
            by_occ[oid].append(idx)
    for indices in by_occ.values():
        for j in range(1, len(indices)):
            union(indices[0], indices[j])

    clusters: dict[int, list[int]] = defaultdict(list)
    for idx in range(len(raw_items)):
        clusters[find(idx)].append(idx)

    items_out: list[WorklistPriorityItem] = []
    for rank, it in enumerate(raw_items, start=1):
        state = it["state"]
        req = it["required"]
        if state == "passed":
            band: Literal[
                "P1_blocker_or_missing_evidence",
                "P2_review_required",
                "P3_optional_issue",
                "P4_clear_retain",
            ] = "P4_clear_retain"
            p_reason = "Check passed under active criteria; retain and recheck only if linked occurrences change."
        elif not req:
            band = "P3_optional_issue"
            p_reason = f"Optional check in state '{state}'; does not block required scope unless escalated."
        elif state == "review":
            band = "P2_review_required"
            p_reason = "Contact or human review required before approval."
        elif state in ("incomplete", "failed_to_compute", "unsupported"):
            band = "P1_blocker_or_missing_evidence"
            p_reason = f"Mandatory check lacks complete evidence ({state}: {it['reason'] or 'missing evidence/rule'}); blocks approval."
        else:
            band = "P1_blocker_or_missing_evidence"
            p_reason = f"Required blocker ({it['severity']} severity, {'clash overlap ' + _fmt(it['overlap_mm3']) + ' mm³' if it['is_clash'] else 'clearance shortfall ' + _fmt(it['deficit_mm']) + ' mm'})."

        fg: FocusedGuidance = it["guidance"]
        if it["is_clash"] and it["overlap_mm3"] is not None:
            m_family: Literal[
                "overlap_mm3", "deficit_mm", "review", "missing_evidence", "clear"
            ] = "overlap_mm3"
            m_val: float | None = float(it["overlap_mm3"])
        elif state in ("incomplete", "failed_to_compute", "unsupported"):
            m_family = "missing_evidence"
            m_val = None
        elif state == "review":
            m_family = "review"
            m_val = None
        elif it["deficit_mm"] is not None and it["deficit_mm"] > 0:
            m_family = "deficit_mm"
            m_val = float(it["deficit_mm"])
        else:
            m_family = "clear"
            m_val = 0.0 if state == "passed" else None
        items_out.append(
            WorklistPriorityItem(
                priority_rank=rank,
                priority_band=band,
                check_id=it["check_id"],
                kind=it["kind"],
                spec_id=it["spec_id"],
                result_id=it["result_id"],
                obstacle_id=it["obstacle_id"],
                state=state,
                severity=it["severity"],
                required=req,
                blocking=it["blocking"],
                metric_family=m_family,
                metric_value=m_val,
                obstacle_count=it["obstacle_count"],
                priority_reason=p_reason,
                ordering_basis="Sorted by: blocking tier -> required flag -> severity -> metric family (mm^3 or mm separated) -> check kind -> UUID",
                condition_summary=fg.condition_summary,
                affected_occurrences=fg.affected_occurrences,
                affected_labels=fg.affected_labels,
                related_check_ids=[r.check_id for r in fg.related_checks],
                primary_action=fg.actions[0],
                allowed_action_ids=fg.allowed_action_ids,
                inference_eligible=fg.inference_eligible,
                skip_reason=fg.skip_reason,
            )
        )

    groups_out: list[WorklistGroup] = []
    ordered_clusters = sorted(clusters.values(), key=lambda idxs: min(idxs))
    for g_idx, member_idxs in enumerate(ordered_clusters, start=1):
        occ_ids = sorted(
            {oid for idx in member_idxs for oid in raw_items[idx]["occurrences"]},
            key=str,
        )
        occ_labels = [labels.get(oid, f"Occurrence {str(oid)[:8]}") for oid in occ_ids]
        member_items = [items_out[idx] for idx in member_idxs]
        has_blockers = any(m.blocking for m in member_items)
        groups_out.append(
            WorklistGroup(
                group_id=f"grp-{g_idx:02d}",
                title=", ".join(occ_labels[:3]) + ("..." if len(occ_labels) > 3 else "")
                if occ_labels
                else f"Check {g_idx}",
                occurrence_ids=occ_ids,
                occurrence_labels=occ_labels,
                check_ids=[m.check_id for m in member_items],
                has_blockers=has_blockers,
                highest_band=member_items[0].priority_band,
                check_count=len(member_items),
                static_count=sum(m.kind == "static" for m in member_items),
                path_count=sum(m.kind != "static" for m in member_items),
                note="Grouped by shared physical occurrence IDs. Shared component requires neighbor recheck, not assumed common root cause.",
            )
        )

    supported_items = [x for x in items_out if x.inference_eligible]
    ai_sent = [x.check_id for x in items_out[:MAX_WORKLIST_AI_ITEMS]]
    ai_omitted = [x.check_id for x in items_out[MAX_WORKLIST_AI_ITEMS:]]

    state_counts = defaultdict(int)
    for x in items_out:
        state_counts[x.state] += 1

    scope_disc = (
        f"Static-only run ({len(items_out)} static checks; motion categories {', '.join(not_req)} excluded)."
        if scope_mode == "static_only"
        else (
            f"Validation bundle covers {sum(x.kind == 'static' for x in items_out)} static pair check(s) and {sum(x.kind != 'static' for x in items_out)} path check(s) (covering {obstacle_total} obstacle record(s); unrequested path kinds: {', '.join(not_req) or 'none'})."
        )
    )
    if ai_omitted:
        scope_disc += f" Bounded AI synthesis evaluates top {MAX_WORKLIST_AI_ITEMS} priority item(s); {len(ai_omitted)} remaining item(s) appear in full deterministic table."

    coverage = ScopeCoverage(
        scope_mode=scope_mode,
        total_checks=len(items_out),
        static_checks_count=sum(x.kind == "static" for x in items_out),
        path_checks_count=sum(x.kind != "static" for x in items_out),
        obstacle_rows_count=obstacle_total,
        required_count=sum(x.required for x in items_out),
        optional_count=sum(not x.required for x in items_out),
        passed_count=state_counts["passed"],
        failed_count=state_counts["failed"],
        review_count=state_counts["review"],
        incomplete_count=state_counts["incomplete"],
        unsupported_count=state_counts["unsupported"],
        failed_to_compute_count=state_counts["failed_to_compute"],
        blocking_count=sum(x.blocking for x in items_out),
        unrequested_kinds=not_req,
        ai_subset_limit=MAX_WORKLIST_AI_ITEMS,
        ai_sent_ids=ai_sent,
        ai_omitted_ids=ai_omitted,
        scope_disclosure=scope_disc,
    )

    inf_ok = bool(supported_items)
    w_skip_code = None if inf_ok else "no_supported_checks_for_inference"
    w_skip_reason = (
        None
        if inf_ok
        else "Evaluation contains zero supported/computable checks for AI synthesis; deterministic worklist remains available."
    )

    return EvaluationWorklist(
        project_id=project_id,
        model_id=model_id,
        revision_id=revision_id,
        run_id=run_id,
        bundle_id=bundle_id,
        stale=stale,
        head=status_obj.head,
        coverage=coverage,
        groups=groups_out,
        items=items_out,
        inference_eligible=inf_ok,
        skip_code=w_skip_code,
        skip_reason=w_skip_reason,
    )


def build_revision_intelligence(
    db,
    *,
    project_id: UUID,
    revision_id: UUID,
    run_id: UUID,
    base_revision_id: UUID,
    base_run_id: UUID | None = None,
    bundle_id: UUID | None = None,
    base_bundle_id: UUID | None = None,
    mapping_version: int | None = None,
) -> RevisionIntelligence:
    """Build unified baseline-to-target verification and comparison intelligence."""
    target_rev = components.revision(db, project_id, revision_id)
    base_rev = components.revision(db, project_id, base_revision_id)
    model_id = UUID(str(target_rev["model_id"]))
    if UUID(str(base_rev["model_id"])) != model_id:
        raise HTTPException(409, "Baseline belongs to a different model")

    same_revision = revision_id == base_revision_id
    if same_revision:
        baseline_lineage: Literal[
            "same_revision", "direct_parent", "earlier_revision"
        ] = "same_revision"
    else:
        parent_row = db.execute(
            "SELECT parent_id FROM revisions WHERE id=%s", (revision_id,)
        ).fetchone()
        baseline_lineage = (
            "direct_parent"
            if parent_row and parent_row["parent_id"] == base_revision_id
            else "earlier_revision"
        )

    if bundle_id is not None or base_bundle_id is not None:
        if not (bundle_id and base_bundle_id):
            raise HTTPException(
                409,
                "Provide both baseline and target validation bundles for bundle comparison",
            )
        target_b = bundles.fetch(db, project_id, bundle_id)
        base_b = bundles.fetch(db, project_id, base_bundle_id)
        if (
            UUID(str(target_b["revision_id"])) != revision_id
            or UUID(str(base_b["revision_id"])) != base_revision_id
        ):
            raise HTTPException(404, "Bundle does not match revision")
        diff_model = dashboard.compare(db, base_b, target_b)
        scope_mode: Literal["bundle", "static_only"] = "bundle"
        old_static = base_b["snapshot"]["static"]
        new_static = target_b["snapshot"]["static"]
        old_motions = base_b["snapshot"]["motions"]
        new_motions = target_b["snapshot"]["motions"]
        eff_base_run = UUID(str(base_b["run_id"]))
        eff_target_run = UUID(str(target_b["run_id"]))
        if eff_target_run != run_id:
            raise HTTPException(404, "Target bundle run does not match path run")
        geom_changed = diff_model.geometry_changed
        class_changed = diff_model.classification_changed
        eng_changed = diff_model.engine_changed
        scope_changed = diff_model.scope_changed
        static_cmp = (
            run_compare.compare_runs(
                db,
                store.load(db, base_revision_id, False, eff_base_run),
                store.load(db, revision_id, False, eff_target_run),
                None
                if same_revision
                else (
                    mapping_version
                    if mapping_version is not None
                    else target_b["snapshot"]["mapping_version"]
                ),
            )
            if not same_revision or eff_base_run != eff_target_run
            else {
                "rows": [],
                "unmatched_before": [],
                "mapping_version": 0,
                "method": "Same static run",
            }
        )
        path_cmp_rows = diff_model.paths
        unmatched_paths = [UUID(str(x)) for x in diff_model.unmatched_paths]
        resolved_map_ver = int(
            static_cmp.get("mapping_version")
            if static_cmp.get("mapping_version") is not None
            else target_b["snapshot"]["mapping_version"]
        )
    else:
        if base_run_id is None:
            raise HTTPException(
                409, "Baseline static run ID is required when no bundle is selected"
            )
        old_static = store.load(db, base_revision_id, False, base_run_id)
        new_static = store.load(db, revision_id, False, run_id)
        static_cmp = run_compare.compare_runs(
            db, old_static, new_static, mapping_version
        )
        scope_mode = "static_only"
        old_motions = []
        new_motions = []
        path_cmp_rows = []
        unmatched_paths = []
        eff_base_run = base_run_id
        eff_target_run = run_id
        geom_changed = old_static["digest"] != new_static["digest"]
        class_changed = False
        eng_changed = old_static["engine"] != new_static["engine"]
        scope_changed = len(old_static["parts"]) != len(new_static["parts"])
        resolved_map_ver = int(static_cmp.get("mapping_version") or 0)

    status_obj = bundles.plan(db, project_id, revision_id)[0]
    stale_target = (
        status_obj.stale or status_obj.latest != bundle_id
        if bundle_id
        else bool(status_obj.latest and not status_obj.head)
    )

    old_labels = _part_label_map(old_static.get("parts") or [])
    new_labels = _part_label_map(new_static.get("parts") or [])
    old_pairs = {str(p["id"]): p for p in old_static.get("pairs") or []}
    new_pairs = {str(p["id"]): p for p in new_static.get("pairs") or []}

    # Inspect candidate mapping bases across revisions for unambiguous provenance diagnosis
    cand_map: dict[tuple[str, str], str] = {}
    if not same_revision:
        active, blocked, _ = components.links(
            db, base_revision_id, revision_id, mapping_version
        )
        for cand in components.candidates(
            components.components(db, base_revision_id),
            components.components(db, revision_id),
            active,
            blocked,
        ):
            cand_map[(str(cand.before), str(cand.after))] = cand.basis

    static_deltas: list[StaticVerificationDelta] = []
    counts = defaultdict(int)
    new_risks: list[str] = []
    checklist: list[str] = []
    unverified: list[str] = []

    def _corr_state(row: dict[str, Any]) -> tuple[str, bool]:
        prov = row.get("provenance") or []
        if not prov:
            return "unmatched", False
        if all(x == "same occurrence" for x in prov):
            return "same_revision_uuid", True
        if all(x == "confirmed" for x in prov):
            return "confirmed", True
        if any("provisional" in x for x in prov):
            return "provisional", False
        if any("ambiguous" in x for x in prov):
            return "ambiguous", False
        return str(prov[0]), False

    for row in static_cmp.get("rows") or []:
        after_id = UUID(str(row["after"]))
        np = new_pairs[str(after_id)]
        np_ev = np.get("evaluation") or {}
        n_min = (np_ev.get("rule") or {}).get("minimum_mm")
        n_occs = [UUID(str(np["left_id"])), UUID(str(np["right_id"]))]
        n_lbls = [new_labels.get(x, "Part") for x in n_occs]
        legacy_change = str(row["change"])

        if "before" not in row:
            n_out = str(
                np_ev.get("outcome")
                or ("incomplete" if np["status"] == "incomplete" else "fail")
            )
            vstat: Any = "new_issue" if n_out != "pass" else "new_clear_check"
            if n_out != "pass":
                counts["new_issue"] += 1
                new_risks.append(
                    f"Unmatched new target pair {' / '.join(n_lbls)}: {np['status']} ({_fmt(np['gap'])} mm)"
                )
            else:
                counts["still_clear"] += 1
            static_deltas.append(
                StaticVerificationDelta(
                    delta_id=f"static-{after_id}",
                    current_finding_id=after_id,
                    occurrence_ids=n_occs,
                    occurrence_labels=n_lbls,
                    current_status=str(np["status"]),
                    current_outcome=n_out,
                    current_gap_mm=float(np["gap"]),
                    current_deficit_mm=np.get("deficit"),
                    current_overlap_mm3=float(np["overlap"]),
                    current_minimum_mm=n_min,
                    correspondence_status="unmatched",
                    correspondence_verified=False,
                    verification_status=vstat,
                    legacy_change=legacy_change,
                    physical_vs_policy_note="Target pair has no verified prior occurrence correspondence.",
                    reasons=[
                        "Occurrence correspondence unmatched on target revision; inspect candidates in Review."
                    ],
                )
            )
            unverified.append(
                f"Unmatched target pair {' / '.join(n_lbls)} ({after_id})"
            )
            continue

        before_id = UUID(str(row["before"]))
        op = old_pairs[str(before_id)]
        op_ev = op.get("evaluation") or {}
        p_min = (op_ev.get("rule") or {}).get("minimum_mm")
        p_out = str(op_ev.get("outcome") or "fail")
        n_out = str(np_ev.get("outcome") or "fail")
        p_gap = float(op["gap"])
        c_gap = float(np["gap"])
        gap_delta = c_gap - p_gap
        p_def = float(op["deficit"]) if op.get("deficit") is not None else None
        c_def = float(np["deficit"]) if np.get("deficit") is not None else None
        def_delta = (
            (c_def - p_def) if (c_def is not None and p_def is not None) else None
        )
        p_ov = float(op["overlap"])
        c_ov = float(np["overlap"])
        ov_delta = c_ov - p_ov
        min_delta = (
            (n_min - p_min) if (n_min is not None and p_min is not None) else None
        )
        crit_chg = bool(row.get("criteria_changed"))
        corr_status, corr_ver = _corr_state(row)
        reasons: list[str] = []

        if (
            p_out == "incomplete"
            or n_out == "incomplete"
            or n_min is None
            or p_min is None
        ):
            vstat = "incomplete"
            counts["incomplete_or_unsupported"] += 1
            reasons.append(
                "Rule or clearance calculation incomplete in baseline or target."
            )
        elif crit_chg:
            vstat = (
                "criteria_changed_pass"
                if (p_out != "pass" and n_out == "pass")
                else "criteria_changed"
            )
            counts["criteria_or_route_changed"] += 1
            reasons.append(
                f"Criteria/rule changed (min {_fmt(p_min)} -> {_fmt(n_min)} mm); measured gap delta {_fmt(gap_delta)} mm."
            )
            if p_out != "pass" and n_out == "pass" and abs(gap_delta) <= 1e-9:
                reasons.append(
                    "Passing resulted from policy threshold change only, not a physical geometry improvement."
                )
        elif "contact" in (op["status"], np["status"]):
            vstat = "review_required"
            counts["review_required"] += 1
            reasons.append(
                "Geometric touching contact involves human disposition / allowed-contact policy."
            )
        elif p_out == "fail" and n_out == "pass":
            if corr_ver and not stale_target:
                vstat = "verified_resolution"
                counts["resolved_verified"] += 1
                reasons.append(
                    f"Verified correspondence ({corr_status}) and comparable policy confirm {_fmt(gap_delta)} mm clearance recovery."
                )
            else:
                vstat = (
                    "resolved_provisional" if not corr_ver else "context_changed_pass"
                )
                counts["resolved_provisional_or_context"] += 1
                reasons.append(
                    "Clearance recovered under provisional or stale correspondence; confirm occurrence mapping in Review."
                    if not corr_ver
                    else "Target bundle is stale; revalidate before accepting resolution."
                )
                unverified.append(
                    f"Provisional/stale resolution on {' / '.join(n_lbls)} requires verification"
                )
        elif p_out == "pass" and n_out == "fail":
            vstat = "worsened_issue"
            counts["worsened_issue"] += 1
            new_risks.append(
                f"Previously passing pair {' / '.join(n_lbls)} became {np['status']} ({_fmt(c_gap)} mm)."
            )
            reasons.append(
                f"Regression: previously passing pair degraded ({_fmt(p_gap)} -> {_fmt(c_gap)} mm)."
            )
        elif p_out == "fail" and n_out == "fail":
            # Detect clash->clearance or measured gap improvement vs shortfall worsening without mixing units
            improved = (
                (op["status"] == "clash" and np["status"] == "clearance")
                or (def_delta is not None and def_delta < -1e-6 and ov_delta <= 1e-6)
                or (
                    op["status"] == "clash"
                    and np["status"] == "clash"
                    and ov_delta < -1e-6
                )
            )
            worsened = (
                (op["status"] == "clearance" and np["status"] == "clash")
                or (def_delta is not None and def_delta > 1e-6)
                or (
                    op["status"] == "clash"
                    and np["status"] == "clash"
                    and ov_delta > 1e-6
                )
            )
            if improved:
                vstat = "improved_but_open"
                counts["improved_open"] += 1
                reasons.append(
                    f"Improved ({_fmt(gap_delta)} mm gap change / {_fmt(ov_delta)} mm³ volume change), but still open."
                )
            elif worsened:
                vstat = "worsened_issue"
                counts["worsened_issue"] += 1
                new_risks.append(f"Existing issue {' / '.join(n_lbls)} worsened.")
                reasons.append("Issue worsened (deficit/overlap increased).")
            else:
                vstat = "persistent_issue"
                counts["persistent_issue"] += 1
                reasons.append("Open issue persists unchanged.")
            checklist.append(
                f"Resolve open pair {' / '.join(n_lbls)} (gap {_fmt(c_gap)} mm vs {_fmt(n_min)} mm)"
            )
        else:
            vstat = "still_clear"
            counts["still_clear"] += 1
            reasons.append("Remains clear under comparable criteria.")

        phys_vs_pol = f"Physical gap delta: {_fmt(gap_delta)} mm ({_fmt(p_gap)} -> {_fmt(c_gap)} mm); overlap delta: {_fmt(ov_delta)} mm³; required minimum delta: {_fmt(min_delta)} mm ({_fmt(p_min)} -> {_fmt(n_min)} mm)."
        static_deltas.append(
            StaticVerificationDelta(
                delta_id=f"static-{after_id}",
                previous_finding_id=before_id,
                current_finding_id=after_id,
                occurrence_ids=n_occs,
                occurrence_labels=n_lbls,
                previous_status=str(op["status"]),
                current_status=str(np["status"]),
                previous_outcome=p_out,
                current_outcome=n_out,
                previous_gap_mm=p_gap,
                current_gap_mm=c_gap,
                gap_delta_mm=gap_delta,
                previous_deficit_mm=p_def,
                current_deficit_mm=c_def,
                deficit_delta_mm=def_delta,
                previous_overlap_mm3=p_ov,
                current_overlap_mm3=c_ov,
                overlap_delta_mm3=ov_delta,
                previous_minimum_mm=p_min,
                current_minimum_mm=n_min,
                minimum_delta_mm=min_delta,
                criteria_changed=crit_chg,
                correspondence_status=corr_status,
                correspondence_verified=corr_ver,
                mapping_event_ids=[
                    UUID(str(x)) for x in (row.get("mapping_events") or [])
                ],
                verification_status=vstat,
                legacy_change=legacy_change,
                physical_vs_policy_note=phys_vs_pol,
                reasons=reasons,
            )
        )

    for b_id_raw in static_cmp.get("unmatched_before") or []:
        b_id = UUID(str(b_id_raw))
        op = old_pairs[str(b_id)]
        o_occs = [UUID(str(op["left_id"])), UUID(str(op["right_id"]))]
        o_lbls = [old_labels.get(x, "Part") for x in o_occs]
        counts["unverified_or_dropped"] += 1
        msg = f"Baseline check {' / '.join(o_lbls)} ({b_id}) missing in target (never counts as fixed)."
        new_risks.append(msg)
        unverified.append(msg)
        static_deltas.append(
            StaticVerificationDelta(
                delta_id=f"dropped-static-{b_id}",
                previous_finding_id=b_id,
                occurrence_ids=o_occs,
                occurrence_labels=o_lbls,
                previous_status=str(op["status"]),
                previous_outcome=str(
                    (op.get("evaluation") or {}).get("outcome") or "unknown"
                ),
                previous_gap_mm=float(op["gap"]),
                previous_deficit_mm=op.get("deficit"),
                previous_overlap_mm3=float(op["overlap"]),
                correspondence_status="unmatched",
                correspondence_verified=False,
                verification_status="dropped_or_unmatched_before",
                legacy_change="Unmatched",
                physical_vs_policy_note="Baseline pair has no mapped target check; dropped checks cannot verify closure.",
                reasons=[msg],
            )
        )

    # Path comparisons (for bundle mode)
    old_m_by_id = {str(m["id"]): m for m in old_motions}
    new_m_by_id = {str(m["id"]): m for m in new_motions}
    path_deltas: list[PathVerificationDelta] = []
    obs_base_total = sum(len(m.get("obstacles") or []) for m in old_motions)
    obs_target_total = sum(len(m.get("obstacles") or []) for m in new_motions)
    target_mappings = target_b["snapshot"].get("mappings") or [] if bundle_id else []

    for pr_row in path_cmp_rows:
        after_mid = UUID(str(pr_row["after"]))
        curr_m = new_m_by_id[str(after_mid)]
        curr_norm = curr_m["inputs"]["spec"]["normalized"]
        curr_gap = dashboard.motion_gap(curr_m)
        curr_vol = max(
            (
                float(o.get("swept_overlap_mm3") or 0.0)
                for o in curr_m.get("obstacles") or []
            ),
            default=0.0,
        )
        curr_iv = next(
            (
                tuple(o["contact_interval_mm"])
                for o in curr_m.get("obstacles") or []
                if o.get("contact_interval_mm") is not None
            ),
            None,
        )
        curr_target = (
            UUID(str(curr_norm["target_id"])) if curr_norm.get("target_id") else None
        )
        unbound = curr_target is None
        legacy_p = str(pr_row["change"])

        if "before" not in pr_row:
            pstat: Any = (
                "incomplete_or_unsupported"
                if curr_m["outcome"] == "incomplete" or unbound
                else (
                    "new_issue" if curr_m["outcome"] != "clear" else "new_clear_check"
                )
            )
            counts[
                "new_issue"
                if pstat == "new_issue"
                else "incomplete_or_unsupported"
                if pstat == "incomplete_or_unsupported"
                else "still_clear"
            ] += 1
            path_deltas.append(
                PathVerificationDelta(
                    delta_id=f"path-{after_mid}",
                    kind=str(curr_m["kind"]),
                    lineage=str(curr_m["spec_id"]),
                    current_result_id=after_mid,
                    spec_id=UUID(str(curr_m["spec_id"])),
                    target_occurrence_after=curr_target,
                    current_outcome=str(curr_m["outcome"]),
                    current_gap_mm=curr_gap,
                    current_swept_overlap_mm3=curr_vol,
                    current_contact_interval_mm=curr_iv,
                    binding_status="unresolved" if unbound else "new_spec",
                    inherited_unbound_target=unbound,
                    obstacle_count_after=len(curr_m.get("obstacles") or []),
                    verification_status=pstat,
                    legacy_change=legacy_p,
                    physical_vs_policy_note="New path check introduced in target bundle.",
                    reasons=[
                        curr_m.get("reason")
                        or f"New {curr_m['kind']} path result: {curr_m['outcome']}"
                    ],
                )
            )
            continue

        before_mid = UUID(str(pr_row["before"]))
        prior_m = old_m_by_id[str(before_mid)]
        prior_norm = prior_m["inputs"]["spec"]["normalized"]
        prior_gap = dashboard.motion_gap(prior_m)
        prior_vol = max(
            (
                float(o.get("swept_overlap_mm3") or 0.0)
                for o in prior_m.get("obstacles") or []
            ),
            default=0.0,
        )
        prior_iv = next(
            (
                tuple(o["contact_interval_mm"])
                for o in prior_m.get("obstacles") or []
                if o.get("contact_interval_mm") is not None
            ),
            None,
        )
        prior_target = (
            UUID(str(prior_norm["target_id"])) if prior_norm.get("target_id") else None
        )

        r_old = dashboard.route(prior_m)
        r_new = dashboard.route(curr_m)
        changed_route_keys = sorted(
            k for k in (set(r_old) | set(r_new)) if r_old.get(k) != r_new.get(k)
        )
        obs_ok = same_revision or dashboard.verified_obstacles(
            prior_m, curr_m, target_mappings
        )
        raw_binding = curr_m["inputs"].get("binding")
        binding_steps = (
            raw_binding
            if isinstance(raw_binding, list)
            else (
                raw_binding.get("steps") or [] if isinstance(raw_binding, dict) else []
            )
        )
        last_basis = (
            str(binding_steps[-1].get("basis"))
            if binding_steps and isinstance(binding_steps[-1], dict)
            else ("same_revision" if same_revision else "direct_target")
        )
        target_confirmed = (
            same_revision
            or (last_basis == "confirmed")
            or ("unique persistent" in last_basis)
        )
        missing_obs = []
        if not obs_ok:
            # Record baseline non-mount obstacles that lacked verified survival
            missing_obs = [
                UUID(str(o["obstacle_id"]))
                for o in prior_m.get("obstacles") or []
                if o.get("role") != "mount"
            ]

        p_gap_delta = (
            (curr_gap - prior_gap)
            if (curr_gap is not None and prior_gap is not None)
            else None
        )
        p_vol_delta = curr_vol - prior_vol
        reasons_p: list[str] = []

        if (
            curr_m["outcome"] == "incomplete"
            or prior_m["outcome"] == "incomplete"
            or unbound
        ):
            pstat = "incomplete_or_unsupported"
            counts["incomplete_or_unsupported"] += 1
            reasons_p.append(
                curr_m.get("reason")
                or prior_m.get("reason")
                or "Incomplete/unbound path evidence."
            )
        elif changed_route_keys or pr_row.get("route_changed"):
            pstat = "route_changed"
            counts["criteria_or_route_changed"] += 1
            reasons_p.append(
                f"Normalized path inputs changed ({', '.join(changed_route_keys or ['target'])}); not a direct geometry-only comparison."
            )
        elif pr_row.get("criteria_changed"):
            pstat = "criteria_changed"
            counts["criteria_or_route_changed"] += 1
            reasons_p.append(
                "Path rules or permitted interfaces changed between baseline and target."
            )
        elif not obs_ok or (not same_revision and not target_confirmed):
            pstat = "unverified_correspondence"
            counts["unverified_or_dropped"] += 1
            reasons_p.append(
                "Target or obstacle correspondence across revisions is unverified/unconfirmed."
            )
            unverified.append(
                f"Unverified obstacle/target mapping on {curr_m['kind']} path ({after_mid})"
            )
        elif "review" in (prior_m["outcome"], curr_m["outcome"]):
            pstat = "review_required"
            counts["review_required"] += 1
            reasons_p.append(
                "Path involves contact review or unpermitted interface contact."
            )
        elif prior_m["outcome"] == "blocked" and curr_m["outcome"] == "clear":
            if stale_target or legacy_p == "Context changed":
                pstat = "context_changed"
                counts["resolved_provisional_or_context"] += 1
                reasons_p.append(
                    "Path became clear, but context/classification changed or bundle is stale."
                )
            else:
                pstat = "verified_resolution"
                counts["resolved_verified"] += 1
                reasons_p.append(
                    f"Comparable {curr_m['kind']} path transitioned blocked -> clear under verified target/obstacles."
                )
        elif prior_m["outcome"] == "clear" and curr_m["outcome"] == "blocked":
            pstat = "worsened_issue"
            counts["worsened_issue"] += 1
            new_risks.append(
                f"Path check {curr_m['kind']} ({after_mid}) regressed from clear to blocked."
            )
            reasons_p.append("Regression: clear path became blocked.")
        elif prior_m["outcome"] == "blocked" and curr_m["outcome"] == "blocked":
            if p_vol_delta < -1e-6 or (p_gap_delta is not None and p_gap_delta > 1e-6):
                pstat = "improved_but_open"
                counts["improved_open"] += 1
                reasons_p.append(
                    "Path clearance improved or swept volume decreased, but path remains blocked."
                )
            elif p_vol_delta > 1e-6 or (
                p_gap_delta is not None and p_gap_delta < -1e-6
            ):
                pstat = "worsened_issue"
                counts["worsened_issue"] += 1
                new_risks.append(
                    f"Blocked path {curr_m['kind']} ({after_mid}) worsened."
                )
                reasons_p.append("Blocked path overlap increased or gap shrank.")
            else:
                pstat = "persistent_issue"
                counts["persistent_issue"] += 1
                reasons_p.append("Path remains blocked without improvement.")
            checklist.append(
                f"Resolve open {curr_m['kind']} path blocker ({after_mid})"
            )
        else:
            pstat = "still_clear"
            counts["still_clear"] += 1
            reasons_p.append("Path remains clear under comparable inputs and rules.")

        path_deltas.append(
            PathVerificationDelta(
                delta_id=f"path-{after_mid}",
                kind=str(curr_m["kind"]),
                lineage=str(curr_m["spec_id"]),
                previous_result_id=before_mid,
                current_result_id=after_mid,
                spec_id=UUID(str(curr_m["spec_id"])),
                target_occurrence_before=prior_target,
                target_occurrence_after=curr_target,
                previous_outcome=str(prior_m["outcome"]),
                current_outcome=str(curr_m["outcome"]),
                previous_gap_mm=prior_gap,
                current_gap_mm=curr_gap,
                gap_delta_mm=p_gap_delta,
                previous_swept_overlap_mm3=prior_vol,
                current_swept_overlap_mm3=curr_vol,
                swept_overlap_delta_mm3=p_vol_delta,
                previous_contact_interval_mm=prior_iv,
                current_contact_interval_mm=curr_iv,
                route_changed=bool(pr_row.get("route_changed") or changed_route_keys),
                route_changed_fields=changed_route_keys,
                criteria_changed=bool(pr_row.get("criteria_changed")),
                binding_status=last_basis,
                inherited_unbound_target=unbound,
                obstacle_verification_ok=obs_ok,
                missing_obstacles=missing_obs,
                obstacle_count_before=len(prior_m.get("obstacles") or []),
                obstacle_count_after=len(curr_m.get("obstacles") or []),
                verification_status=pstat,
                legacy_change=legacy_p,
                physical_vs_policy_note=f"Min gap delta {_fmt(p_gap_delta)} mm; swept volume delta {_fmt(p_vol_delta)} mm³; route changed={bool(changed_route_keys)}; criteria changed={bool(pr_row.get('criteria_changed'))}.",
                reasons=reasons_p,
            )
        )

    for u_mid in unmatched_paths:
        pm = old_m_by_id[str(u_mid)]
        counts["unverified_or_dropped"] += 1
        msg = f"Baseline {pm['kind']} path ({u_mid}) dropped/missing in target bundle (never counts as fixed)."
        new_risks.append(msg)
        unverified.append(msg)
        path_deltas.append(
            PathVerificationDelta(
                delta_id=f"dropped-path-{u_mid}",
                kind=str(pm["kind"]),
                lineage=str(pm["spec_id"]),
                previous_result_id=u_mid,
                previous_outcome=str(pm["outcome"]),
                previous_gap_mm=dashboard.motion_gap(pm),
                binding_status="dropped",
                obstacle_verification_ok=False,
                obstacle_count_before=len(pm.get("obstacles") or []),
                verification_status="dropped_check",
                legacy_change="Unmatched",
                physical_vs_policy_note="Baseline path absent from target bundle; dropped checks never confirm closure.",
                reasons=[msg],
            )
        )

    if stale_target:
        checklist.append(
            "Revalidate target bundle before issuing final review disposition."
        )

    total_rows = len(static_deltas) + len(path_deltas)
    summary = ComparisonSummaryCounts(
        total_compared_rows=total_rows,
        resolved_verified=counts["resolved_verified"],
        resolved_provisional_or_context=counts["resolved_provisional_or_context"],
        improved_open=counts["improved_open"],
        persistent_issue=counts["persistent_issue"],
        worsened_issue=counts["worsened_issue"],
        new_issue=counts["new_issue"],
        still_clear=counts["still_clear"],
        review_required=counts["review_required"],
        criteria_or_route_changed=counts["criteria_or_route_changed"],
        incomplete_or_unsupported=counts["incomplete_or_unsupported"],
        unverified_or_dropped=counts["unverified_or_dropped"],
        path_obstacle_count_baseline=obs_base_total,
        path_obstacle_count_target=obs_target_total,
    )

    # Determine tightly constrained allowed AI overall assessments from deterministic verdict
    allowed_assess: list[str] = []
    if (
        summary.worsened_issue > 0
        or summary.new_issue > 0
        or summary.persistent_issue > 0
        or summary.improved_open > 0
    ):
        if summary.worsened_issue > 0 or summary.new_issue > 0:
            allowed_assess.append("regressed_or_blocked")
        allowed_assess.append("mixed_partial_open")
    elif (
        summary.resolved_verified > 0
        and summary.unverified_or_dropped == 0
        and summary.incomplete_or_unsupported == 0
        and summary.review_required == 0
        and summary.criteria_or_route_changed == 0
        and summary.resolved_provisional_or_context == 0
    ):
        allowed_assess = ["verified_improvement"]
    elif (
        summary.criteria_or_route_changed > 0
        and summary.resolved_verified == 0
        and summary.resolved_provisional_or_context == 0
        and summary.unverified_or_dropped == 0
    ):
        allowed_assess = ["criteria_or_context_only"]
    elif (
        summary.unverified_or_dropped > 0 or summary.resolved_provisional_or_context > 0
    ):
        allowed_assess = ["unverified_correspondence", "mixed_partial_open"]
    elif summary.still_clear == total_rows and total_rows > 0:
        allowed_assess = ["no_change_clear"]
    else:
        allowed_assess = ["mixed_partial_open"]

    comparable_count = total_rows - summary.incomplete_or_unsupported
    inf_ok = total_rows > 0 and comparable_count > 0
    c_skip_code = None if inf_ok else "no_comparable_checks"
    c_skip_reason = (
        None
        if inf_ok
        else "Comparison contains no complete comparable checks for AI synthesis; deterministic comparison remains visible."
    )

    return RevisionIntelligence(
        project_id=project_id,
        model_id=model_id,
        baseline_revision_id=base_revision_id,
        target_revision_id=revision_id,
        baseline_run_id=eff_base_run,
        target_run_id=eff_target_run,
        baseline_bundle_id=base_bundle_id,
        target_bundle_id=bundle_id,
        baseline_number=int(base_rev["number"]),
        target_number=int(target_rev["number"]),
        baseline_lineage=baseline_lineage,
        scope_mode=scope_mode,
        geometry_changed=geom_changed,
        classification_changed=class_changed,
        engine_changed=eng_changed,
        scope_changed=scope_changed,
        stale_target=stale_target,
        mapping_version=resolved_map_ver,
        summary_counts=summary,
        allowed_assessments=allowed_assess,
        static_deltas=static_deltas,
        path_deltas=path_deltas,
        new_risks=new_risks,
        remaining_checklist=checklist,
        unverified_items=unverified,
        inference_eligible=inf_ok,
        skip_code=c_skip_code,
        skip_reason=c_skip_reason,
    )


def build_recommend_context(
    guidance: FocusedGuidance,
    source_context: ai_provider.EvidenceContext | ai_provider.PathEvidenceContext,
) -> ai_provider.RecommendEvidenceContext:
    """Build minimized anonymized G03 focus recommendation context from deterministic facts."""
    if isinstance(source_context, ai_provider.EvidenceContext):
        outcome = source_context.outcome
        geometric = source_context.geometric
        gap_mm = source_context.gap_mm
        overlap_mm3 = source_context.overlap_mm3
        env_mode = None
        whole_out = None
        interval = None
        fc = None
        sg = None
        eg = None
    else:
        outcome = source_context.selected_outcome or source_context.whole_path_outcome
        geometric = source_context.selected_geometric or "unknown"
        gap_mm = source_context.minimum_gap_mm
        overlap_mm3 = source_context.swept_overlap_mm3
        env_mode = source_context.envelope_mode
        whole_out = source_context.whole_path_outcome
        interval = source_context.contact_interval_mm
        fc = source_context.first_contact_mm
        sg = source_context.start_gap_mm
        eg = source_context.end_gap_mm

    actions_digest = [
        ai_provider.ActionDigest(
            action_id=a.action_id,
            category=a.category,
            eligible_fact_ids=a.eligible_fact_ids,
            title=a.title,
            rationale=a.rationale,
            assumptions=a.assumptions,
            trade_offs=a.trade_offs,
            dependencies=a.dependencies,
            verification_steps=a.verification_steps,
        )
        for a in guidance.actions
    ]
    return ai_provider.RecommendEvidenceContext(
        subject_scope=guidance.subject_scope,
        subject_id=guidance.subject_id,
        outcome=outcome,
        geometric=geometric,
        gap_mm=gap_mm,
        required_minimum_mm=source_context.required_minimum_mm,
        deficit_mm=source_context.deficit_mm,
        spare_mm=source_context.spare_mm,
        overlap_mm3=overlap_mm3,
        tolerance_mm=source_context.tolerance_mm,
        contact_tolerance_mm=source_context.contact_tolerance_mm or 1e-7,
        volume_tolerance_mm3=source_context.volume_tolerance_mm3 or 1e-6,
        used_comparison_tolerance=source_context.used_comparison_tolerance,
        envelope_mode=env_mode,
        whole_path_outcome=whole_out,
        contact_interval_mm=interval,
        first_contact_mm=fc,
        start_gap_mm=sg,
        end_gap_mm=eg,
        stale=guidance.stale,
        actions=actions_digest,
        allowed_action_ids=guidance.allowed_action_ids,
        facts=source_context.facts,
        limitations=source_context.limitations,
        required_fact_ids=source_context.required_fact_ids,
        required_limitation_ids=source_context.required_limitation_ids,
        source_context=source_context,
    )


def build_priorities_context(
    worklist: EvaluationWorklist,
) -> ai_provider.PrioritiesEvidenceContext:
    """Build minimized anonymized evaluation-wide priority synthesis context (bounded subset)."""
    cov = worklist.coverage
    top_raw = worklist.items[:MAX_WORKLIST_AI_ITEMS]
    top_digest = [
        ai_provider.PriorityItemDigest(
            check_id=str(it.check_id),
            kind=it.kind,
            priority_rank=it.priority_rank,
            priority_band=it.priority_band,
            state=it.state,
            severity=it.severity,
            required=it.required,
            blocking=it.blocking,
            metric_family=it.metric_family,
            metric_value=it.metric_value,
            allowed_action_ids=it.allowed_action_ids,
            primary_action_id=it.primary_action.action_id,
            action_title=it.primary_action.title,
            summary_line=f"#{it.priority_rank} {it.kind} ({it.state}, {it.severity}): {it.condition_summary}",
        )
        for it in top_raw
    ]
    top_id_set = {it.check_id for it in top_digest}
    groups_digest = [
        ai_provider.GroupDigest(
            group_id=g.group_id,
            check_ids=[str(cid) for cid in g.check_ids if str(cid) in top_id_set],
            has_blockers=g.has_blockers,
            check_count=g.check_count,
            title=g.title,
            note=g.note,
        )
        for g in worklist.groups[:8]
        if any(str(cid) in top_id_set for cid in g.check_ids)
    ]

    if cov.blocking_count == 0:
        allowed_bands = ["all_clear"]
    elif cov.failed_count > 0 and cov.review_count > 0:
        allowed_bands = ["mixed_blockers_and_review", "urgent_blockers"]
    elif cov.failed_count > 0:
        allowed_bands = ["urgent_blockers", "mixed_blockers_and_review"]
    elif (
        cov.review_count > 0
        and (cov.incomplete_count + cov.unsupported_count + cov.failed_to_compute_count)
        == 0
    ):
        allowed_bands = ["review_only", "mixed_blockers_and_review"]
    elif (
        cov.incomplete_count + cov.unsupported_count + cov.failed_to_compute_count
    ) > 0 and cov.failed_count == 0:
        allowed_bands = ["missing_evidence_only", "mixed_blockers_and_review"]
    else:
        allowed_bands = ["mixed_blockers_and_review"]

    facts = [
        ai_provider.EvidenceFact(
            fact_id="fact_scope_coverage",
            role="scope_coverage",
            quantity=float(cov.total_checks),
            unit=None,
            relation="worklist_scope_summary",
            statement=cov.scope_disclosure,
        ),
        ai_provider.EvidenceFact(
            fact_id="fact_blocking_totals",
            role="blocking_totals",
            quantity=float(cov.blocking_count),
            unit=None,
            relation="worklist_blocking_counts",
            statement=(
                f"Blocking checks: {cov.blocking_count} total ({cov.failed_count} failed, "
                f"{cov.review_count} review, {cov.incomplete_count} incomplete, "
                f"{cov.unsupported_count} unsupported, {cov.failed_to_compute_count} failed_to_compute, {cov.passed_count} clear)."
            ),
        ),
    ]
    req_facts = ["fact_scope_coverage", "fact_blocking_totals"]
    if cov.ai_omitted_ids:
        facts.append(
            ai_provider.EvidenceFact(
                fact_id="fact_subset_truncation",
                role="subset_truncation",
                quantity=float(len(cov.ai_omitted_ids)),
                unit=None,
                relation="bounded_ai_subset_cap",
                statement=(
                    f"AI synthesis inspected the top {len(top_digest)} priority checks only; "
                    f"{len(cov.ai_omitted_ids)} lower-priority check(s) remain visible in the full deterministic worklist."
                ),
            )
        )
        req_facts.append("fact_subset_truncation")
    if cov.unrequested_kinds:
        facts.append(
            ai_provider.EvidenceFact(
                fact_id="fact_unrequested_paths",
                role="unrequested_paths",
                relation="scope_omits_unrequested_paths",
                statement=f"Not evaluated in active scope: {', '.join(cov.unrequested_kinds)}.",
            )
        )
        req_facts.append("fact_unrequested_paths")
    if worklist.stale:
        facts.append(
            ai_provider.EvidenceFact(
                fact_id="fact_stale_scope",
                role="stale_scope",
                relation="snapshot_superseded",
                statement="Evaluation snapshot is stale relative to newer rules, specs, or model revision.",
            )
        )
        req_facts.append("fact_stale_scope")

    lims = [
        ai_provider.LimitationFact(
            limitation_id="lim_unit_separation",
            statement="Clearance deficits (mm) and clash/swept volumes (mm³) remain separate metric families and are never added together.",
        ),
        ai_provider.LimitationFact(
            limitation_id="lim_occurrence_grouping",
            statement="Occurrence-linked groups show shared physical components needing neighbor recheck, not an assumed common root cause.",
        ),
    ]
    req_lims = ["lim_unit_separation", "lim_occurrence_grouping"]
    if cov.ai_omitted_ids:
        lims.append(
            ai_provider.LimitationFact(
                limitation_id="lim_subset_cap",
                statement=f"AI context was capped at {MAX_WORKLIST_AI_ITEMS} checks ({len(cov.ai_omitted_ids)} omitted from AI synthesis).",
            )
        )
        req_lims.append("lim_subset_cap")

    return ai_provider.PrioritiesEvidenceContext(
        subject_id=worklist.bundle_id or worklist.run_id,
        scope_mode=cov.scope_mode,
        stale=worklist.stale,
        total_checks=cov.total_checks,
        static_checks_count=cov.static_checks_count,
        path_checks_count=cov.path_checks_count,
        obstacle_rows_count=cov.obstacle_rows_count,
        required_count=cov.required_count,
        optional_count=cov.optional_count,
        passed_count=cov.passed_count,
        failed_count=cov.failed_count,
        review_count=cov.review_count,
        incomplete_count=cov.incomplete_count,
        unsupported_count=cov.unsupported_count,
        failed_to_compute_count=cov.failed_to_compute_count,
        blocking_count=cov.blocking_count,
        unrequested_kinds=cov.unrequested_kinds,
        ai_subset_limit=cov.ai_subset_limit,
        ai_omitted_count=len(cov.ai_omitted_ids),
        scope_disclosure=cov.scope_disclosure,
        top_items=top_digest,
        groups=groups_digest,
        allowed_check_ids=[it.check_id for it in top_digest],
        allowed_group_ids=[g.group_id for g in groups_digest],
        allowed_priority_bands=allowed_bands,
        facts=facts,
        required_fact_ids=req_facts,
        limitations=lims,
        required_limitation_ids=req_lims,
    )


def build_comparison_context(
    intel: RevisionIntelligence,
) -> ai_provider.ComparisonEvidenceContext:
    """Build minimized anonymized baseline-to-target revision intelligence AI context."""
    s = intel.summary_counts
    # Prioritize non-still_clear checks so limited delta budget preserves all blockers, regressions, criteria shifts, and resolutions
    combined: list[tuple[int, ai_provider.DeltaDigest]] = []
    priority_rank = {
        "worsened_issue": 0,
        "new_issue": 1,
        "dropped_or_unmatched_before": 2,
        "dropped_check": 2,
        "unverified_correspondence": 3,
        "route_changed": 4,
        "criteria_changed_pass": 4,
        "criteria_changed": 4,
        "resolved_provisional": 5,
        "context_changed": 5,
        "context_changed_pass": 5,
        "persistent_issue": 6,
        "improved_but_open": 7,
        "review_required": 8,
        "verified_resolution": 9,
        "incomplete": 10,
        "incomplete_or_unsupported": 10,
        "new_clear_check": 11,
        "still_clear": 12,
    }
    for sd in intel.static_deltas:
        digest = ai_provider.DeltaDigest(
            delta_id=sd.delta_id,
            kind="static",
            verification_status=sd.verification_status,
            previous_outcome=sd.previous_outcome,
            current_outcome=sd.current_outcome,
            gap_delta_mm=sd.gap_delta_mm,
            deficit_delta_mm=sd.deficit_delta_mm,
            overlap_delta_mm3=sd.overlap_delta_mm3,
            criteria_changed=sd.criteria_changed,
            route_changed=False,
            correspondence_verified=sd.correspondence_verified,
            summary_highlight=f"{' / '.join(sd.occurrence_labels)} ({sd.verification_status}): {sd.physical_vs_policy_note}",
        )
        combined.append((priority_rank.get(sd.verification_status, 9), digest))
    for pd in intel.path_deltas:
        digest = ai_provider.DeltaDigest(
            delta_id=pd.delta_id,
            kind=pd.kind,
            verification_status=pd.verification_status,
            previous_outcome=pd.previous_outcome,
            current_outcome=pd.current_outcome,
            gap_delta_mm=pd.gap_delta_mm,
            deficit_delta_mm=None,
            overlap_delta_mm3=pd.swept_overlap_delta_mm3,
            criteria_changed=pd.criteria_changed,
            route_changed=pd.route_changed,
            correspondence_verified=pd.obstacle_verification_ok
            and not pd.inherited_unbound_target,
            summary_highlight=f"{pd.kind} path ({pd.verification_status}): {pd.physical_vs_policy_note}",
        )
        combined.append((priority_rank.get(pd.verification_status, 9), digest))

    combined.sort(key=lambda pair: (pair[0], pair[1].delta_id))
    key_deltas = [pair[1] for pair in combined[:16]]

    facts = [
        ai_provider.EvidenceFact(
            fact_id="fact_summary_counts",
            role="comparison_counts",
            quantity=float(s.total_compared_rows),
            unit=None,
            relation="revision_comparison_summary",
            statement=(
                f"Compared {s.total_compared_rows} rows ({intel.scope_mode}): "
                f"{s.resolved_verified} verified resolved, {s.resolved_provisional_or_context} provisional/context, "
                f"{s.improved_open} improved open, {s.persistent_issue} persistent, "
                f"{s.worsened_issue} worsened, {s.new_issue} new issues, "
                f"{s.review_required} review required, {s.criteria_or_route_changed} criteria/route changed, "
                f"{s.unverified_or_dropped} unverified/dropped, {s.incomplete_or_unsupported} incomplete/unsupported, {s.still_clear} still clear."
            ),
        )
    ]
    req_facts = ["fact_summary_counts"]
    if s.criteria_or_route_changed > 0:
        facts.append(
            ai_provider.EvidenceFact(
                fact_id="fact_criteria_or_route_changed",
                role="criteria_or_route_changed",
                quantity=float(s.criteria_or_route_changed),
                unit=None,
                relation="policy_or_route_shift_not_geometry",
                statement="Rule, threshold, classification, or path route modifications occurred; criteria/route changes never prove physical geometry separation alone.",
            )
        )
        req_facts.append("fact_criteria_or_route_changed")
    if s.resolved_provisional_or_context > 0 or s.unverified_or_dropped > 0:
        facts.append(
            ai_provider.EvidenceFact(
                fact_id="fact_provisional_or_unverified",
                role="provisional_or_unverified",
                quantity=float(
                    s.resolved_provisional_or_context + s.unverified_or_dropped
                ),
                unit=None,
                relation="unverified_correspondence_or_dropped",
                statement="Unmatched, provisional, or dropped checks never count as verified physical resolution.",
            )
        )
        req_facts.append("fact_provisional_or_unverified")
    if s.worsened_issue > 0 or s.new_issue > 0:
        facts.append(
            ai_provider.EvidenceFact(
                fact_id="fact_regressions_or_new_risks",
                role="regressions_or_new_risks",
                quantity=float(s.worsened_issue + s.new_issue),
                unit=None,
                relation="regression_detected",
                statement=f"Regressions/new risks detected ({s.worsened_issue} worsened, {s.new_issue} new issues).",
            )
        )
        req_facts.append("fact_regressions_or_new_risks")
    if intel.stale_target:
        facts.append(
            ai_provider.EvidenceFact(
                fact_id="fact_stale_target",
                role="stale_target",
                relation="target_snapshot_stale",
                statement="Target revision evaluation is stale and must be revalidated before acceptance.",
            )
        )
        req_facts.append("fact_stale_target")

    lims = [
        ai_provider.LimitationFact(
            limitation_id="lim_advisory_compare",
            statement="Comparison synthesis summarizes recorded baseline/target snapshots only; it never confirms mappings or approves a revision.",
        ),
        ai_provider.LimitationFact(
            limitation_id="lim_correspondence",
            statement="Physical resolution claims require verified occurrence/obstacle correspondence and unchanged evaluation criteria.",
        ),
    ]
    req_lims = ["lim_advisory_compare", "lim_correspondence"]

    return ai_provider.ComparisonEvidenceContext(
        subject_id=intel.target_revision_id,
        baseline_lineage=intel.baseline_lineage,
        scope_mode=intel.scope_mode,
        geometry_changed=intel.geometry_changed,
        classification_changed=intel.classification_changed,
        engine_changed=intel.engine_changed,
        scope_changed=intel.scope_changed,
        stale_target=intel.stale_target,
        total_compared_rows=s.total_compared_rows,
        resolved_verified=s.resolved_verified,
        resolved_provisional_or_context=s.resolved_provisional_or_context,
        improved_open=s.improved_open,
        persistent_issue=s.persistent_issue,
        worsened_issue=s.worsened_issue,
        new_issue=s.new_issue,
        still_clear=s.still_clear,
        review_required=s.review_required,
        criteria_or_route_changed=s.criteria_or_route_changed,
        incomplete_or_unsupported=s.incomplete_or_unsupported,
        unverified_or_dropped=s.unverified_or_dropped,
        path_obstacle_count_baseline=s.path_obstacle_count_baseline,
        path_obstacle_count_target=s.path_obstacle_count_target,
        allowed_assessments=intel.allowed_assessments,
        key_deltas=key_deltas,
        allowed_delta_ids=[d.delta_id for d in key_deltas],
        facts=facts,
        required_fact_ids=req_facts,
        limitations=lims,
        required_limitation_ids=req_lims,
        new_risks=intel.new_risks,
        remaining_checklist=intel.remaining_checklist,
        unverified_items=intel.unverified_items,
    )
