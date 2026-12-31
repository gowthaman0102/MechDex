"""Supplement to tests/f02.py. Real HTTP in a newly created F01 harness cluster."""

import os
import sys
import traceback
from pathlib import Path
from uuid import uuid4

import cadquery as cq
from f01 import (
    ROOT,
    cluster,
    create_app,
    expect,
    port,
    seed,
    server,
    sync_playwright,
    vite,
)
from test_identity import fixture


def exercise(browser, base, target, d):
    users, P, B, _, _, _model, _r, _initial, _changed = seed(target, base)
    page = browser.new_page(viewport={"width": 1366, "height": 768})
    expect.set_options(timeout=60000)
    page.set_default_timeout(60000)
    page.goto(base)
    page.get_by_label("Username").fill(users[0][1]["username"])
    page.get_by_label("Password", exact=True).fill(users[0][1]["password"])
    page.keyboard.press("Enter")
    expect(page.locator(".work")).to_be_visible()
    reviewer = browser.new_page()
    reviewer.goto(base)
    reviewer.get_by_label("Username").fill(users[1][1]["username"])
    reviewer.get_by_label("Password", exact=True).fill(users[1][1]["password"])
    reviewer.keyboard.press("Enter")
    expect(reviewer.locator(".work")).to_be_visible()

    def get(path, q=page):
        reply = q.request.get(base + "/api" + path)
        assert reply.status == 200, (reply.status, path)
        return reply.json()

    def post(path, body, code=200, q=page, multipart=False):
        data = {"multipart" if multipart else "data": body}
        reply = q.request.post(
            base + "/api" + path,
            headers={"X-CSRF-Token": get("/me", q)["csrf"]},
            timeout=160000,
            **data,
        )
        assert reply.status == code, (path, code, reply.status)
        return reply.json()

    root = "/projects/" + P

    def go(route):
        page.goto(base + "/?x=" + uuid4().hex + "#" + route)
        expect(page.locator(".work")).to_be_visible()

    def show(text):
        expect(page.locator("body")).to_contain_text(text)

    def measure(k):
        url = root + "/revisions/" + k + "/validation"
        return post(
            url,
            {"configuration": get(url)["configuration"], "request_key": str(uuid4())},
        )

    def part(k):
        return get(root + "/revisions/" + k + "/occurrences")

    def model_id(name):
        return post(root + "/models", {"name": name}, 201)["id"]

    m = model_id("Nested")
    name = d / "named.step"
    fixture(name)

    def upload(model, file, request, parent=None, code=200):
        fields = {
            "project_id": P,
            "model_id": model,
            "minimum": "100",
            "request_key": request,
            "file": {
                "name": file.name,
                "mimeType": "application/octet-stream",
                "buffer": file.read_bytes(),
            },
        }
        if parent:
            fields["parent"] = parent
        return post("/revisions", fields, code, multipart=True)

    def sample(num):
        return ROOT / "backend/samples" / f"gap_{num}.step"

    for filename, size, expected in [
        ("invalid.pdf", 1, 422),
        ("too-big.step", 5000001, 413),
        ("empty.stp", 0, 422),
    ]:
        invalid = d / filename
        invalid.write_bytes(b"x" * size)
        upload(m, invalid, str(uuid4()), code=expected)
    assert not any(
        x["model_id"] == m for x in get("/revisions?project_id=" + P)["items"]
    )
    print(
        "07 PASS server rejected PDF 422, oversized 413 and empty STP 422 with no revisions"
    )
    token = str(uuid4())
    k = upload(m, name, token)["id"]
    assert upload(m, name, str(uuid4()))["id"] == k
    upload(m, sample(65), token, code=409)
    assert len(get("/revisions/" + k + "/runs")) == 1
    print("08 PASS same bytes new key deduplicated, conflicting key 409, 1 run", k)
    rev = root + "/models/" + m + "/revisions/" + k
    go(rev)
    parts = part(k)
    assert len(parts) == 2
    assert parts[0]["id"] != parts[1]["id"]
    for x in parts:
        assert len(x["trace"]["path"]) == 3 and x["volume"] > 0 and x["units"] == "mm"
        show(x["id"])
    show("Fixture")
    page.get_by_label("Find occurrence").fill(parts[0]["id"])
    group = page.locator("section").filter(
        has=page.get_by_role("heading", name="Components", exact=False)
    )
    expect(group.locator("summary")).to_have_count(1)
    group.locator("summary").first.click()
    page.get_by_role("button", name="Inspect occurrence").click()
    show("Volume")
    print(
        "11 PASS named repeated nested UUIDs",
        [(p["id"], p["volume"], p["size"]) for p in parts],
    )
    # Two anonymous solids with identical geometry on each side.
    repeated = d / "repeated.step"

    def anonymous(file, offset):
        cq.Compound.makeCompound(
            [cq.Solid.makeBox(3, 4, 5, (x, 0, 0)) for x in (0, offset)]
        ).exportStep(str(file))

    anonymous(repeated, 20)
    mid = model_id("Doubles")
    a = upload(mid, repeated, str(uuid4()))["id"]
    anonymous(repeated, 30)
    b = upload(mid, repeated, str(uuid4()), a)["id"]
    left = part(a)
    right = part(b)
    u = root + "/revisions/" + a
    edges = u + "/candidates/" + b
    assert all(x["basis"] == "ambiguous signature" for x in get(edges))
    go(root + "/models/" + mid + "/revisions/" + a)
    group.locator("summary").first.click()
    page.get_by_role("button", name="Inspect occurrence").click()
    page.get_by_label("Compare R1 with").select_option(b)
    show("ambiguous signature")

    def propose(i, j, prev=None, code=201):
        return post(
            u + "/events",
            {
                "occurrence_id": left[i]["id"],
                "target_revision": b,
                "target_id": right[j]["id"],
                "reason": "Test mapping",
                "source": "Fixture",
                "supersedes": prev,
            },
            code,
        )

    def resolve(e, action="confirmed", code=200):
        return post(
            u + "/events/" + e["id"] + "/decisions",
            {"state": action, "reason": "Checked"},
            code,
            reviewer,
        )

    first = propose(0, 0)
    confirmed = resolve(first)
    resolve(first, code=409)
    second = propose(1, 0)
    resolve(second, code=409)
    withdrawn = resolve(confirmed, "withdrawn")
    replacement = propose(0, 1, withdrawn["id"])
    resolve(replacement)
    assert len(get(u + "/events")) == 6
    assert [
        (x["before"], x["after"]) for x in get(edges) if x["basis"] == "confirmed"
    ] == [(left[0]["id"], right[1]["id"])]
    print(
        "13 PASS ambiguous repeated parts, competing decision 409, duplicate target 409, withdrawal and supersession preserved six events"
    )
    cls = post(root + "/classes", {"name": "Fastener"}, 201)["id"]
    rule = {
        "source_value": 2,
        "unit": "cm",
        "reference": "Fixture",
        "scope": "class",
        "selectors": [cls, cls],
    }
    policy = post(root + "/rules", rule, 201)
    post(root + "/rules", rule, 409)
    post(root + "/rules", rule, 403, reviewer)
    post(
        root + "/rules",
        rule | {"scope": "occurrence", "selectors": [left[0]["id"]] * 2},
        422,
    )
    post(root + "/rules", rule | {"source_value": 10001}, 422)
    events = [
        post(
            u + "/events",
            {
                "occurrence_id": x["id"],
                "class_id": cls,
                "source": "Fixture",
                "reason": "Class check",
            },
            201,
        )
        for x in left
    ]

    def applied():
        return measure(a)["snapshot"]["static"]["pairs"][0]["evaluation"]["rule"]

    assert applied() is None
    assert measure(a)["snapshot"]["static"]["pairs"][0]["status"] == "incomplete"
    for e in events:
        resolve(e)
    assert applied()["id"] == policy["id"]
    occurrence = post(
        root + "/rules",
        rule | {"scope": "occurrence", "selectors": [x["id"] for x in left]},
        201,
    )
    assert applied()["id"] == occurrence["id"]
    edit = {
        "previous": occurrence["id"],
        "source_value": 1,
        "unit": "in",
        "reference": "Updated fixture",
    }
    versions = root + "/rules/" + occurrence["rule_id"] + "/versions"
    newer = post(versions, edit, 201)
    post(versions, edit, 409)
    assert applied()["minimum_mm"] == 25.4 and newer["version"] == 2
    assert occurrence in get(root + "/rules")
    go(root + "/models/" + mid + "/revisions/" + a)
    version = (
        page.locator("details")
        .filter(has=page.locator("summary").filter(has_text="occurrence"))
        .filter(has_text="Updated fixture")
        .last
    )
    version.locator("summary").first.click()
    version.locator("input[name=value]").fill("2")
    version.locator("input[name=reference]").fill("Browser edit")
    version.get_by_role("button", name="Append version").click()
    show("Version saved")
    latest = next(x for x in get(root + "/rules") if x["reference"] == "Browser edit")
    assert latest["version"] == 3 and latest["minimum_mm"] == 50.8
    print("14 PASS browser creates immutable version 3 with 50.8 mm")

    print(
        "12 14 PASS proposal alone incomplete, confirmation selects class, occurrence takes precedence, unauthorized 403, duplicate 409, invalid 422, 1 in = 25.4 mm v2, stale edit 409"
    )
    # Deliberately omit a service envelope for an incomplete check.
    post(
        u + "/paths",
        {
            "kind": "maintenance",
            "target_id": left[0]["id"],
            "frame": "world",
            "unit": "mm",
            "reference": "Missing envelope",
        },
        201,
    )
    measure(a)
    counts = get(root + "/dashboard?revision=" + a)["counts"]
    assert not counts["complete"] and counts["states"]["incomplete"] == 1
    go(root)
    page.get_by_label("Check scope").select_option(a)
    show("incomplete 1")
    show("Checks with a pass or fail result: " + str(counts["binary_denominator"]))
    print(
        "02 PASS incomplete scope",
        counts["states"],
        "denominator",
        counts["binary_denominator"],
    )
    held = []

    def pause(route):
        held.append((route, route.fetch(timeout=150000)))

    def wait():
        for _ in range(1600):
            if held:
                break
            page.wait_for_timeout(100)
        assert held

    def release():
        route, resp = held.pop()
        assert resp.status == 200
        route.fulfill(response=resp)
        page.wait_for_timeout(200)
        expect(page.locator("h1")).to_have_text("Bridge")

    pattern = "**/api/projects/" + P + "/dashboard"
    page.route(pattern, pause)
    page.goto(base + "/#" + root)
    wait()
    page.locator("nav[aria-label=Workspace] select").select_option(B)
    expect(page.locator("h1")).to_have_text("Bridge")
    release()
    print("16 PASS discarded held dashboard after selection change")
    page.unroute(pattern)
    mid = model_id("Interrupted")
    go(root + "/models/" + mid)
    # Interrupt before the request reaches the API. Require the UI to reconcile.
    page.route("**/api/revisions", lambda route: route.abort(), times=1)
    page.locator("input[type=file]").set_input_files(sample(110))
    page.get_by_role("button", name="Upload STEP").click()
    show("No matching source yet")
    assert not any(
        x["model_id"] == mid for x in get("/revisions?project_id=" + P)["items"]
    )
    print(
        "07 PASS pre-delivery interruption, matching-source check empty, no automatic retry"
    )
    channel = page.context.new_cdp_session(page)
    messages = []
    channel.on(
        "Fetch.requestPaused",
        lambda info: messages.append((info["requestId"], info["responseStatusCode"])),
    )
    channel.send(
        "Fetch.enable",
        {
            "patterns": [
                {"urlPattern": base + "/api/revisions", "requestStage": "Response"}
            ]
        },
    )
    page.get_by_role("button", name="Replay identical upload").click()
    for _ in range(1600):
        if messages:
            break
        page.wait_for_timeout(100)
    assert len(messages) == 1 and messages[0][1] == 200
    page.locator("nav[aria-label=Workspace] select").select_option(B)
    expect(page.locator("h1")).to_have_text("Bridge")
    # A successful generation change aborts the held fetch. Release interception
    # at session level, including when Chrome already discarded the request ID.
    channel.send("Fetch.disable")
    channel.detach()
    page.wait_for_timeout(300)
    expect(page.locator("h1")).to_have_text("Bridge")
    assert (
        len(
            [
                x
                for x in get("/revisions?project_id=" + P)["items"]
                if x["model_id"] == mid
            ]
        )
        == 1
    )
    assert get("/projects/" + B + "/dashboard")["revisions"] == 0
    print(
        "16 PASS late dashboard and real upload response ignored. A persisted once, B empty."
    )


def main():
    with cluster() as (url, _, d), sync_playwright() as pw:
        p = port()
        target = url("f01_test")
        with (
            server(create_app("protected", target), p),
            vite(p, Path(sys.argv[1]).resolve()) as base,
        ):
            browser = pw.chromium.launch(executable_path=os.environ["MECHDEX_CHROMIUM"])
            exercise(browser, base, target, d)
            browser.close()
    print("EXTRA PASS")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001 - print only sanitized failure locations
        print(
            "FAIL",
            type(exc).__name__,
            [
                (x.name, x.lineno)
                for x in traceback.extract_tb(exc.__traceback__)
                if x.filename == __file__
            ],
        )
        if (
            isinstance(exc, AssertionError)
            and exc.args
            and isinstance(exc.args[0], tuple)
        ):
            print(exc.args[0])
        sys.exit(1)
