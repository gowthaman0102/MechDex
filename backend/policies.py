"""Only owners edit policy. Changes append immutable versions under a project lock."""

from uuid import UUID

from fastapi import APIRouter, HTTPException, Request

from access import ADMIN, audit, membership, transaction
from components import require
from engineering import Edit, NewRule, Policy, Settings

router = APIRouter(prefix="/api/projects/{project}/rules")
READ = """SELECT r.project_id,r.scope,r.selectors,v.* FROM engineering_rules r
 JOIN engineering_versions v ON v.rule_id=r.id WHERE r.project_id=%s """


def current(db, project):
    return [
        Policy(**row).model_dump(mode="json")
        for row in db.execute(
            READ.replace("SELECT ", "SELECT DISTINCT ON (r.id) ", 1)
            + " ORDER BY r.id,v.version DESC",
            (project,),
        )
    ]


def append(db, actor, project, rule, settings):
    version = db.execute(
        """INSERT INTO engineering_versions(rule_id,version,source_value,unit,minimum_mm,tolerance_mm,contact_allowed,severity,reference,author,active)
     SELECT %s,coalesce(max(version),0)+1,%s,%s,%s,%s,%s,%s,%s,%s,%s FROM engineering_versions WHERE rule_id=%s RETURNING id""",
        (
            rule,
            settings.source_value,
            settings.unit,
            settings.normalized(),
            settings.tolerance_mm,
            settings.contact_allowed,
            settings.severity,
            settings.reference,
            actor,
            settings.active,
            rule,
        ),
    ).fetchone()["id"]
    result = db.execute(READ + " AND v.id=%s", (project, version)).fetchone()
    if result["scope"] == "project" and settings.active:
        db.execute(
            "UPDATE projects SET minimum_mm=%s WHERE id=%s",
            (settings.normalized(), project),
        )
    audit(db, actor, "policy.version", project, version, minimum=settings.normalized())
    return result


def default(db, actor, project, minimum):
    row = db.execute(
        "SELECT id FROM engineering_rules WHERE project_id=%s AND scope='project'",
        (project,),
    ).fetchone()
    if not row:
        row = db.execute(
            "INSERT INTO engineering_rules(project_id,scope,selectors) VALUES(%s,'project','{}') RETURNING id",
            (project,),
        ).fetchone()
    previous = db.execute(
        READ + " AND r.id=%s ORDER BY version DESC LIMIT 1", (project, row["id"])
    ).fetchone()
    if previous and previous["active"] and previous["minimum_mm"] == minimum:
        return
    settings = Settings(
        source_value=minimum,
        unit="mm",
        reference="User-defined project minimum",
        **(
            {k: previous[k] for k in ("contact_allowed", "severity", "tolerance_mm")}
            if previous
            else {}
        ),
    )
    append(db, actor, project, row["id"], settings)


@router.get("", response_model=list[Policy])
def history(request: Request, project: UUID):
    with transaction(request) as (db, actor):
        membership(db, actor, project)
        return db.execute(READ + " ORDER BY r.id,v.version", (project,)).fetchall()


@router.post("", response_model=Policy, status_code=201)
def create(request: Request, project: UUID, body: NewRule):
    with transaction(request) as (db, actor):
        membership(db, actor, project, ADMIN, exclusive=True)
        selectors = sorted(body.selectors)
        if body.scope == "occurrence":
            rows = db.execute(
                """SELECT o.revision_id FROM occurrences o JOIN revisions r ON o.revision_id=r.id JOIN models m ON m.id=r.model_id
                WHERE m.project_id=%s AND o.id=ANY(%s)""",
                (project, selectors),
            ).fetchall()
            if len(rows) != 2:
                raise HTTPException(404, "Occurrence unavailable")
            if rows[0] != rows[1]:
                raise HTTPException(409, "Select one revision")
        elif body.scope in ("model", "class"):
            table = "models" if body.scope == "model" else "component_classes"
            for oid in selectors:
                require(
                    db.execute(
                        f"SELECT 1 FROM {table} WHERE project_id=%s AND id=%s",
                        (project, oid),
                    ).fetchone()
                )
        row = db.execute(
            "INSERT INTO engineering_rules(project_id,scope,selectors) VALUES(%s,%s,%s) ON CONFLICT DO NOTHING RETURNING id",
            (project, body.scope, selectors),
        ).fetchone()
        if not row:
            raise HTTPException(409, "Selector already defined. Append a version")
        return append(db, actor, project, row["id"], body)


@router.post("/{rule}/versions", response_model=Policy, status_code=201)
def update(request: Request, project: UUID, rule: UUID, body: Edit):
    with transaction(request) as (db, actor):
        membership(db, actor, project, ADMIN, exclusive=True)
        prior = require(
            db.execute(
                READ + " AND r.id=%s ORDER BY v.version DESC LIMIT 1", (project, rule)
            ).fetchone()
        )
        if prior["id"] != body.previous:
            raise HTTPException(409, "Stale policy version")
        return append(db, actor, project, rule, body)
