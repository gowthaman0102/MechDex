"""Account provisioning, opaque sessions and project authorization."""

import hashlib
import secrets
from contextlib import contextmanager
from typing import Literal
from uuid import UUID

from argon2 import PasswordHasher, Type
from argon2.exceptions import VerificationError
from fastapi import Header, HTTPException, Request, Response, Security
from fastapi.security import APIKeyCookie
from pydantic import Field, SecretStr

import store
from contracts import Wire

COOKIE = "mdx_session"
cookie = APIKeyCookie(name=COOKIE, auto_error=False)
hasher = PasswordHasher(type=Type.ID)
dummy = hasher.hash(secrets.token_urlsafe(32))
Role = Literal["owner", "engineer", "reviewer", "viewer"]
WRITE = ("owner", "engineer")
EXPORT = (*WRITE, "reviewer")
ADMIN = ("owner",)


class Credentials(Wire):
    username: str = Field(pattern=r"^[a-z0-9_.-]{3,64}$")
    password: SecretStr = Field(min_length=15, max_length=256)


class Identity(Wire):
    id: UUID
    username: str
    csrf: str


def audit(db, actor, action, project=None, subject=None, role=None, minimum=None):
    db.execute(
        "INSERT INTO audit_events(actor,action,project_id,subject,role,minimum_mm) VALUES(%s,%s,%s,%s,%s,%s)",
        (actor, action, project, subject, role, minimum),
    )


def provision(db, credentials):
    h = hasher.hash(credentials.password.get_secret_value())
    uid = db.execute(
        "INSERT INTO users(username,password_hash) VALUES(%s,%s) RETURNING id",
        (credentials.username, h),
    ).fetchone()["id"]
    audit(db, None, "operator.create_user", subject=uid)
    return uid


def assign_owner(db, project, uid):
    if not db.execute(
        "SELECT id FROM projects WHERE id=%s FOR UPDATE", (project,)
    ).fetchone():
        raise ValueError("Unknown project")
    if db.execute(
        "SELECT 1 FROM project_members WHERE project_id=%s", (project,)
    ).fetchone():
        raise ValueError("Already assigned")
    db.execute("INSERT INTO project_members VALUES(%s,%s,'owner')", (project, uid))
    audit(db, None, "operator.assign_owner", project, uid, "owner")


def digest(token):
    return hashlib.sha256(token.encode()).digest()


def csrf(token):
    return hashlib.sha256(b"csrf:" + token.encode()).hexdigest()


def revoke(db, token):
    if token:
        db.execute(
            "UPDATE sessions SET revoked=clock_timestamp() WHERE digest=%s AND revoked IS NULL",
            (digest(token),),
        )


def login(
    request: Request,
    response: Response,
    credentials: Credentials,
    x_csrf_token: str | None = Header(
        None,
        description="Send login on sign-in. Use the session CSRF value for subsequent writes.",
    ),
):
    if x_csrf_token != "login":
        raise HTTPException(403, "Login header required")
    with store.connect(request.app.state.url, mode="protected") as db:
        user = db.execute(
            "SELECT * FROM users WHERE username=%s", (credentials.username,)
        ).fetchone()
        try:
            hasher.verify(
                user["password_hash"] if user else dummy,
                credentials.password.get_secret_value(),
            )
        except VerificationError:
            raise HTTPException(401, "Invalid credentials")
        if not user:
            raise HTTPException(401, "Invalid credentials")
        revoke(db, request.cookies.get(COOKIE))
        token = secrets.token_urlsafe(32)
        db.execute(
            "INSERT INTO sessions(digest,user_id,created,expires) VALUES(%s,%s,statement_timestamp(),statement_timestamp()+interval '8 hours')",
            (digest(token), user["id"]),
        )
        audit(db, user["id"], "login")
        response.set_cookie(
            COOKIE,
            token,
            max_age=28800,
            httponly=True,
            secure=request.url.scheme == "https",
            samesite="strict",
            path="/",
        )
        return Identity(id=user["id"], username=user["username"], csrf=csrf(token))


def lookup(db, token, lock=False):
    row = db.execute(
        """SELECT u.id,u.username FROM sessions s JOIN users u ON u.id=s.user_id
       WHERE s.digest=%s AND s.revoked IS NULL AND s.expires>clock_timestamp()"""
        + (" FOR SHARE OF s" if lock else ""),
        (digest(token),),
    ).fetchone()
    if not row:
        raise HTTPException(401, "Login required")
    return row


def authenticated(
    request: Request,
    token: str | None = Security(cookie),
    x_csrf_token: str | None = Header(
        None,
        description="Send login on sign-in. Use the session CSRF value for subsequent writes.",
    ),
):
    if not token:
        raise HTTPException(401, "Login required")
    with store.connect(request.app.state.url, mode="protected") as db:
        user = lookup(db, token)
    if request.method not in ("GET", "HEAD", "OPTIONS") and not secrets.compare_digest(
        (x_csrf_token or "").encode(), csrf(token).encode()
    ):
        raise HTTPException(403, "Invalid CSRF token")
    request.state.user = Identity(**user, csrf=csrf(token))


@contextmanager
def transaction(request):
    with store.connect(request.app.state.url, mode="protected") as db:
        user = lookup(db, request.cookies[COOKIE], True)
        yield db, user["id"]


def membership(db, actor, project, roles=None, *, exclusive=False):
    # Serialize owner edits, including concurrent last-owner demotions.
    lock = " FOR UPDATE OF p" if exclusive else " FOR SHARE OF p"
    if not db.execute(
        "SELECT 1 FROM projects p WHERE id=%s" + lock, (project,)
    ).fetchone():
        raise HTTPException(404, "Record not found")
    row = db.execute(
        "SELECT role FROM project_members WHERE project_id=%s AND user_id=%s FOR SHARE",
        (project, actor),
    ).fetchone()
    if not row:
        raise HTTPException(404, "Record not found")
    if roles and row["role"] not in roles:
        raise HTTPException(403, "Insufficient project role")
    return row["role"]
