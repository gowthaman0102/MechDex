"""Project membership, configuration and model identities."""

from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from pydantic import Field, field_validator

from access import ADMIN, WRITE, Role, audit, membership, transaction
from contracts import Wire

router = APIRouter(prefix="/api/projects")


class Name(Wire):
    name: str = Field(min_length=1, max_length=80)

    @field_validator("name")
    @classmethod
    def validate_name(cls, v):
        if not v.strip() or not v.isprintable():
            raise ValueError("Enter a printable name")
        return v.strip()


class Minimum(Wire):
    minimum: float = Field(ge=0, le=10000)


class NewProject(Name, Minimum):
    pass


class Project(Name):
    id: UUID
    minimum: float | None
    role: Role


class Model(Name):
    id: UUID
    project_id: UUID


class Grant(Wire):
    role: Role


class Member(Grant):
    user_id: UUID


@router.get("", response_model=list[Project])
def projects(request: Request):
    with transaction(request) as (db, actor):
        return db.execute(
            """SELECT p.id,p.name,p.minimum_mm AS minimum,m.role
         FROM projects p JOIN project_members m ON m.project_id=p.id
         WHERE m.user_id=%s ORDER BY p.name""",
            (actor,),
        ).fetchall()


@router.post("", response_model=Project, status_code=201)
def create_project(request: Request, body: NewProject):
    with transaction(request) as (db, actor):
        row = db.execute(
            """INSERT INTO projects(name,minimum_mm) VALUES(%s,%s)
            RETURNING id""",
            (body.name, body.minimum),
        ).fetchone()
        db.execute(
            "INSERT INTO project_members VALUES (%s,%s,'owner')", (row["id"], actor)
        )
        from policies import default

        default(db, actor, row["id"], body.minimum)
        audit(db, actor, "project.create", row["id"], actor, "owner", body.minimum)
        return Project(**body.model_dump(), id=row["id"], role="owner")


@router.patch("/{project}", response_model=Project)
def configure(request: Request, project: UUID, body: Minimum):
    with transaction(request) as (db, actor):
        membership(db, actor, project, ADMIN, exclusive=True)
        row = db.execute(
            "UPDATE projects SET minimum_mm=%s WHERE id=%s RETURNING id,name,minimum_mm AS minimum",
            (body.minimum, project),
        ).fetchone()
        from policies import default

        default(db, actor, project, body.minimum)
        audit(db, actor, "project.configure", project, minimum=body.minimum)
        return Project(**row, role="owner")


@router.get("/{project}/members", response_model=list[Member])
def members(request: Request, project: UUID):
    with transaction(request) as (db, actor):
        membership(db, actor, project, ADMIN)
        return db.execute(
            "SELECT user_id,role FROM project_members WHERE project_id=%s ORDER BY user_id",
            (project,),
        ).fetchall()


def change(request, project, uid, role):
    with transaction(request) as (db, actor):
        membership(db, actor, project, ADMIN, exclusive=True)
        if (
            role != "owner"
            and not db.execute(
                "SELECT 1 FROM project_members WHERE project_id=%s AND role='owner' AND user_id<>%s",
                (project, uid),
            ).fetchone()
        ):
            raise HTTPException(409, "Keep at least one owner")
        if role:
            if not db.execute("SELECT 1 FROM users WHERE id=%s", (uid,)).fetchone():
                raise HTTPException(404, "Unknown user")
            db.execute(
                """INSERT INTO project_members VALUES (%s,%s,%s)
            ON CONFLICT(project_id,user_id) DO UPDATE SET role=excluded.role""",
                (project, uid, role),
            )
        elif not db.execute(
            "DELETE FROM project_members WHERE project_id=%s AND user_id=%s",
            (project, uid),
        ).rowcount:
            raise HTTPException(404, "Unknown member")
        audit(db, actor, "member.set" if role else "member.remove", project, uid, role)


@router.put("/{project}/members/{uid}", response_model=Member)
def grant(request: Request, project: UUID, uid: UUID, body: Grant):
    change(request, project, uid, body.role)
    return Member(user_id=uid, role=body.role)


@router.delete("/{project}/members/{uid}", status_code=204)
def remove(request: Request, project: UUID, uid: UUID):
    change(request, project, uid, None)


@router.get("/{project}/models", response_model=list[Model])
def models(request: Request, project: UUID):
    with transaction(request) as (db, actor):
        membership(db, actor, project)
        return db.execute(
            "SELECT * FROM models WHERE project_id=%s ORDER BY name", (project,)
        ).fetchall()


@router.post("/{project}/models", response_model=Model, status_code=201)
def new_model(request: Request, project: UUID, body: Name):
    with transaction(request) as (db, actor):
        membership(db, actor, project, WRITE)
        row = db.execute(
            """INSERT INTO models(project_id,name) VALUES(%s,%s)
            ON CONFLICT DO NOTHING RETURNING *""",
            (project, body.name),
        ).fetchone()
        if not row:
            raise HTTPException(409, "Model already exists")
        audit(db, actor, "model.create", project, row["id"])
        return row
