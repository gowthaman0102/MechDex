"""Count one static pair or one path, independently of witness multiplicity."""

from collections import Counter, defaultdict
from uuid import UUID

import run_compare
import store
from access import membership, transaction
from bundles import fetch, plan
from contracts import Wire
from fastapi import APIRouter, HTTPException, Request
from reviews import history

router = APIRouter(prefix="/api/projects/{project}")


class Difference(Wire):
    baseline: UUID
    target: UUID
    units: str
    geometry_changed: bool
    classification_changed: bool
    engine_changed: bool
    scope_changed: bool
    static: dict
    paths: list[dict]
    unmatched_paths: list[UUID]


def motion_gap(item):
    return min(
        (m["minimum_gap_mm"] for m in item["obstacles"] if m["role"] == "obstacle"),
        default=None,
    )


def route(item):
    return {
        k: v
        for k, v in item["inputs"]["spec"]["normalized"].items()
        if k not in ("previous", "reference", "target_id", "required")
    }


def criteria(item):
    return sorted(
        {r["rule"]["id"] for r in item["inputs"]["resolution"].values() if r["rule"]}
    )


def verified_obstacles(before, after, mappings):
    # Do not call a missing or substituted obstacle a repaired design.
    from collections import Counter
    from uuid import UUID

    links = {e["occurrence_id"]: e["target_id"] for e in mappings}

    def products(m):
        result = {}
        for row in m["obstacles"]:
            if row["role"] == "mount":
                continue
            oid = row["obstacle_id"]
            t = m["inputs"]["occurrences"][oid]["trace"]
            value = None
            if t and t["identity"] == "source" and t["solid_count"] == 1:
                try:
                    value = UUID(t["path"][-1]["product_id"] or "")
                except ValueError:
                    pass
            result[oid] = value
        return result

    old, new = products(before), products(after)
    a, b = Counter(old.values()), Counter(new.values())
    return all(
        links.get(oid) in new or (value and a[value] == b[value] == 1)
        for oid, value in old.items()
    )


def compare(db, a, b):
    x, y = a["snapshot"], b["snapshot"]
    old, new = x["static"], y["static"]
    if (
        a["model_id"] != b["model_id"]
        or old["number"] > new["number"]
        or (old["number"] == new["number"] and a["seq"] >= b["seq"])
    ):
        raise HTTPException(409, "Choose an earlier bundle of this model")
    same = a["revision_id"] == b["revision_id"]
    version = (
        None if same else y["mapping_version"] if new["parent_id"] == old["id"] else 0
    )
    if a["run_id"] == b["run_id"]:
        static = {"change": "Same static run", "run_id": a["run_id"]}
    else:
        static = run_compare.compare_runs(
            db,
            store.load(db, a["revision_id"], False, a["run_id"]),
            store.load(db, b["revision_id"], False, b["run_id"]),
            version,
        )
    classes = x["static_inputs"]["assignments"] != y["static_inputs"]["assignments"]
    engines = (
        old["engine"] != new["engine"]
        or x["static_inputs"]["policy_engine"] != y["static_inputs"]["policy_engine"]
    )
    scope = len(old["parts"]) != len(new["parts"]) or set(
        x["lineages"].values()
    ) != set(y["lineages"].values())
    if not same:
        # Same cardinality alone cannot prove that an obstacle survived.
        left = x["static_inputs"].get("traces", {})
        right = y["static_inputs"].get("traces", {})

        def product_ids(traces):
            return {
                t["path"][-1]["product_id"]
                for t in traces.values()
                if t and t["identity"] == "source"
            }

        if left and right and product_ids(left) != product_ids(right):
            scope = True
    for row in static.get("rows", []):
        if row["change"] == "Resolved" and (classes or engines or scope):
            row["change"] = "Context changed"
    before = {x["lineages"][m["spec_id"]]: m for m in x["motions"]}
    rows = []
    for m in y["motions"]:
        prior = before.pop(y["lineages"][m["spec_id"]], None)
        if not prior:
            rows.append(
                {"after": m["id"], "change": "New check", "outcome": m["outcome"]}
            )
            continue
        changed = criteria(prior) != criteria(m)
        old_target = prior["inputs"]["spec"]["normalized"]["target_id"]
        new_target = m["inputs"]["spec"]["normalized"]["target_id"]
        path_changed = route(prior) != route(m) or (same and old_target != new_target)
        scope |= prior["inputs"]["spec"]["normalized"].get("required", True) != m[
            "inputs"
        ]["spec"]["normalized"].get("required", True)
        engine = prior["inputs"]["engine"] != m["inputs"]["engine"]
        engines |= engine
        g, h = motion_gap(prior), motion_gap(m)
        if "incomplete" in (prior["outcome"], m["outcome"]):
            state = "Incomplete"
        elif path_changed:
            state = "Route changed"
        elif changed:
            state = "Criteria changed"
        elif (
            classes
            or engine
            or scope
            or (
                not same
                and static.get("unmatched_before")
                and not verified_obstacles(prior, m, y["mappings"])
            )
        ):
            state = "Context changed"
        elif "review" in (prior["outcome"], m["outcome"]):
            state = "Review contact"
        elif prior["outcome"] == m["outcome"]:
            state = "Still clear" if m["outcome"] == "clear" else "Still open"
        else:
            state = "Resolved" if m["outcome"] == "clear" else "New issue"
        rows.append(
            {
                "before": prior["id"],
                "after": m["id"],
                "previous_gap": g,
                "current_gap": h,
                "delta": h - g if g is not None and h is not None else None,
                "change": state,
                "criteria_changed": changed,
                "route_changed": path_changed,
                "binding": m["inputs"].get("binding"),
                "before_target": old_target,
                "after_target": new_target,
                "previous_outcome": prior["outcome"],
                "outcome": m["outcome"],
                "previous_rules": criteria(prior),
                "rules": criteria(m),
            }
        )
    return Difference(
        baseline=a["id"],
        target=b["id"],
        units="mm",
        geometry_changed=old["digest"] != new["digest"],
        classification_changed=classes,
        engine_changed=engines,
        scope_changed=scope,
        static=static,
        paths=rows,
        unmatched_paths=[m["id"] for m in before.values()],
    )


@router.get("/bundles/{bundle}/compare/{baseline}", response_model=Difference)
def comparison(request: Request, project: UUID, bundle: UUID, baseline: UUID):
    with transaction(request) as (db, actor):
        membership(db, actor, project)
        return compare(db, fetch(db, project, baseline), fetch(db, project, bundle))


class Totals(Wire):
    checks: int
    binary_denominator: int
    pass_rate: float | None
    complete: bool
    states: dict[str, int]
    by_kind: dict[str, dict[str, int]]
    by_severity: dict[str, dict[str, int]]
    nonpassing_checks: int
    static_findings: int
    obstacle_rows: int
    unrequested: int


def totals(rows, missing=0, stale=False):
    kinds = defaultdict(Counter)
    severities = defaultdict(Counter)
    counts = Counter()
    for c in rows:
        state = c["state"]
        counts[state] += 1
        kinds[c["kind"]][state] += 1
        severities[c["severity"]][state] += 1
    n = counts["passed"] + counts["failed"]
    return Totals(
        checks=len(rows),
        binary_denominator=n,
        pass_rate=100 * counts["passed"] / n if n else None,
        complete=bool(rows) and len(rows) == n and not stale,
        states=counts,
        by_kind=kinds,
        by_severity=severities,
        nonpassing_checks=len(rows) - counts["passed"],
        static_findings=sum(c["kind"] == "static" for c in rows),
        obstacle_rows=sum(c["obstacles"] for c in rows),
        unrequested=missing,
    )


class Selection(Wire):
    model_id: UUID
    revision_id: UUID
    bundle_id: UUID | None
    stale: bool
    review: str
    historical: bool
    counts: Totals


class Dashboard(Wire):
    models: int
    revisions: int
    selections: list[Selection]
    counts: Totals
    changes: Difference | None


@router.get("/dashboard", response_model=Dashboard)
def dashboard(
    request: Request,
    project: UUID,
    revision: UUID | None = None,
    baseline: UUID | None = None,
):
    with transaction(request) as (db, actor):
        membership(db, actor, project, exclusive=True)
        count = db.execute(
            """SELECT count(distinct m.id) models,count(r.id) revisions FROM models m LEFT JOIN revisions r ON r.model_id=m.id WHERE m.project_id=%s""",
            (project,),
        ).fetchone()
        keys = (
            [revision]
            if revision
            else [
                r["id"]
                for r in db.execute(
                    """SELECT DISTINCT ON(m.id) r.id FROM models m JOIN revisions r ON m.id=r.model_id WHERE m.project_id=%s ORDER BY m.id,r.number DESC""",
                    (project,),
                )
            ]
        )
        base = fetch(db, project, baseline) if baseline else None
        changes = None
        selections = []
        all_checks = []
        missing = 0
        for key in keys:
            status, orig, *_ = plan(db, project, key)
            record = fetch(db, project, status.latest) if status.latest else None
            checks = record["snapshot"]["checks"] if record else []
            review = history(db, status.latest) if record else []
            state = review[-1]["decision"] if review else "pending"
            absent = (
                len(record["snapshot"]["not_requested"])
                if record
                else len(status.not_requested)
            )
            if base and record and base["model_id"] == record["model_id"]:
                changes = compare(db, base, record)
            selections.append(
                Selection(
                    model_id=orig["model_id"],
                    revision_id=key,
                    bundle_id=status.latest,
                    stale=status.stale,
                    review=state,
                    historical=not status.head or status.stale,
                    counts=totals(checks, absent, status.stale),
                )
            )
            all_checks.extend(checks)
            missing += absent
        if base and not changes:
            raise HTTPException(409, "No matching target")
        return Dashboard(
            **count,
            selections=selections,
            counts=totals(all_checks, missing, any(s.stale for s in selections)),
            changes=changes,
        )
