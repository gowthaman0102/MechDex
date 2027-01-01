"""MechDex API. Explicit demo deployment uses an independent database."""

import logging
import os
import re
from contextlib import asynccontextmanager
from ipaddress import ip_address
from uuid import uuid4

import access
import ai_service
import alternatives
import bom
import bundles
import cad
import components
import dashboard
import demo
import drawings
import paths
import policies
import projects
import reports
import reviews
import revisions
import store
from contracts import Wire
from fastapi import APIRouter, Depends, FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware


class Error(Wire):
    detail: str


def loopback(request):
    try:
        return request.client and ip_address(request.client.host).is_loopback
    except ValueError:
        return False


def create_app(mode="protected", url=None):
    if mode not in ("protected", "demo"):
        raise RuntimeError("Invalid MECHDEX_MODE")
    local = mode == "demo"

    @asynccontextmanager
    async def startup(app):
        if url:
            store.migrate(url, mode)
        elif not local:
            raise RuntimeError("Protected mode requires DATABASE_URL")
        yield

    api = FastAPI(
        title="MechDex demo" if local else "MechDex",
        lifespan=startup,
        responses={
            code: {"model": Error} for code in (401, 403, 404, 408, 409, 413, 422, 503)
        },
    )
    api.state.url = url
    hosts = ["localhost", "127.0.0.1"]
    if not local and os.getenv("MECHDEX_HOST"):
        hosts.append(os.environ["MECHDEX_HOST"])
    api.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)

    req_id_pattern = re.compile(r"^[A-Za-z0-9_-]{8,64}$")

    @api.middleware("http")
    async def boundary(request, call_next):
        incoming_id = request.headers.get("x-request-id", "")
        request_id = (
            incoming_id if req_id_pattern.fullmatch(incoming_id) else uuid4().hex
        )
        request.state.request_id = request_id
        rid_token = cad.request_id_var.set(request_id)
        try:
            if (local or request.url.scheme != "https") and (
                not loopback(request)
                or request.url.hostname not in ("localhost", "127.0.0.1")
            ):
                return JSONResponse(
                    {"detail": "Loopback or HTTPS required"},
                    403,
                    headers={"X-Request-ID": request_id},
                )
            origin = request.headers.get("origin")
            if (
                request.method not in ("GET", "HEAD", "OPTIONS")
                and origin is not None
                and origin != str(request.base_url).rstrip("/")
            ):
                return JSONResponse(
                    {"detail": "Invalid origin"},
                    403,
                    headers={"X-Request-ID": request_id},
                )
            response = await call_next(request)
            response.headers.setdefault("Cache-Control", "no-store")
            response.headers["X-Request-ID"] = request_id
            return response
        finally:
            cad.request_id_var.reset(rid_token)

    @api.exception_handler(store.psycopg.Error)
    async def storage_error(request, exc):
        req_id = getattr(request.state, "request_id", "-")
        logging.getLogger(__name__).error(
            "PostgreSQL failure %s req=%s", type(exc).__name__, req_id
        )
        return JSONResponse(
            {"detail": "Storage unavailable"},
            503,
            headers={"X-Request-ID": req_id},
        )

    @api.exception_handler(LookupError)
    async def missing(request, exc):
        return JSONResponse({"detail": "Record not found"}, 404)

    @api.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        # Never reflect passwords, cookies or file contents.
        detail = "Invalid request fields"
        if request.url.path.startswith("/api/projects/") or request.url.path.endswith(
            "/runs"
        ):
            error = exc.errors()[0]
            fields = {
                "scope",
                "selectors",
                "travel",
                "direction",
                "rotation",
                "origin",
                "size",
                "length",
                "radius",
                "frame",
                "trajectory",
                "envelope",
                "kind",
                "interfaces",
                "unit",
                "source_value",
                "tolerance_mm",
                "reference",
                "previous",
                "configuration",
                "reason",
                "source",
                "class_id",
                "target_id",
                "target_revision",
                "supersedes",
                "state",
            }
            field = next((part for part in error["loc"] if part in fields), None)
            if field:
                detail = f"Invalid {field}: {error['type']}"
            elif error["type"] == "value_error":
                detail = error["msg"]
        return JSONResponse({"detail": detail}, 422)

    if local:
        demo.install(api, url)
        return api

    api.post("/api/login", response_model=access.Identity)(access.login)
    secured = APIRouter(dependencies=[Depends(access.authenticated)])

    @secured.get("/api/me", response_model=access.Identity)
    def current(request: Request):
        return request.state.user

    @secured.post("/api/logout", status_code=204)
    def logout(request: Request, response: Response):
        with store.connect(url, mode="protected") as db:
            access.revoke(db, request.cookies[access.COOKIE])
            access.audit(db, request.state.user.id, "logout")
        response.delete_cookie(
            access.COOKIE,
            path="/",
            secure=request.url.scheme == "https",
            httponly=True,
            samesite="strict",
        )

    secured.include_router(projects.router)
    secured.include_router(components.router)
    for module in (bundles, reports, reviews, dashboard):
        secured.include_router(module.router)
    secured.include_router(paths.router)
    secured.include_router(policies.router)
    secured.include_router(revisions.router)
    secured.include_router(drawings.router)
    secured.include_router(bom.router)
    secured.include_router(alternatives.router)
    secured.include_router(ai_service.router)
    api.include_router(secured)
    return api


mode = os.getenv("MECHDEX_MODE", "protected")
app = create_app(
    mode, os.getenv("MECHDEX_DEMO_URL" if mode == "demo" else "DATABASE_URL")
)
