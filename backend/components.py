"""Revision-local physical identity and an append-only human correspondence history."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from pydantic import StringConstraints, model_validator

from access import ADMIN, WRITE, audit, membership, transaction
from contracts import Point, Wire
from projects import Name

router = APIRouter(prefix="/api/projects/{project}")
Text = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)
]
REVIEW = ("reviewer",)


class ComponentClass(Name):
    id: UUID
    project_id: UUID
    author: UUID
    created: datetime


class Node(Wire):
    definition: str
    instance: str
    product_name: str | None
    product_id: str | None
    instance_name: str | None
    instance_id: str | None
    local: list[list[float]]
    world: list[list[float]]


class Trace(Wire):
    path: list[Node]
    solid_index: int
    solid_count: int
    identity: Literal["uncertain", "source"]
    basis: str


class Component(Wire):
    id: UUID
    revision_id: UUID
    label: str
    units: Literal["mm"] = "mm"
    source_unit: str
    size: Point
    center: Point
    volume: float
    signature: str
    trace: Trace | None
    classification: Literal["unknown", "proposed", "confirmed"]
    class_id: UUID | None
    confirmation: UUID | None
    latest: UUID | None


class Proposal(Wire):
    occurrence_id: UUID
    class_id: UUID | None = None
    target_id: UUID | None = None
    target_revision: UUID | None = None
    supersedes: UUID | None = None
    source: Text
    reason: Text

    @model_validator(mode="after")
    def selector(self):
        if (self.class_id is None) == (self.target_id is None) or (
            self.target_id is None
        ) != (self.target_revision is None):
            raise ValueError("Choose one class or a target occurrence and revision")
        return self


class Decision(Wire):
    state: Literal["confirmed", "rejected", "withdrawn"]
    reason: Text


class Event(Proposal):
    id: UUID
    seq: int
    project_id: UUID
    revision_id: UUID
    state: Literal["proposed", "confirmed", "rejected", "withdrawn"]
    method: str
    author: UUID
    created: datetime


class Candidate(Wire):
    before: UUID
    after: UUID
    basis: Literal[
        "confirmed",
        "unique signature, provisional",
        "ambiguous signature",
        "source candidate",
        "manual review",
    ]
    event_id: UUID | None = None


def require(row):
    if not row:
        raise HTTPException(404, "Record not found")
    return row


def revision(db, project, key):
    return require(
        db.execute(
            """SELECT r.id,r.model_id,r.number FROM revisions r JOIN models m ON m.id=r.model_id
         WHERE m.project_id=%s AND r.id=%s""",
            (project, key),
        ).fetchone()
    )


def pair(db, project, base, target):
    a = revision(db, project, base)
    b = revision(db, project, target)
    if a["model_id"] != b["model_id"] or a["number"] >= b["number"]:
        raise HTTPException(409, "Choose an earlier revision of the same model")


def occurrence(db, key, oid):
    require(
        db.execute(
            "SELECT 1 FROM occurrences WHERE revision_id=%s AND id=%s", (key, oid)
        ).fetchone()
    )


def assignments(db, key):
    return {
        r["occurrence_id"]: r
        for r in db.execute(
            """SELECT DISTINCT ON(occurrence_id) occurrence_id,id,class_id,state
     FROM component_events WHERE revision_id=%s AND class_id IS NOT NULL AND state IN ('confirmed','withdrawn')
     ORDER BY occurrence_id,seq DESC""",
            (key,),
        )
        if r["state"] == "confirmed"
    }


def components(db, key):
    confirmed = assignments(db, key)
    latest = {
        r["occurrence_id"]: r
        for r in db.execute(
            """SELECT DISTINCT ON(occurrence_id) occurrence_id,state,id FROM component_events
    WHERE revision_id=%s AND class_id IS NOT NULL ORDER BY occurrence_id,seq DESC""",
            (key,),
        )
    }
    result = []
    for row in db.execute(
        "SELECT id,ordinal,properties,signature,identity_data FROM occurrences WHERE revision_id=%s ORDER BY ordinal",
        (key,),
    ):
        oid = row["id"]
        decision = confirmed.get(oid, {})
        last = latest.get(oid, {})
        state = (
            "confirmed"
            if decision
            else "proposed"
            if last.get("state") == "proposed"
            else "unknown"
        )
        result.append(
            Component(
                **row["properties"],
                id=oid,
                signature=row["signature"],
                revision_id=key,
                label=f"Solid {row['ordinal'] + 1:02}",
                trace=row["identity_data"],
                classification=state,
                class_id=decision.get("class_id"),
                confirmation=decision.get("id"),
                latest=last.get("id"),
            )
        )
    return result


@router.get("/classes", response_model=list[ComponentClass])
def classes(request: Request, project: UUID):
    with transaction(request) as (db, actor):
        membership(db, actor, project)
        return db.execute(
            "SELECT * FROM component_classes WHERE project_id=%s ORDER BY name",
            (project,),
        ).fetchall()


@router.post("/classes", response_model=ComponentClass, status_code=201)
def define_class(request: Request, project: UUID, body: Name):
    with transaction(request) as (db, actor):
        membership(db, actor, project, ADMIN, exclusive=True)
        row = db.execute(
            "INSERT INTO component_classes(project_id,name,author) VALUES(%s,%s,%s) ON CONFLICT DO NOTHING RETURNING *",
            (project, body.name, actor),
        ).fetchone()
        if not row:
            raise HTTPException(409, "Class already exists")
        audit(db, actor, "class.create", project, row["id"])
        return row


@router.get("/revisions/{key}/occurrences", response_model=list[Component])
def listing(request: Request, project: UUID, key: UUID):
    with transaction(request) as (db, actor):
        membership(db, actor, project)
        revision(db, project, key)
        return components(db, key)


@router.get("/revisions/{key}/occurrences/{oid}", response_model=Component)
def detail(request: Request, project: UUID, key: UUID, oid: UUID):
    return require(
        next((item for item in listing(request, project, key) if item.id == oid), None)
    )


@router.get("/revisions/{key}/events", response_model=list[Event])
def events(request: Request, project: UUID, key: UUID):
    with transaction(request) as (db, actor):
        membership(db, actor, project)
        revision(db, project, key)
        return db.execute(
            "SELECT * FROM component_events WHERE revision_id=%s ORDER BY seq", (key,)
        ).fetchall()


def append(db, actor, project, key, body, state):
    latest = db.execute(
        """SELECT id FROM component_events WHERE occurrence_id=%s AND target_revision IS NOT DISTINCT FROM %s
        ORDER BY seq DESC LIMIT 1""",
        (body.occurrence_id, body.target_revision),
    ).fetchone()
    if (latest and latest["id"]) != body.supersedes:
        raise HTTPException(409, "Stale event. Reload history")
    row = db.execute(
        """INSERT INTO component_events(project_id,revision_id,occurrence_id,class_id,target_revision,target_id,state,source,reason,author,supersedes)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
        (
            project,
            key,
            body.occurrence_id,
            body.class_id,
            body.target_revision,
            body.target_id,
            state,
            body.source,
            body.reason,
            actor,
            body.supersedes,
        ),
    ).fetchone()
    if body.target_id and state in ("confirmed", "withdrawn"):
        db.execute(
            "DELETE FROM confirmed_links WHERE revision_id=%s AND target_revision=%s AND occurrence_id=%s",
            (key, body.target_revision, body.occurrence_id),
        )
        if (
            state == "confirmed"
            and not db.execute(
                "INSERT INTO confirmed_links VALUES(%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                (
                    key,
                    body.target_revision,
                    body.occurrence_id,
                    body.target_id,
                    row["id"],
                ),
            ).rowcount
        ):
            raise HTTPException(409, "Target already has a confirmed link")
    audit(
        db,
        actor,
        ("classification." if body.class_id else "mapping.") + state,
        project,
        row["id"],
    )
    return row


@router.post("/revisions/{key}/events", response_model=Event, status_code=201)
def propose(request: Request, project: UUID, key: UUID, body: Proposal):
    with transaction(request) as (db, actor):
        membership(db, actor, project, WRITE, exclusive=True)
        revision(db, project, key)
        occurrence(db, key, body.occurrence_id)
        if body.class_id:
            require(
                db.execute(
                    "SELECT 1 FROM component_classes WHERE id=%s AND project_id=%s",
                    (body.class_id, project),
                ).fetchone()
            )
        else:
            pair(db, project, key, body.target_revision)
            occurrence(db, body.target_revision, body.target_id)
        return append(db, actor, project, key, body, "proposed")


@router.post("/revisions/{key}/events/{event}/decisions", response_model=Event)
def decide(request: Request, project: UUID, key: UUID, event: UUID, body: Decision):
    with transaction(request) as (db, actor):
        membership(db, actor, project, REVIEW, exclusive=True)
        row = require(
            db.execute(
                "SELECT * FROM component_events WHERE project_id=%s AND revision_id=%s AND id=%s",
                (project, key, event),
            ).fetchone()
        )
        if row["state"] != ("confirmed" if body.state == "withdrawn" else "proposed"):
            raise HTTPException(409, "Decision incompatible with event state")
        data = {k: row[k] for k in Proposal.model_fields}
        data.update(supersedes=event, reason=body.reason)
        return append(db, actor, project, key, Proposal(**data), body.state)


def links(db, base, target, version=None):
    history = db.execute(
        """SELECT * FROM component_events WHERE revision_id=%s AND target_revision=%s ORDER BY seq""",
        (base, target),
    ).fetchall()
    if version is None:
        version = history[-1]["seq"] if history else 0
    if version and not any(r["seq"] == version for r in history):
        raise HTTPException(404, "Mapping history unavailable")
    active = {}
    blocked = set()
    for r in history:
        if r["seq"] > version:
            break
        oid = r["occurrence_id"]
        blocked.add(oid)
        if r["state"] == "confirmed":
            active[oid] = r
        elif r["state"] == "withdrawn":
            active.pop(oid, None)
    return active, blocked, version


def rotated(a, b):
    if not (a.trace and b.trace):
        return False
    x, y = a.trace.path[-1].world, b.trace.path[-1].world
    return any(abs(x[i][j] - y[i][j]) > 1e-9 for i in range(3) for j in range(3))


def candidates(before, after, active, blocked):
    from collections import Counter

    left = Counter(p.signature for p in before)
    right = Counter(p.signature for p in after)
    targets = {row["target_id"] for row in active.values()}
    for a in before:
        for b in after:
            row = active.get(a.id)
            basis = "manual review"
            if row and row["target_id"] == b.id:
                basis = "confirmed"
            elif not row and b.id not in targets:
                x = (
                    a.trace.path[-1]
                    if a.trace and a.trace.identity == "source"
                    else None
                )
                y = (
                    b.trace.path[-1]
                    if b.trace and b.trace.identity == "source"
                    else None
                )
                if (
                    x
                    and y
                    and x.product_id
                    and x.product_id == y.product_id
                    and x.instance_id == y.instance_id
                ):
                    basis = "source candidate"
                elif a.signature == b.signature:
                    basis = "ambiguous signature"
                    if (
                        not x
                        and not y
                        and not rotated(a, b)
                        and a.id not in blocked
                        and left[a.signature] == right[b.signature] == 1
                    ):
                        basis = "unique signature, provisional"
            yield Candidate(
                before=a.id,
                after=b.id,
                basis=basis,
                event_id=row["id"] if basis == "confirmed" else None,
            )


@router.get("/revisions/{key}/candidates/{target}", response_model=list[Candidate])
def matches(request: Request, project: UUID, key: UUID, target: UUID):
    with transaction(request) as (db, actor):
        membership(db, actor, project)
        pair(db, project, key, target)
        active, blocked, _ = links(db, key, target)
        return list(
            candidates(components(db, key), components(db, target), active, blocked)
        )
