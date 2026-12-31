"""Compare only uniquely identifiable pairs under the same rule and engine."""

from collections import Counter


def compare(old, new):
    if old["model_id"] != new["model_id"] or old["number"] >= new["number"]:
        raise ValueError("Choose an earlier revision of this model.")
    counts = [Counter(p["signature"] for p in d["parts"]) for d in (old, new)]

    def key(d, p):
        return tuple(sorted(d["parts"][p[k]]["signature"] for k in ("a", "b")))

    before = {key(old, p): p for p in old["pairs"]}
    rows = []
    used = set()
    for p in new["pairs"]:
        sig = key(new, p)
        row = {"after": p["id"], "change": "Unmatched"}
        if all(c[s] == 1 for c in counts for s in sig):
            prev = before[sig]
            used.add(prev["id"])
            if old["rule_id"] != new["rule_id"] or old["engine"] != new["engine"]:
                change = "Criteria changed"
            elif "contact" in (prev["status"], p["status"]):
                change = "Review contact"
            elif prev["status"] == p["status"]:
                change = "Still clear" if p["status"] == "clear" else "Still open"
            elif p["status"] == "clear":
                change = "Resolved"
            elif prev["status"] == "clear":
                change = "New issue"
            else:
                change = "Issue changed"
            row.update(
                before=prev["id"],
                previous_gap=prev["gap"],
                previous_status=prev["status"],
                delta=p["gap"] - prev["gap"],
                change=change,
            )
        rows.append(row)
    return dict(
        baseline=old["id"],
        target=new["id"],
        previous_minimum=old["minimum"],
        unmatched_before=[p["id"] for p in old["pairs"] if p["id"] not in used],
        method="Unique geometry signatures, provisional",
        rows=rows,
    )
