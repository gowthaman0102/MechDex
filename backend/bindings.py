"""Explicit ancestry and conservative occurrence binding for corrected uploads."""

from uuid import UUID, uuid4

import components
from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from psycopg.types.json import Jsonb


def replay(db, actor, token, operation, digest):
    if not token:
        return None
    db.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
        (str(actor) + str(token),),
    )
    row = db.execute(
        "SELECT * FROM request_receipts WHERE actor=%s AND token=%s", (actor, token)
    ).fetchone()
    if row and (row["payload"] != digest or row["operation"] != operation):
        raise HTTPException(409, "Conflicting request key")
    return row and row["result"]


def remember(db, actor, token, operation, digest, result):
    if token:
        db.execute(
            "INSERT INTO request_receipts VALUES(%s,%s,%s,%s,%s)",
            (actor, token, operation, digest, result),
        )


def specs(db, key):
    return db.execute(
        """SELECT DISTINCT ON(s.series) s.*,coalesce(o.root_series,s.series) lineage
 FROM path_specs s LEFT JOIN path_origins o ON o.spec_id=s.id
 WHERE s.revision_id=%s ORDER BY s.series,s.version DESC""",
        (key,),
    ).fetchall()


def inherit(db, actor, project, rev):
    for parent in specs(db, rev["parent_id"]):
        # A copied definition never carries a previous revision's target UUID or measurement.
        values = [
            Jsonb(parent[k] | {"target_id": None, "previous": None})
            for k in ("nominal", "normalized")
        ]
        sid = db.execute(
            """INSERT INTO path_specs(project_id,model_id,revision_id,series,version,nominal,normalized,author)
  VALUES(%s,%s,%s,%s,1,%s,%s,%s) RETURNING id""",
            (project, rev["model_id"], rev["id"], uuid4(), *values, actor),
        ).fetchone()["id"]
        db.execute(
            "INSERT INTO path_origins VALUES(%s,%s,%s)",
            (sid, parent["id"], parent["lineage"]),
        )


def stable(part):
    t = part.trace
    if not t or t.identity != "source" or t.solid_count != 1:
        return None
    leaf = t.path[-1]
    try:
        product = UUID(leaf.product_id or "")
    except ValueError:
        return None
    if not product.int or not leaf.instance_id:
        return None
    return product


def match(db, base, target, oid):
    active, blocked, seq = components.links(db, base, target)
    if oid in active:
        row = active[oid]
        return row["target_id"], "confirmed", row["id"], seq
    if oid and oid not in blocked:
        before, after = (
            components.components(db, base),
            components.components(db, target),
        )
        a = next(p for p in before if p.id == oid)
        uid = stable(a)
        candidates = [p for p in after if stable(p) == uid]
        if uid and sum(stable(p) == uid for p in before) == len(candidates) == 1:
            b = candidates[0]
            if (
                a.signature == b.signature
                and b.id not in {v["target_id"] for v in active.values()}
                and [n.instance_id for n in a.trace.path]
                == [n.instance_id for n in b.trace.path]
            ):
                return (
                    b.id,
                    "unique persistent product UUID, instance chain and signature",
                    None,
                    seq,
                )
    return None, "unresolved", None, seq


def resolve(db, spec):
    # Follow each parent link, including corrections after a mapping withdrawal.
    chain = []
    row = spec
    while True:
        parent = db.execute(
            """SELECT s.* FROM path_origins o JOIN path_specs s ON s.id=o.parent_spec WHERE o.spec_id=%s""",
            (row["id"],),
        ).fetchone()
        if not parent:
            break
        chain.append((parent, row["revision_id"]))
        row = parent
    if not chain:
        return None
    oid = row["target_id"]
    steps = []
    for parent, key in reversed(chain):
        old = oid
        oid, basis, event, seq = match(db, parent["revision_id"], key, old)
        steps.append(
            {
                "parent_spec": parent["id"],
                "before": old,
                "after": oid,
                "basis": basis,
                "event": event,
                "mapping_version": seq,
            }
        )
    spec["normalized"]["target_id"] = str(oid) if oid else None
    return jsonable_encoder(steps)
