"""Human decisions on exact evidence, with project and model qualification."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from access import ADMIN, audit, membership, transaction
from bindings import remember, replay
from bundles import fetch, plan
from components import Text, require
from contracts import Wire
from fastapi import APIRouter, HTTPException, Request
from paths import fingerprint
from pydantic import StrictBool

router = APIRouter(prefix="/api/projects/{project}")
REVIEW = ("reviewer",)


class Designate(Wire):
    reviewer: UUID
    model_id: UUID
    active: StrictBool
    reason: Text


class Designation(Designate):
    id: UUID
    author: UUID
    created: datetime
    project_id: UUID
    membership_event: int
    seq: int


class Verdict(Wire):
    decision: Literal["approve", "reject", "request_changes"]
    previous: UUID | None = None
    reason: Text


class Submission(Verdict):
    request_key: UUID


class ReviewEvent(Verdict):
    id: UUID
    bundle_id: UUID
    model_id: UUID
    project_id: UUID
    designation: UUID
    version: int
    actor: UUID
    created: datetime


def member_event(db, project, user):
    return require(
        db.execute(
            """SELECT max(id) id FROM audit_events WHERE project_id=%s AND subject=%s AND action IN ('member.set','member.remove')""",
            (project, user),
        ).fetchone()["id"]
    )


@router.post("/designations", response_model=Designation, status_code=201)
def designate(request: Request, project: UUID, body: Designate):
    with transaction(request) as (db, actor):
        membership(db, actor, project, ADMIN, exclusive=True)
        membership(db, body.reviewer, project, REVIEW)
        require(
            db.execute(
                "SELECT id FROM models WHERE project_id=%s AND id=%s",
                (project, body.model_id),
            ).fetchone()
        )
        event = member_event(db, project, body.reviewer)
        row = db.execute(
            """INSERT INTO reviewer_scope(project_id,model_id,reviewer,active,reason,author,membership_event)
   VALUES(%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
            (
                project,
                body.model_id,
                body.reviewer,
                body.active,
                body.reason,
                actor,
                event,
            ),
        ).fetchone()
        audit(db, actor, "review.designate", project, row["id"])
        return row


@router.get("/designations", response_model=list[Designation])
def designations(request: Request, project: UUID):
    with transaction(request) as (db, actor):
        membership(db, actor, project, ("owner", "reviewer"))
        return db.execute(
            "SELECT * FROM reviewer_scope WHERE project_id=%s ORDER BY seq DESC",
            (project,),
        ).fetchall()


def history(db, bundle):
    return db.execute(
        "SELECT * FROM review_events WHERE bundle_id=%s ORDER BY version", (bundle,)
    ).fetchall()


@router.get("/bundles/{bundle}/decisions", response_model=list[ReviewEvent])
def decisions(request: Request, project: UUID, bundle: UUID):
    with transaction(request) as (db, actor):
        membership(db, actor, project)
        fetch(db, project, bundle)
        return history(db, bundle)


@router.post("/bundles/{bundle}/decisions", response_model=ReviewEvent)
def decide(request: Request, project: UUID, bundle: UUID, body: Submission):
    with transaction(request) as (db, actor):
        membership(db, actor, project, REVIEW, exclusive=True)
        record = fetch(db, project, bundle)
        model = record["model_id"]
        scope = db.execute(
            """SELECT * FROM reviewer_scope WHERE project_id=%s AND model_id=%s AND reviewer=%s ORDER BY seq DESC LIMIT 1""",
            (project, model, actor),
        ).fetchone()
        if (
            not scope
            or not scope["active"]
            or scope["membership_event"] != member_event(db, project, actor)
        ):
            raise HTTPException(403, "Current reviewer designation required")
        digest = fingerprint([str(bundle), body.model_dump(mode="json")])
        prior = replay(db, actor, body.request_key, "review", digest)
        if prior:
            return db.execute(
                "SELECT * FROM review_events WHERE id=%s", (prior,)
            ).fetchone()
        status = plan(db, project, record["revision_id"])[0]
        if not status.head or status.stale or status.latest != bundle:
            raise HTTPException(409, "Historical or stale evidence")
        events = history(db, bundle)
        if body.previous != (events[-1]["id"] if events else None):
            raise HTTPException(409, "Decision version conflict")
        checks = record["snapshot"]["checks"]
        if body.decision == "approve" and (
            not checks
            or record["retryable"]
            or any(c["state"] != "passed" for c in checks)
        ):
            raise HTTPException(409, "All requested checks must pass before approval")
        row = db.execute(
            """INSERT INTO review_events(project_id,model_id,bundle_id,designation,version,previous,decision,reason,actor)
  VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
            (
                project,
                model,
                bundle,
                scope["id"],
                len(events) + 1,
                body.previous,
                body.decision,
                body.reason,
                actor,
            ),
        ).fetchone()
        remember(db, actor, body.request_key, "review", digest, row["id"])
        audit(db, actor, "review." + body.decision, project, row["id"])
        return row


class Audit(Wire):
    id: int
    occurred: datetime
    actor: UUID | None
    action: str
    subject: UUID | None
    role: str | None
    minimum_mm: float | None
    project_id: UUID


@router.get("/audit", response_model=list[Audit])
def audit_history(request: Request, project: UUID, after: int = 0):
    with transaction(request) as (db, actor):
        membership(db, actor, project, ("owner", "reviewer"))
        return db.execute(
            "SELECT * FROM audit_events WHERE project_id=%s AND id>%s ORDER BY id LIMIT 100",
            (project, after),
        ).fetchall()
