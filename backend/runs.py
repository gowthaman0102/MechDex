"""Snapshot policy inputs and evaluate a bounded set of immutable pair measurements."""

import hashlib
import json
import time
from datetime import datetime
from uuid import UUID

from psycopg.types.json import Jsonb
from pydantic import Field

import engineering
from components import assignments
from contracts import ConfirmedClass, Wire
from policies import current


class Configuration(Wire):
    configuration: str = Field(pattern="^[0-9a-f]{64}$")
    policy_engine: str
    engine: str
    revision_id: UUID
    rules: list[engineering.Policy]
    assignments: dict[UUID, ConfirmedClass]


class Evaluate(Wire):
    configuration: str = Field(pattern="^[0-9a-f]{64}$")


class Run(Wire):
    id: UUID
    revision_id: UUID
    is_initial: bool
    configuration: str | None
    evaluated_at: datetime | None
    evaluated_by: UUID | None
    engine: str
    review_state: str


def relevant(db, project, model, ids):
    return [
        r
        for r in current(db, project)
        if r["scope"] in ("project", "class")
        or r["scope"] == "model"
        and r["selectors"] == [str(model)]
        or r["scope"] == "occurrence"
        and set(r["selectors"]) <= ids
    ]


def snapshot(db, project, model, rev, engine, ids):
    rules = relevant(db, project, model, {str(i) for i in ids})
    confirmed = {
        str(k): {"event_id": str(v["id"]), "class_id": str(v["class_id"])}
        for k, v in assignments(db, rev).items()
    }
    data = {
        "rules": rules,
        "assignments": confirmed,
        "engine": engine,
        "revision_id": str(rev),
        "policy_engine": engineering.ENGINE,
    }
    # Version UUIDs identify immutable rule contents. Exclude locale-dependent timestamp formatting.
    stable = {
        **data,
        "rules": [r["id"] for r in rules],
        "contact": engineering.CONTACT,
        "volume": engineering.VOLUME,
    }
    data["configuration"] = hashlib.sha256(
        json.dumps(stable, sort_keys=True).encode()
    ).hexdigest()
    return data


def insert(db, actor, model, rule, inputs, pairs, ids, elapsed=None):
    start = time.monotonic()
    rev = inputs["revision_id"]
    results = []
    for fact in pairs:
        left, right = ids[fact["a"]], ids[fact["b"]]
        outcome = engineering.evaluate(fact, inputs, left, right)
        proof = outcome["evaluation"]
        results.append(
            (
                rev,
                left,
                right,
                outcome["status"],
                outcome["severity"],
                fact["gap"],
                outcome["deficit"],
                fact["overlap"],
                Jsonb(fact["points"]),
                Jsonb(proof),
                proof["rule"]["id"] if proof["rule"] else None,
            )
        )
    row = db.execute(
        """INSERT INTO validation_runs(model_id,revision_id,rule_id,engine,elapsed_ms,is_initial,configuration,inputs,evaluated_at,evaluated_by)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s,clock_timestamp(),%s)
        ON CONFLICT(revision_id,configuration) DO NOTHING RETURNING id""",
        (
            model,
            rev,
            rule,
            inputs["engine"],
            elapsed
            if elapsed is not None
            else round((time.monotonic() - start) * 1000),
            elapsed is not None,
            inputs["configuration"],
            Jsonb(inputs),
            actor,
        ),
    ).fetchone()
    if not row:
        return db.execute(
            "SELECT id FROM validation_runs WHERE revision_id=%s AND configuration=%s",
            (rev, inputs["configuration"]),
        ).fetchone()["id"]
    with db.cursor() as cursor:
        cursor.executemany(
            """INSERT INTO findings(run_id,revision_id,left_id,right_id,status,severity,gap_mm,deficit_mm,overlap_mm3,points_mm,evaluation,policy_version)
           VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            [(row["id"], *record) for record in results],
        )
    return row["id"]
