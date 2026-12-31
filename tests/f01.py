"""Windows local verification only. Fresh loopback PG16, never the user's database."""

import contextlib
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import uvicorn

ROOT = Path(__file__).resolve().parents[1]
os.chdir(ROOT)
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault(
    "MECHDEX_CHROMIUM", r"C:\Program Files\Google\Chrome\Application\chrome.exe"
)
os.environ["PYTHONIOENCODING"] = "utf-8"
import store
from app import create_app
from psycopg import connect


def port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@contextlib.contextmanager
def server(api, p):
    s = uvicorn.Server(
        uvicorn.Config(
            api,
            host="127.0.0.1",
            port=p,
            proxy_headers=False,
            log_level="critical",
            access_log=False,
        )
    )
    t = threading.Thread(target=s.run, daemon=True)
    t.start()
    try:
        for _ in range(200):
            if s.started:
                break
            time.sleep(0.1)
        assert s.started
        yield
    finally:
        s.should_exit = True
        t.join(10)
        assert not t.is_alive()


@contextlib.contextmanager
def cluster():
    pg = ROOT / ".venv/pg16/bin"
    with tempfile.TemporaryDirectory(prefix="mdxf01-") as folder:
        d = Path(folder)
        p = port()
        pw = secrets.token_urlsafe(30)
        (d / "pw").write_text(pw + "\n")

        def tool(cmd, *args):
            r = subprocess.run(
                [pg / (cmd + ".exe"), *args],
                check=False,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            assert r.returncode == 0, (cmd, r.returncode)

        tool(
            "initdb",
            "-D",
            d / "data",
            "-U",
            "f01",
            "-A",
            "scram-sha-256",
            "--pwfile",
            d / "pw",
            "-E",
            "UTF8",
            "--locale=C",
        )
        (d / "pw").unlink()

        def control(action):
            tool(
                "pg_ctl",
                "-D",
                d / "data",
                "-l",
                d / "pg.log",
                "-o",
                f"-h 127.0.0.1 -p {p}",
                action,
                "-w",
            )

        control("start")
        try:

            def url(name):
                return f"host=127.0.0.1 port={p} user=f01 password={pw} dbname={name}"

            with connect(url("postgres"), autocommit=True) as db:
                assert (
                    Path(db.execute("show data_directory").fetchone()[0]).resolve()
                    == (d / "data").resolve()
                )
                assert db.info.server_version // 10000 == 16
                db.execute("CREATE DATABASE f01_demo")
                db.execute("CREATE DATABASE f01_test")
                print(
                    "Fresh PG",
                    db.info.server_version,
                    "verified private directory, isolated f01_demo and f01_test",
                    flush=True,
                )
            yield url, control, d
        finally:
            control("stop")


def demo():
    import demo as module

    with cluster() as (url, control, d):
        target = url("f01_demo")
        env = dict(
            os.environ,
            MECHDEX_TEST_URL=target,
            MECHDEX_TEST_BASE="http://127.0.0.1:" + str(port()),
        )
        env.pop("MECHDEX_SCREENSHOTS", None)
        for op in ["write", "read"]:
            if op == "read":
                control("restart")
            result = subprocess.run(
                [sys.executable, "tests/persistence.py", op, d / "state"],
                env=env,
                check=False,
                capture_output=True,
                encoding="utf8",
                errors="replace",
            )
            for line in result.stdout.splitlines():
                if line.startswith(("PASS", "Overlap")):
                    print(line, flush=True)
            assert result.returncode == 0, op
        print(
            "PASS private restart 65 to 110, 35 deficit, 10 spare, +45 and source bytes",
            flush=True,
        )
        module.STATIC = Path(sys.argv[2]).resolve()
        assert (module.STATIC / "index.html").is_file()
        with server(
            create_app("demo", target), int(env["MECHDEX_TEST_BASE"].split(":")[-1])
        ):
            result = subprocess.run(
                [sys.executable, "tests/browser.py"],
                env=env,
                check=False,
                capture_output=True,
                encoding="utf8",
                errors="replace",
            )
            for line in result.stdout.splitlines():
                if line.startswith("PASS"):
                    print(line, flush=True)
            if result.returncode:
                print(
                    [
                        l.strip()
                        for l in result.stderr.splitlines()
                        if 'browser.py", line' in l
                    ][-3:]
                )
                raise AssertionError("demo browser failed")


if __name__ == "__main__" and sys.argv[1] == "demo":
    demo()

from uuid import uuid4

import access
import httpx
from playwright.sync_api import expect, sync_playwright


def seed(target, base):
    users = []
    for _ in range(3):
        creds = {
            "username": "test_" + uuid4().hex,
            "password": secrets.token_urlsafe(24),
        }
        with store.connect(target, mode="protected") as db:
            uid = access.provision(db, access.Credentials(**creds))
        users.append((str(uid), creds))

    def call(c, method, path, **kw):
        r = c.request(method, "/api" + path, **kw)
        assert r.is_success, (method, r.status_code, path.split("/")[1])
        return r.json()

    with (
        httpx.Client(base_url=base, timeout=120, trust_env=False) as a,
        httpx.Client(base_url=base, timeout=120, trust_env=False) as b,
    ):
        for c, (_, creds) in zip([a, b], users):
            c.headers["X-CSRF-Token"] = "login"
            c.headers["X-CSRF-Token"] = call(c, "POST", "/login", json=creds)["csrf"]

        def project(c, name):
            return call(c, "POST", "/projects", json={"name": name, "minimum": 100})[
                "id"
            ]

        A = project(a, "Alpine")
        B = project(b, "Bridge")
        C = project(b, "Confidential")
        D = project(b, "Delta")
        for pid, role in [(B, "viewer"), (D, "engineer")]:
            call(
                b, "PUT", f"/projects/{pid}/members/" + users[0][0], json={"role": role}
            )
        call(
            a, "PUT", f"/projects/{A}/members/" + users[1][0], json={"role": "reviewer"}
        )
        model = call(a, "POST", f"/projects/{A}/models", json={"name": "Housing"})["id"]
        name = "gap_65.step"
        rev = call(
            a,
            "POST",
            "/revisions",
            data={"project_id": A, "model_id": model, "minimum": 100},
            files={"file": (name, (ROOT / "backend/samples" / name).read_bytes())},
        )
        key = rev["id"]
        bundle = call(a, "GET", f"/projects/{A}/revisions/{key}/validation")["latest"]
        call(
            a,
            "POST",
            f"/projects/{A}/rules",
            json={
                "scope": "model",
                "selectors": [model],
                "source_value": 60,
                "unit": "mm",
                "reference": "Fixture",
            },
        )
        route = "/revisions/" + key
        config = call(a, "GET", route + "/configuration")["configuration"]
        changed = call(a, "POST", route + "/runs", json={"configuration": config})
        assert (
            changed["run_id"] != rev["run_id"]
            and changed["pairs"][0]["status"] == "clear"
        )
    return users, A, B, C, D, model, rev, bundle, changed


@contextlib.contextmanager
def vite(api, build, preview=True):
    p = port()
    base = f"http://127.0.0.1:{p}"
    cmd = ["node", "node_modules/vite/bin/vite.js"]
    if preview:
        cmd += ["preview", "--outDir", str(build)]
    proc = subprocess.Popen(
        cmd + ["--config", "vite.protected.ts", "--port", str(p)],
        cwd=ROOT / "frontend",
        env=dict(os.environ, MECHDEX_API_PORT=str(api)),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        with httpx.Client(trust_env=False) as c:
            for _ in range(100):
                assert proc.poll() is None, "Vite failed"
                try:
                    if c.get(base).status_code == 200:
                        break
                except httpx.ConnectError:
                    time.sleep(0.15)
            assert c.get(base + "/api/me").status_code == 401
            assert c.get(base + "/api/unknown").status_code == 404
        yield base
    finally:
        proc.terminate()
        proc.wait(10)


def checks(page, base, fixture, target):
    users, A, B, C, D, model, r, bundle, other = fixture
    key = r["id"]
    root = "#/projects/"
    revision = root + A + "/models/" + model + "/revisions/" + key
    finding = (
        revision
        + "/runs/"
        + r["run_id"]
        + "/findings/"
        + r["pairs"][0]["id"]
        + "?bundle="
        + bundle
    )
    page.set_default_timeout(18000)
    expect.set_options(timeout=18000)

    def show(text, q=page):
        try:
            expect(q.get_by_text(text, exact=False).first).to_be_visible()
        except AssertionError:
            print(
                "Visibility failure:",
                text if len(text) < 32 else "resource",
                "server session status",
                status(),
                flush=True,
            )
            raise

    def absent(text, q=page):
        expect(q.locator("body")).not_to_contain_text(text)

    def goto(path):
        page.goto(base + "/" + path)

    def auth(i=0, bad=False):
        u = users[i][1]
        page.get_by_label("Username").fill(u["username"])
        page.get_by_label("Password", exact=True).fill(
            secrets.token_urlsafe(20) if bad else u["password"]
        )
        if bad:
            page.evaluate(
                "()=>{let f=document.querySelector('form');f.requestSubmit();f.requestSubmit()}"
            )
        else:
            page.keyboard.press("Enter")

    def signout():
        page.get_by_role("button", name="Sign out", exact=True).click()

    def status():
        return page.request.get(base + "/api/me").status

    def narrow():
        page.set_viewport_size({"width": 390, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        page.set_viewport_size({"width": 1366, "height": 768})

    def role(name):
        expect(page.locator("nav b")).to_have_text(name)

    errors = []
    logins = []
    targets = []
    logout_codes = []
    page.on(
        "response",
        lambda r: (
            logout_codes.append(r.status) if r.url.endswith("/api/logout") else None
        ),
    )
    page.on("pageerror", lambda e: errors.append(type(e).__name__))
    page.on("request", lambda req: targets.append(req.url))
    page.on(
        "request",
        lambda req: logins.append(1) if req.url.endswith("/api/login") else None,
    )
    goto(finding)
    show("Sign in")
    absent("Alpine")
    narrow()
    page.keyboard.press("Tab")
    expect(page.locator(".skip")).to_be_focused()
    page.keyboard.press("Enter")
    expect(page.locator("main")).to_be_focused()
    page.keyboard.press("Tab")
    expect(page.get_by_label("Username")).to_be_focused()
    auth(bad=True)
    show("Check your username")
    assert len(logins) == 1
    auth()
    show("Finding " + r["pairs"][0]["id"])
    role("owner")
    narrow()
    assert len(logins) == 2 and status() == 200
    print(
        "01 02 10 PASS signed out direct link, bad double submit once, keyboard login, skip, focus, 390 and 1366, authorized return"
    )
    page.reload()
    show("Finding " + r["pairs"][0]["id"])
    show(bundle)
    page.evaluate(
        "window.dispatchEvent(new PageTransitionEvent('pagehide',{persisted:true}))"
    )
    absent("Housing")
    with page.expect_response("**/api/me") as restored:
        page.evaluate(
            "window.dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true}))"
        )
    assert restored.value.status == 200
    show("Finding " + r["pairs"][0]["id"])
    print("PASS synthetic persisted page events clear and recheck through real /api/me")
    goto(revision)
    show("Choose an evaluation")
    assert page.locator(".item").count() == 2
    page.go_back()
    show("Finding " + r["pairs"][0]["id"])
    page.go_forward()
    show("Choose an evaluation")
    goto(finding.replace(A, B))
    show("Resource unavailable")
    absent("Housing")
    goto(finding.replace(r["run_id"], other["run_id"]))
    show("Resource unavailable")
    goto(revision + "/runs/" + other["run_id"] + "/findings/" + other["pairs"][0]["id"])
    show("clear")
    print(
        "03 PASS two runs, Back/Forward, reload, bundle parent mismatch denied, exact reevaluation"
    )
    assert page.request.post(base + "/api/logout").status == 403 and status() == 200
    download = page.request.get(base + "/api/revisions/" + key + "/source")
    assert (
        download.status == 200
        and download.body() == (ROOT / "backend/samples/gap_65.step").read_bytes()
    )
    print("04 missing CSRF 403 then 200, real source route")
    goto(root + C)
    show("Resource unavailable")
    absent("Confidential")
    assert status() == 200
    goto(root + D)
    role("engineer")
    show("Create your first model")
    goto(root + B)
    role("viewer")
    show("No models")
    absent("Confidential")
    goto(root + B + "/models/" + str(uuid4()))
    show("Resource unavailable")
    goto("#/projects/bad")
    show("Invalid link")
    print("06 09 PASS owner, engineer, viewer, forbidden, missing and malformed links")
    held = []
    pattern = "**/api/projects/" + A + "/models"

    def delay(route):
        response = route.fetch()
        assert response.status == 200
        held.append((route, response))

    def waitheld():
        for _ in range(150):
            if held:
                return
            page.wait_for_timeout(100)
        raise AssertionError("delayed request missing")

    def release():
        route, res = held.pop()
        route.fulfill(response=res)
        page.wait_for_timeout(200)

    page.route(pattern, delay)
    goto(root + A)
    waitheld()
    show("Loading workspace")
    page.locator("select").select_option(B)
    show("No models yet")
    role("viewer")
    release()
    absent("Housing")
    role("viewer")
    goto(root + A)
    waitheld()
    signout()
    show("Sign in")
    assert status() == 401
    auth(1)
    show("Select a project")
    release()
    absent("Housing")
    expect(page.locator(".item").filter(has_text="Confidential")).to_be_visible()
    page.unroute(pattern)
    goto(root + A)
    role("reviewer")
    show("Housing")
    assert page.request.get(base + "/api/revisions/" + key + "/source").status == 403

    def unauthorized(route):
        response = route.fetch(headers={"cookie": ""})
        assert response.status == 401
        held.append((route, response))

    page.route(pattern, unauthorized)
    page.reload()
    waitheld()
    signout()
    show("Sign in")
    auth()
    show("Select a project")
    release()
    absent("Confidential")
    assert status() == 200
    page.unroute(pattern)
    print(
        "04 07 PASS logout 204 confirmed by 401. Delayed actual 200 after switch and account change, delayed real 401 discarded, reviewer read and source denial"
    )
    goto(root + A)
    show("Housing")
    tab = page.context.new_page()
    tab.goto(base + "/" + root + A)
    show("Housing", tab)
    page.route("**/api/logout", lambda route: route.abort())
    signout()
    show("Workspace locked")
    show("Workspace locked", tab)
    absent("Housing", tab)
    page.reload()
    show("Workspace locked")
    assert status() == 200
    page.unroute("**/api/logout")
    page.get_by_text("Retry sign out").click()
    show("Sign in")
    show("Sign in", tab)
    assert status() == 401
    page.go_back()
    show("Sign in")
    absent("Housing")
    goto("#/%252f%252fevil.invalid")
    auth(2)
    show("No projects yet")
    assert page.url == base + "/#/projects"
    show("No projects yet", tab)
    absent("Alpine", tab)
    tab.close()
    print(
        "01 08 09 PASS blocked logout, persistent lock, retry, Back, tab invalidation, empty new account and encoded redirect rejected"
    )
    for column in ["expires", "revoked"]:
        with store.connect(target, mode="protected") as db:
            db.execute(
                f"UPDATE sessions SET {column}=now() WHERE user_id=%s", (users[2][0],)
            )
        goto(root + C)
        show("Session expired")
        absent("Alpine")
        goto("#/projects")
        auth(2)
        show("No projects yet")
    page.route("**/api/me", lambda route: route.abort())
    page.reload()
    show("Connection unavailable")
    absent("No projects yet")
    page.unroute("**/api/me")
    page.get_by_text("Retry").click()
    show("No projects yet")
    page.context.set_offline(True)
    show("Connection unavailable")
    page.context.set_offline(False)
    page.get_by_text("Retry").click()
    show("No projects yet")
    signout()
    show("Sign in")
    assert status() == 401
    assert 204 in logout_codes and status() == 401
    assert not errors, errors
    assert all(u.startswith(base + "/") for u in targets)
    assert page.evaluate(
        "Object.keys(localStorage).join()==='mechdex.session-change' && sessionStorage.length===0 && !document.cookie.includes('mdx_session')"
    )
    print(
        "05 11 PASS expired, revoked, interrupted restoration, offline, retry, clean logout, origin isolation, HttpOnly, storage and API routing"
    )


def live():
    build = Path(sys.argv[2]).resolve()
    assert (build / "index.html").is_file()
    with cluster() as (url, _, __):
        target = url("f01_test")
        p = port()
        with server(create_app("protected", target), p):
            fixture = seed(target, f"http://127.0.0.1:{p}")
            print(
                "Seeded synthetic access.provision identities, 4 roles, 2 evaluations",
                flush=True,
            )
            with sync_playwright() as pw:
                browser = pw.chromium.launch(
                    executable_path=os.environ["MECHDEX_CHROMIUM"]
                )
                print("Chrome", browser.version)
                with vite(p, build, False) as dev:
                    page = browser.new_page()
                    page.goto(dev)
                    expect(page.get_by_label("Username")).to_be_visible(timeout=30000)
                    page.close()
                    print("PASS development origin and /api/me 401")
                with vite(p, build) as base:
                    page = browser.new_context(
                        viewport={"width": 1366, "height": 768}
                    ).new_page()
                    checks(page, base, fixture, target)
                browser.close()
    print("PASS compiled protected browser")


if __name__ == "__main__" and sys.argv[1] == "protected":
    try:
        live()
    except Exception as e:  # noqa: BLE001 - restrict diagnostics to frame numbers to prevent credential disclosure
        import traceback

        print(
            "FAIL",
            type(e).__name__,
            [
                (x.name, x.lineno)
                for x in traceback.extract_tb(e.__traceback__)
                if x.filename == __file__
            ],
            flush=True,
        )
        sys.exit(1)
