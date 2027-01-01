"""Project-scoped CAD operations. No open transaction while the worker runs."""

import hashlib
from typing import Annotated
from uuid import UUID

import bindings
import cad
import contracts
import paths
import runs
import store
from access import EXPORT, WRITE, audit, membership, transaction
from fastapi import APIRouter, Form, HTTPException, Request, Response, UploadFile
from run_compare import compare_runs

router = APIRouter(prefix="/api")
router.get("/example", response_model=contracts.Preview)(cad.example)


@router.get("/revisions", response_model=contracts.Catalog)
def catalog(request: Request, project_id: UUID | None = None):
    with transaction(request) as (db, actor):
        query = (
            store.HEADER
            + " JOIN project_members pm ON pm.project_id=p.id WHERE pm.user_id=%s"
        )
        args = [actor]
        if project_id:
            membership(db, actor, project_id)
            query += " AND p.id=%s"
            args.append(project_id)
        return {
            "persistent": True,
            "items": db.execute(query + " ORDER BY r.created DESC", args).fetchall(),
        }


def check_upload(db, actor, project, model, parent, minimum, lock=False):
    membership(db, actor, project, WRITE)
    row = db.execute(
        """SELECT p.minimum_mm FROM models m JOIN projects p ON m.project_id=p.id
         WHERE p.id=%s AND m.id=%s"""
        + (" FOR UPDATE OF m" if lock else ""),
        (project, model),
    ).fetchone()
    if not row or (
        parent
        and not db.execute(
            "SELECT 1 FROM revisions WHERE id=%s AND model_id=%s", (parent, model)
        ).fetchone()
    ):
        raise HTTPException(404, "Record not found")
    if row["minimum_mm"] != minimum:
        raise HTTPException(409, "Confirm the current owner-configured project minimum")


@router.post("/revisions", response_model=contracts.Revision)
def upload(
    request: Request,
    file: UploadFile,
    project_id: Annotated[UUID, Form()],
    model_id: Annotated[UUID, Form()],
    minimum: Annotated[float, Form(ge=0, le=10000)],
    parent: Annotated[UUID | None, Form()] = None,
    request_key: Annotated[UUID | None, Form()] = None,
):
    from bundles import automatic

    args = (project_id, model_id, parent, minimum)
    with transaction(request) as (db, actor):
        membership(db, actor, project_id, WRITE)
    name, raw = cad.read_upload(file)
    digest = paths.fingerprint(
        [
            str(project_id),
            str(model_id),
            str(parent),
            minimum,
            name,
            hashlib.sha256(raw).hexdigest(),
        ]
    )

    def settings(db):
        return (
            runs.relevant(db, project_id, model_id, set()),
            [p["id"] for p in bindings.specs(db, parent)],
            db.execute(
                "SELECT id FROM path_rules WHERE project_id=%s ORDER BY id",
                (project_id,),
            ).fetchall(),
        )

    with transaction(request) as (db, actor):
        membership(db, actor, project_id, WRITE)
        previous = bindings.replay(db, actor, request_key, "upload", digest)
        if previous:
            result = store.load(db, previous)
        else:
            check_upload(db, actor, *args)
            before = settings(db)
    if not previous:
        data = cad.calculate(raw, minimum)
        with transaction(request) as (db, actor):
            membership(db, actor, project_id, WRITE)
            previous = bindings.replay(db, actor, request_key, "upload", digest)
            if previous:
                result = store.load(db, previous)
            else:
                check_upload(db, actor, *args, lock=True)
                if settings(db) != before:
                    raise HTTPException(409, "Policy changed during import")
                head = db.execute(
                    "SELECT id FROM revisions WHERE model_id=%s ORDER BY number DESC LIMIT 1",
                    (model_id,),
                ).fetchone()
                try:
                    result = store.save_revision(
                        db,
                        model_id,
                        parent,
                        name,
                        raw,
                        data,
                        protected=(project_id, actor),
                    )
                except ValueError as exc:
                    raise HTTPException(409, str(exc))
                if not head or head["id"] != result["id"]:
                    bindings.inherit(db, actor, project_id, result)
                    audit(
                        db,
                        actor,
                        "revision.save_or_retry",
                        project_id,
                        result["id"],
                        minimum=minimum,
                    )
                bindings.remember(
                    db, actor, request_key, "upload", digest, result["id"]
                )
    automatic(request, project_id, result["id"])
    return result


def authorize(db, actor, key, roles=None):
    row = db.execute(
        """SELECT m.project_id FROM revisions r JOIN models m ON r.model_id=m.id
        JOIN project_members pm ON pm.project_id=m.project_id WHERE r.id=%s AND pm.user_id=%s""",
        (key, actor),
    ).fetchone()
    if not row:
        raise HTTPException(404, "Record not found")
    membership(db, actor, row["project_id"], roles)
    return row["project_id"]


@router.get("/revisions/{key}", response_model=contracts.Revision)
def revision(request: Request, key: UUID, run_id: UUID | None = None):
    with transaction(request) as (db, actor):
        authorize(db, actor, key)
        return store.load(db, key, run_id=run_id)


@router.get(
    "/revisions/{key}/source",
    response_class=Response,
    responses={
        200: {
            "content": {
                "application/octet-stream": {
                    "schema": {"type": "string", "format": "binary"}
                }
            }
        }
    },
)
def source(request: Request, key: UUID):
    with transaction(request) as (db, actor):
        project = authorize(db, actor, key, WRITE)
        row = db.execute(
            "SELECT source_step FROM revisions WHERE id=%s", (key,)
        ).fetchone()
        audit(db, actor, "source.download", project, key)
        return Response(
            bytes(row["source_step"]),
            media_type="application/octet-stream",
            headers={
                "Content-Disposition": f'attachment; filename="{key}.step"',
                "X-Content-Type-Options": "nosniff",
                "Cache-Control": "private, no-store",
            },
        )


@router.get("/revisions/{key}/evidence", response_model=contracts.Evidence)
def evidence(
    request: Request, key: UUID, response: Response, run_id: UUID | None = None
):
    with transaction(request) as (db, actor):
        project = authorize(db, actor, key, EXPORT)
        response.headers["Content-Disposition"] = (
            f'attachment; filename="MechDex-{key}.json"'
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "private, no-store"
        data = store.load(db, key, False, run_id)
        audit(db, actor, "evidence.export", project, data["run_id"])
        return data


@router.get("/revisions/{key}/compare/{base}", response_model=contracts.Comparison)
def comparison(
    request: Request,
    key: UUID,
    base: UUID,
    run_id: UUID | None = None,
    base_run_id: UUID | None = None,
    mapping_version: int | None = None,
):
    with transaction(request) as (db, actor):
        authorize(db, actor, key)
        authorize(db, actor, base)
        try:
            return compare_runs(
                db,
                store.load(db, base, False, base_run_id),
                store.load(db, key, False, run_id),
                mapping_version,
            )
        except ValueError as exc:
            raise HTTPException(409, str(exc))


@router.get("/revisions/{key}/runs", response_model=list[runs.Run])
def run_list(request: Request, key: UUID):
    with transaction(request) as (db, actor):
        authorize(db, actor, key)
        return db.execute(
            """SELECT id,revision_id,is_initial,configuration,evaluated_at,evaluated_by,engine,review_state
         FROM validation_runs WHERE revision_id=%s ORDER BY is_initial DESC,evaluated_at,id""",
            (key,),
        ).fetchall()


def configuration_for(db, project, key):
    initial = store.load(db, key, False)
    ids = [p["id"] for p in initial["parts"]]
    return (
        initial,
        ids,
        runs.snapshot(db, project, initial["model_id"], key, initial["engine"], ids),
    )


@router.get("/revisions/{key}/configuration", response_model=runs.Configuration)
def configuration(request: Request, key: UUID, run_id: UUID | None = None):
    with transaction(request) as (db, actor):
        project = authorize(db, actor, key)
        if run_id:
            row = db.execute(
                "SELECT inputs FROM validation_runs WHERE revision_id=%s AND id=%s",
                (key, run_id),
            ).fetchone()
            if not row:
                raise HTTPException(404, "Unknown run")
            if not row["inputs"]:
                raise HTTPException(409, "Historical configuration unavailable")
            return row["inputs"]
        return configuration_for(db, project, key)[2]


@router.post("/revisions/{key}/runs", response_model=contracts.Evidence)
def evaluate(request: Request, key: UUID, body: runs.Evaluate):
    with transaction(request) as (db, actor):
        project = authorize(db, actor, key, WRITE)
        # B01 project share lock spans the whole evaluation, blocking configuration and membership edits.
        db.execute(
            "SELECT m.id FROM models m JOIN revisions r ON m.id=r.model_id WHERE r.id=%s FOR UPDATE OF m",
            (key,),
        )
        original, ids, inputs = configuration_for(db, project, key)
        if inputs["configuration"] != body.configuration:
            raise HTTPException(409, "Reload current policy and assignments")
        minimum = db.execute(
            "SELECT minimum_mm FROM projects WHERE id=%s", (project,)
        ).fetchone()["minimum_mm"]
        rule = (
            store.minimum_rule(db, original["model_id"], minimum)
            if minimum is not None
            else original["rule_id"]
        )
        run = runs.insert(
            db, actor, original["model_id"], rule, inputs, original["pairs"], ids
        )
        audit(db, actor, "revision.evaluate", project, run)
        return store.load(db, key, False, run)
