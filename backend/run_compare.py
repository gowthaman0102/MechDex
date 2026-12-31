"""Compare frozen measurement decisions with a replayable occurrence mapping."""

from components import candidates, components, links


def criteria(pair, record):
    proof = pair.get("evaluation")
    if not proof:
        return (record["engine"], record["rule_id"]), record["minimum"]
    rule = proof["rule"]
    if not rule:
        return None, None
    return (
        record["engine"],
        proof["policy_engine"],
        rule["id"],
        proof["contact_tolerance_mm"],
        proof["volume_tolerance_mm3"],
    ), rule["minimum_mm"]


def transition(a, b, changed):
    if "incomplete" in (a, b):
        return "Incomplete"
    if changed:
        return "Criteria changed"
    if "contact" in (a, b):
        return "Review contact"
    if a == b:
        return "Still clear" if b == "clear" else "Still open"
    if b == "clear":
        return "Resolved"
    if a == "clear":
        return "New issue"
    return "Issue changed"


def compare_runs(db, old, new, version=None):
    same = old["id"] == new["id"]
    if (
        old["model_id"] != new["model_id"]
        or old["number"] > new["number"]
        or old["run_id"] == new["run_id"]
    ):
        raise ValueError("Choose distinct runs or an earlier revision of this model")
    mapping = {}
    if same:
        if version:
            raise ValueError("A single revision uses occurrence UUIDs")
        version = 0
        for p in old["parts"]:
            mapping[p["id"]] = (p["id"], "same occurrence", None)
    else:
        active, blocked, version = links(db, old["id"], new["id"], version)
        for link in candidates(
            components(db, old["id"]), components(db, new["id"]), active, blocked
        ):
            if link.basis in ("confirmed", "unique signature, provisional"):
                mapping[link.after] = (link.before, link.basis, link.event_id)
    before = {frozenset([p["left_id"], p["right_id"]]): p for p in old["pairs"]}
    used = set()
    rows = []
    for p in new["pairs"]:
        row = {"after": p["id"], "change": "Unmatched"}
        rows.append(row)
        if not all(p[k] in mapping for k in ("left_id", "right_id")):
            continue
        selected = [mapping[p[k]] for k in ("left_id", "right_id")]
        previous = before.get(frozenset(x[0] for x in selected))
        if not previous:
            continue
        used.add(previous["id"])
        a, minimum = criteria(previous, old)
        b, current = criteria(p, new)
        changed = a != b
        change = (
            transition(previous["status"], p["status"], changed)
            if a and b
            else "Incomplete"
        )
        row.update(
            before=previous["id"],
            previous_status=previous["status"],
            previous_gap=previous["gap"],
            current_gap=p["gap"],
            delta=p["gap"] - previous["gap"],
            previous_minimum=minimum,
            current_minimum=current,
            criteria_changed=changed,
            change=change,
            provenance=[x[1] for x in selected],
            mapping_events=[x[2] for x in selected if x[2]],
        )
    return {
        "baseline": old["id"],
        "target": new["id"],
        "previous_minimum": old["minimum"],
        "baseline_run": old["run_id"],
        "target_run": new["run_id"],
        "mapping_version": version,
        "method": "Same revision UUIDs"
        if same
        else "Confirmed links first; unique anonymous signatures provisional",
        "unmatched_before": [p["id"] for p in old["pairs"] if p["id"] not in used],
        "rows": rows,
    }
