"""Protected F02 integration. Only F01's throwaway cluster is used."""

import hashlib
import os
import secrets
import sys
import traceback
from pathlib import Path
from uuid import uuid4

from f01 import ROOT, access, cluster, create_app, port, server, store, vite
from playwright.sync_api import expect, sync_playwright


def run(browser, base, target, folder, dev):
    expect.set_options(timeout=45000)
    ids = []
    errors = []

    def account():
        credentials = {
            "username": "f02_" + uuid4().hex,
            "password": secrets.token_urlsafe(24),
        }
        with store.connect(target, mode="protected") as db:
            uid = str(access.provision(db, access.Credentials(**credentials)))
        q = browser.new_context(viewport={"width": 1366, "height": 768}).new_page()
        q.set_default_timeout(45000)
        q.on("pageerror", lambda e: errors.append(type(e).__name__))
        q.goto(base)
        q.get_by_label("Username").fill(credentials["username"])
        q.get_by_label("Password", exact=True).fill(credentials["password"])
        q.keyboard.press("Enter")
        expect(q.locator(".work")).to_be_visible()
        ids.append(uid)
        return q

    def api(q, path, method="GET", code=200, **kwargs):
        headers = {}
        if method != "GET":
            headers["X-CSRF-Token"] = q.request.get(base + "/api/me").json()["csrf"]
        res = q.request.fetch(
            base + "/api" + path,
            method=method,
            headers=headers,
            timeout=150000,
            **kwargs,
        )
        assert res.status == code, (method, path.split("/")[1], res.status, code)
        if code != 204:
            return res.json()

    def show(q, s):
        try:
            expect(q.locator("body")).to_contain_text(s)
        except AssertionError:
            print("Expected public label", s[:40])
            raise

    def button(q, s):
        return q.get_by_role("button", name=s, exact=True)

    def go(q, path):
        q.goto(base + "/?nav=" + uuid4().hex + "#" + path)
        expect(q.locator(".work")).to_be_visible()

    def fit(q):
        for width, height in [(390, 844), (1366, 768)]:
            q.set_viewport_size({"width": width, "height": height})
            assert q.evaluate("document.documentElement.scrollWidth<=innerWidth")

    def done(q, text):
        expect(q.locator(".updates")).to_contain_text(text, timeout=120000)

    a = account()
    show(a, "No projects yet")
    button(a, "New project").click()
    a.get_by_label("Project name", exact=True).fill("Pump station")
    a.get_by_label("Minimum gap between parts (mm)").fill("100")
    a.keyboard.press("Enter")
    show(a, "Create your first model")
    expect(a.locator(".rate")).to_have_count(0)
    P = api(a, "/projects")[0]["id"]
    root = "/projects/" + P
    dash = root + "/dashboard"
    assert api(a, dash)["counts"]["pass_rate"] is None
    button(a, "Settings").click()
    a.get_by_label("Minimum gap between parts (mm)").fill("99")
    button(a, "Update minimum").click()
    done(a, "Minimum saved")
    assert api(a, "/projects")[0]["minimum"] == 99
    button(a, "Settings").click()
    a.get_by_label("Minimum gap between parts (mm)").fill("100")
    button(a, "Update minimum").click()
    done(a, "Minimum saved")
    a.get_by_label("Model name", exact=True).fill("Drive")
    a.keyboard.press("Enter")
    show(a, "Upload your first STEP file")
    M = api(a, root + "/models")[0]["id"]
    model = root + "/models/" + M
    fit(a)
    print(
        "02 03 05 17 PASS keyboard project and model, minimum 100→99→100, empty denominator null, 390 and 1366",
        P,
        M,
    )

    def file(q, path):
        q.locator("input[type=file]").set_input_files(path)

    def upload(q, path, parent=None):
        if parent:
            q.get_by_label("Intended parent").select_option(parent)
        file(q, path)
        button(q, "Upload STEP").click()

    def inspect_upload():
        expect(a.locator("canvas[data-visible]")).to_be_visible(timeout=120000)
        a.locator(".quickCheck").first.click()
        a.get_by_text("Return to workspace", exact=True).click()

    def rows():
        return [
            r
            for r in api(a, "/revisions?project_id=" + P)["items"]
            if r["model_id"] == M
        ]

    def sample(g):
        return ROOT / "backend/samples" / f"gap_{g}.step"

    if dev:
        upload(a, sample(65))
        inspect_upload()
        show(a, "Gap 65 mm")
        assert len(rows()) == 1
        print(
            "PASS development login, project, model, real 65 mm processing and dashboard"
        )
        return
    for name, data, message in [
        ("bad.pdf", b"x", "valid STEP"),
        ("large.step", b"x" * 5000001, "5,000,000"),
    ]:
        file(a, {"name": name, "mimeType": "application/octet-stream", "buffer": data})
        show(a, message)
        assert button(a, "Upload STEP").is_disabled()
    upload(
        a,
        {
            "name": "bad.step",
            "mimeType": "application/octet-stream",
            "buffer": b"not step",
        },
    )
    done(a, "Invalid input")
    assert not rows()
    print(
        "07 PASS invalid extension and 5000001 bytes blocked, malformed STEP rejected, zero revisions"
    )
    posted = []
    transport = a.context.new_cdp_session(a)

    def drop(info):
        posted.append(info.get("responseStatusCode"))
        print("Upload response before interruption", posted[-1])
        transport.send(
            "Fetch.failRequest",
            {"requestId": info["requestId"], "errorReason": "ConnectionClosed"},
        )

    transport.on("Fetch.requestPaused", drop)
    transport.send(
        "Fetch.enable",
        {
            "patterns": [
                {"urlPattern": base + "/api/revisions", "requestStage": "Response"}
            ]
        },
    )
    file(a, sample(65))
    button(a, "Upload STEP").evaluate("b=>{b.click();b.click()}")
    expect(a.locator("body")).to_contain_text(
        "Matching source and parent", timeout=110000
    )
    transport.send("Fetch.disable")
    transport.detach()
    assert posted == [200] and len(rows()) == 1
    button(a, "Replay identical upload").click()
    inspect_upload()
    show(a, "Gap 65 mm")
    show(a, "Deficit 35 mm")
    (r,) = rows()
    k = r["id"]
    rev = model + "/revisions/" + k
    R = root + "/revisions/" + k

    def read(key, run):
        return api(a, "/revisions/" + key + "?run_id=" + run)

    def history(key):
        return api(a, root + "/revisions/" + key + "/validation")

    original = read(k, r["run_id"])
    assert original["digest"] == hashlib.sha256(sample(65).read_bytes()).hexdigest()
    assert original["pairs"][0]["deficit"] == 35 and len(history(k)["history"]) == 1
    old = history(k)["latest"]
    assert api(a, dash)["counts"]["pass_rate"] == 0
    show(a, "0%")
    fit(a)
    with a.expect_download() as dl:
        a.get_by_text("Download original STEP").click()
    assert dl.value.path().read_bytes() == sample(65).read_bytes()
    print(
        "06 08 PASS lost real 200, double click sent once, matching replay, 0→1 revision and 1 bundle, bytes match",
        k,
        old,
    )
    b = account()
    v = account()
    go(a, root)

    def assign(uid, role):
        button(a, "Settings").click()
        a.get_by_text("Members and roles", exact=True).click()
        form = a.locator("form").filter(has=button(a, "Assign role"))
        form.get_by_label("User UUID").fill(uid)
        form.locator("select").select_option(role)
        button(a, "Assign role").click()
        done(a, "Membership updated")

    assign(ids[1], "reviewer")
    assign(ids[2], "engineer")
    go(v, model)
    show(v, "Corrected revision")
    assert len(api(a, root + "/members")) == 3
    api(v, root + "/members/" + ids[0], "PUT", 403, data={"role": "viewer"})
    api(a, root + "/members/" + ids[0], "DELETE", 409)
    assert (
        next(m for m in api(a, root + "/members") if m["user_id"] == ids[0])["role"]
        == "owner"
    )
    assert (
        a.request.post(
            base + "/api" + root + "/models", data={"name": "CSRF test"}
        ).status
        == 403
    )
    assert len(api(a, root + "/models")) == 1
    go(a, model)
    for q in [a, v]:
        q.get_by_label("Intended parent").select_option(k)
    file(v, sample(-5))
    upload(a, sample(110), k)
    inspect_upload()
    show(a, "Gap 110 mm")
    button(v, "Upload STEP").click()
    done(v, "Conflict")
    assert len(rows()) == 2
    r2 = next(x for x in rows() if x["number"] == 2)
    k2 = r2["id"]
    assert r2["parent_id"] == k and read(k, original["run_id"]) == original
    assert read(k2, r2["run_id"])["pairs"][0]["gap"] - 100 == 10
    print(
        "09 10 PASS two sessions same parent, 65 deficit 35 →110 spare 10. Stale -5 conflict; two revisions.",
        k,
        k2,
    )
    go(a, root)
    assign(ids[2], "viewer")
    v.reload()
    show(v, "Version history")
    expect(v.locator("input[type=file]")).to_have_count(0)
    assert v.request.get(base + "/api/revisions/" + k + "/source").status == 403
    api(v, root + "/models", "POST", 403, data={"name": "forbidden"})
    assert len(api(a, root + "/models")) == 1
    button(a, "Settings").click()
    a.get_by_text("Members and roles", exact=True).click()
    a.once("dialog", lambda dialog: dialog.accept())
    button(a.locator("form").filter(has_text=ids[2]), "Remove member").click()
    done(a, "Member removed")
    v.reload()
    show(v, "Resource unavailable")
    assert (
        v.request.get(base + "/api/me").status == 200
        and len(api(a, root + "/members")) == 2
    )
    print(
        "04 16 PASS membership 1→3→2, last owner protected, CSRF denied, engineer→viewer→removed. No foreign write."
    )
    go(a, rev)
    a.get_by_label("Class name").fill("Bearing")
    button(a, "Define class").click()
    done(a, "Class defined")
    cls = api(a, root + "/classes")[0]["id"]
    parts = api(a, R + "/occurrences")
    assert len(parts) == 2 and parts[0]["id"] != parts[1]["id"]

    def inspect(q, i=0):
        q.locator("section").filter(
            has=q.get_by_role("heading", name="Components", exact=False)
        ).locator("summary").nth(i).click()
        button(q, "Inspect occurrence").first.click()

    def propose(q, kind):
        form = q.locator("form").filter(has=button(q, kind))
        form.get_by_label("Reference or reason").fill("Synthetic identity")
        button(q, kind).click()
        done(q, "Proposal recorded")

    def decide(q, state, kind="Classification"):
        form = (
            q.locator("article")
            .filter(has=q.get_by_role("heading", name=kind, exact=False))
            .last.locator("form")
        )
        form.get_by_label("Component action").select_option(state)
        form.get_by_label("Reference or reason").fill("Fixture check")
        button(form, "Record action").click()
        done(q, "Component event recorded")

    inspect(a)
    a.get_by_label("Component class").select_option(cls)
    propose(a, "Propose class")
    assert api(a, R + "/occurrences")[0]["class_id"] is None
    go(b, rev)
    inspect(b)
    decide(b, "rejected")
    go(a, rev)
    inspect(a)
    a.get_by_label("Component class").select_option(cls)
    propose(a, "Propose class")
    go(b, rev)
    inspect(b)
    decide(b, "confirmed")
    assert api(a, R + "/occurrences")[0]["class_id"] == cls
    print(
        "11 12 PASS anonymous UUIDs distinct, class proposed inactive → rejected → superseded → confirmed",
        cls,
    )
    go(a, rev)
    inspect(a)
    a.get_by_label("Compare R1 with").select_option(k2)
    after = api(a, root + "/revisions/" + k2 + "/occurrences")
    a.get_by_label("Target occurrence").select_option(after[0]["id"])
    propose(a, "Propose link")
    go(b, rev)
    inspect(b)
    b.get_by_label("Compare R1 with").select_option(k2)
    decide(b, "confirmed", "Correspondence")
    candidates = api(a, R + "/candidates/" + k2)
    assert sum(i["basis"] == "confirmed" for i in candidates) == 1
    print(
        "13 PASS explicit revision pair, one confirmed correspondence, unmatched retained"
    )
    go(a, rev)
    a.get_by_text("New rule", exact=True).click()
    form = a.locator("form").filter(has=button(a, "Create rule"))
    form.get_by_label("Selector 1").select_option(M)
    form.get_by_label("Source value").fill("6")
    form.get_by_label("Unit").select_option("cm")
    form.get_by_label("Tolerance (mm)").fill("0.0000001")
    form.get_by_label("Severity").select_option("medium")
    form.get_by_label("Reference or reason").fill("Design review")
    button(form, "Create rule").click()
    done(a, "Version saved")
    show(a, "Stale or missing evaluation")
    button(a, "Reevaluate").click()
    show(a, "Gap 65 mm")
    show(a, "6 cm = 60 mm")
    new = history(k)["latest"]
    bundle = api(a, root + "/bundles/" + new)
    pair = bundle["snapshot"]["static"]["pairs"][0]
    assert (
        pair["gap"] == 65
        and pair["evaluation"]["rule"]["minimum_mm"] == 60
        and pair["status"] == "clear"
    )
    assert read(k, r["run_id"]) == original and new != old
    assert len(history(k)["history"]) == 2
    show(a, "Selected validation bundle")
    show(a, new)
    assert api(a, root + "/bundles/" + new + "/decisions") == []
    go(a, rev + "/runs/" + r["run_id"] + "?bundle=" + old)
    show(a, "Deficit 35 mm")
    a.get_by_label("Check scope").select_option(k)
    a.get_by_label("Baseline bundle").select_option(old)
    show(a, "Geometry changed: false")
    selected = api(a, dash + "?revision=" + k + "&baseline=" + old)
    assert (
        selected["counts"]["checks"] == 1
        and not selected["changes"]["geometry_changed"]
    )
    assert selected["selections"][0]["review"] == "pending"
    assert pair["gap"] - pair["evaluation"]["rule"]["minimum_mm"] == 5
    print(
        "Exact bundle and run",
        new,
        bundle["run_id"],
        "pending, current and historical checks one each",
    )

    assert api(a, dash)["counts"]["checks"] == 1
    print(
        "02 14 15 PASS original 65 at 100 unchanged, new criterion 6 cm = 60, spare 5, delta 0, pending",
        old,
        new,
    )
    assert not errors
    return a, b, P, M, k, k2, r["run_id"], new


def main():
    with cluster() as (url, control, d), sync_playwright() as pw:
        target = url("f01_test")
        p = port()
        with (
            server(create_app("protected", target), p),
            vite(p, Path(sys.argv[1]).resolve(), not "dev" in sys.argv) as base,
        ):
            browser = pw.chromium.launch(executable_path=os.environ["MECHDEX_CHROMIUM"])
            print("Chrome", browser.version)
            result = run(browser, base, target, d, "dev" in sys.argv)
            if result:
                a, _b, P, _M, k, k2, original, new = result
                paths = [
                    "/projects/" + P + "/members",
                    "/projects/" + P + "/rules",
                    "/projects/" + P + "/revisions/" + k + "/events",
                    "/projects/" + P + "/dashboard",
                    "/projects/" + P + "/bundles/" + new,
                    "/revisions/" + k + "?run_id=" + original,
                    "/revisions/" + k2,
                ]

                def snapshot():
                    out = []
                    for path in paths:
                        res = a.request.get(base + "/api" + path)
                        assert res.status == 200
                        out.append(res.json())
                    return out

                before = snapshot()
                control("restart")
                assert before == snapshot()
                print(
                    "18 PASS isolated PG restart, membership, rules, events, dashboard, bundle, review and revision lineage byte-equivalent JSON values"
                )
            browser.close()
    print("F02 PASS")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001 - print only sanitized failure locations
        print(
            "FAIL",
            type(e).__name__,
            [
                (x.name, x.lineno)
                for x in traceback.extract_tb(e.__traceback__)
                if x.filename == __file__
            ],
        )
        sys.exit(1)
