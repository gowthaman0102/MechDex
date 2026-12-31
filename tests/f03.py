"""Protected F03 integration. Only F01's throwaway cluster is used."""

import json
import math
import os
import secrets
import sys
import traceback
from pathlib import Path
from uuid import uuid4

from f01 import ROOT, access, cluster, create_app, port, server, store, vite
from playwright.sync_api import expect, sync_playwright


def run(browser, base, target, folder, dev, control):
    from test_identity import fixture

    expect.set_options(timeout=16000)
    ev = Path(os.environ["F03_EVIDENCE"])
    print("Development" if dev else "Compiled")
    ids = []
    errors = []

    def account():
        credentials = {
            "username": "f03_" + uuid4().hex,
            "password": secrets.token_urlsafe(24),
        }
        with store.connect(target, mode="protected") as db:
            uid = str(access.provision(db, access.Credentials(**credentials)))
        q = browser.new_context(viewport={"width": 1366, "height": 768}).new_page()
        q.set_default_timeout(18000)
        q.on("pageerror", lambda e: errors.append(type(e).__name__))
        q.on(
            "requestfailed",
            lambda req: (
                print("failed asset", req.url.split("?")[0].split("/")[-1], req.failure)
                if req.resource_type == "script"
                else None
            ),
        )
        q.on(
            "response",
            lambda res: (
                print("module", res.url.split("?")[0].split("/")[-1], res.status)
                if res.request.resource_type == "script"
                and any(
                    k in res.url
                    for k in ("Inspector", "three", "Orbit", "scene", "AccessChecks")
                )
                else None
            ),
        )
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
        if res.status != code:
            print("HTTP", method, path.split("/")[-1], res.status, "expected", code)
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
    button(a, "New project").click()
    a.get_by_label("Project name", exact=True).fill("Hydraulics")
    a.get_by_label("Minimum gap between parts (mm)").fill("100")
    a.keyboard.press("Enter")
    show(a, "Create your first model")
    P = api(a, "/projects")[0]["id"]
    root = "/projects/" + P

    def post(path, data, code=201):
        return api(a, path, "POST", code, data=data)

    def load(file, ui=False):
        model = post(root + "/models", {"name": "Fixture " + uuid4().hex[:6]})["id"]
        if ui:
            go(a, root + "/models/" + model)
            a.locator("input[type=file]").set_input_files(file)
            button(a, "Upload STEP").click()
            expect(a.locator("canvas[data-visible]")).to_be_visible(timeout=60000)
            print("UI upload succeeded")
            row = next(
                x
                for x in api(a, "/revisions?project_id=" + P)["items"]
                if x["model_id"] == model
            )
            return api(a, "/revisions/" + row["id"] + "?run_id=" + row["run_id"])
        return api(
            a,
            "/revisions",
            "POST",
            multipart={
                "project_id": P,
                "model_id": model,
                "minimum": "100",
                "file": {
                    "name": uuid4().hex + ".step",
                    "mimeType": "application/octet-stream",
                    "buffer": file.read_bytes(),
                },
            },
        )

    def path(r):
        return (
            root
            + "/models/"
            + r["model_id"]
            + "/revisions/"
            + r["id"]
            + "/runs/"
            + r["run_id"]
        )

    def rev(r):
        return root + "/revisions/" + r["id"]

    def goto(q, link):
        if q.url.split("#")[-1] == link:
            q.reload()
        else:
            q.evaluate("(x)=>location.hash=x", link)

    def opened(q, link):
        goto(q, link)
        try:
            expect(q.locator("canvas[data-visible]")).to_be_visible(timeout=45000)
        except AssertionError:
            print("viewer diagnostic", q.locator("main").inner_text()[:450], errors)
            raise
        expect(q.locator(".inspection")).to_contain_text(
            link.split("/runs/")[1].split("/")[0].split("?")[0]
        )

    def press(name):
        button(a, name).click()
        if name in ("Front", "Right", "Top", "Isometric"):
            a.locator("canvas[data-transition]").wait_for(state="detached")

    canvas = a.locator("canvas")
    panel = a.locator(".readout")

    def data(key):
        return json.loads(canvas.get_attribute("data-" + key))

    def capture(name):
        a.locator(".dock").first.screenshot(
            path=ev
            / (
                ("dev-" if dev else "cycle-" if "life" in sys.argv else "")
                + name
                + ".png"
            ),
            animations="disabled",
        )

    def evaluate(url):
        return post(
            url + "/evaluations", {"configuration": api(a, url)["configuration"]}, 200
        )

    def margin(model, kind, value, interfaces, prior=None):
        return post(
            root + "/path-rules",
            {
                "scope": "model",
                "selectors": [model],
                "kind": kind,
                "reference": "Fixture policy",
                "source_value": value,
                "unit": "mm",
                "interfaces": interfaces,
                "contact_allowed": bool(interfaces),
                "previous": prior,
            },
        )

    def find(r, xyz):
        return next(p["id"] for p in r["parts"] if math.dist(p["center"], xyz) < 1e-6)

    def check_motion(r, m, name):
        link = path(r) + "?inspect=1&motion=" + m["id"]
        opened(a, link)
        expect(panel).to_contain_text(m["id"])
        expect(panel).to_contain_text(m["kind"] + " · " + m["outcome"])
        obs = next(x for x in m["obstacles"] if x["role"] == "obstacle")
        start = m["overlay"]["start"]
        assert data("start")
        if m["kind"] == "tool":
            assert data("start") == {"min": [20, 5, 5], "max": [45, 15, 15]}
        if m["kind"] == "maintenance":
            assert data("start") == {"min": [20, 0, 0], "max": [45, 20, 20]}
        assert data("witness") == obs["points_world_mm"]
        details = a.locator(".readout .technical summary").first
        details.press("Enter")
        assert obs["obstacle_id"] in panel.inner_text()
        details.press("Space")
        expect(details).to_be_focused()
        assert {x[0] for x in data("visible")} == {x["id"] for x in r["parts"]}
        assert (
            next(x[2] for x in data("visible") if x[0] == obs["obstacle_id"])
            == 0xED7135
        )
        for k in (
            "start_gap_mm",
            "end_gap_mm",
            "minimum_gap_mm",
            "swept_overlap_mm3",
            "first_contact_mm",
        ):
            v = obs[k]
            if v is not None:
                assert str(int(v) if v == int(v) else v) in panel.inner_text(), k
        for t in obs["contact_interval_mm"] or []:
            assert f"{t:g}" in panel.inner_text()
        press("Front")
        press("Fit")
        if m["kind"] == "installation":
            tid = m["inputs"]["spec"]["target_id"]

            def dx():
                return next(x[1][0] for x in data("visible") if x[0] == tid)

            travel = m["inputs"]["spec"]["normalized"]["travel"]
            assert dx() == -travel
            end = button(a, f"End {travel:g}")
            end.click()
            assert dx() == 0
            middle = (
                sum(obs["contact_interval_mm"]) / 2
                if obs["contact_interval_mm"]
                else travel / 2
            )
            if name == "install_blocked":
                middle = 90
            a.locator(".exactTravel summary").press("Enter")
            pose = a.get_by_label("Pose mm")
            pose.fill(str(middle))
            pose.press("Enter")
            assert abs(dx() - (middle - travel)) < 1e-6
        if m["kind"] == "removal" and obs["first_contact_mm"] is not None:
            press("Contact 65")
        if m["kind"] in ("tool", "maintenance"):
            assert "Static pose only" in panel.inner_text()
            assert start["shape"] in panel.inner_text()
            mount = next(x for x in m["obstacles"] if x["role"] == "mount")
            a.locator(
                '.readout button[data-obstacle="' + mount["obstacle_id"] + '"]'
            ).click()
            expect(panel).to_contain_text("mount ·")
            a.locator(
                '.readout button[data-obstacle="' + obs["obstacle_id"] + '"]'
            ).click()
            press("Isometric")
        capture(name)
        if dev and m["kind"] == "installation":
            press("Top")
            capture(name + "-plan")
        print(
            name,
            m["id"],
            m["outcome"],
            "bounds",
            data("start"),
            "chosen",
            data("visible"),
            "gap",
            obs["minimum_gap_mm"],
            "volume",
            obs["swept_overlap_mm3"],
            "travel",
            obs["first_contact_mm"],
            obs["contact_interval_mm"],
            "deficit",
            obs["deficit_mm"],
        )
        return link

    def routes():
        source = ROOT / "tests/B03_Reference"
        cases = json.loads((ev / "fresh/application.json").read_text())
        for n, case in enumerate(cases):
            if "life" in sys.argv and n > 0:
                break
            if (dev or "quick" in sys.argv) and n > 1:
                break
            file = source / case["file"]
            r = load(file, n == 0)
            body = case["request"].copy()
            original = case["result"]
            old = original["inputs"]["occurrences"]
            tid = body["target_id"] = find(r, old[body["target_id"]]["center"])
            interfaces = (
                [
                    {
                        "target_id": tid,
                        "obstacle_id": tid,
                        "phase": "static",
                        "normal": [1, 0, 0],
                        "point_mm": [20, 0, 0],
                    }
                ]
                if body.get("envelope")
                else []
            )
            kind = body["kind"]
            rule = margin(r["model_id"], kind, 0, interfaces)
            url = rev(r) + "/paths"
            spec = post(url, body)
            u = url + "/" + spec["id"]
            m = evaluate(u)
            assert m["outcome"] == original["outcome"]
            obs = next(x for x in m["obstacles"] if x["role"] == "obstacle")
            for k, v in case["expected"].items():
                if k == "state":
                    continue
                if k.startswith("positive"):
                    assert (
                        math.dist(obs["contact_interval_mm"], v) < 1e-6
                        and obs["geometric"] == "clash"
                    )
                else:
                    assert (
                        abs(
                            obs[
                                "first_contact_mm"
                                if k == "first_contact_travel_mm"
                                else k
                            ]
                            - v
                        )
                        < 1e-6
                    )
            link = check_motion(r, m, file.stem)
            if n == 0:
                first = (r, m, link)
                print(
                    "Renderer",
                    canvas.evaluate(
                        "c=>{let g=c.getContext('webgl2');return g.getParameter(g.getExtension('WEBGL_debug_renderer_info').UNMASKED_RENDERER_WEBGL)}"
                    ),
                )
            if n == 1:
                margin(r["model_id"], kind, 15, [], rule["id"])
                second = evaluate(u)
                assert (
                    second["spec_id"] == m["spec_id"]
                    and second["obstacles"][0]["deficit_mm"] == 5
                )
                check_motion(r, second, "margin")
                assert api(a, rev(r) + "/path-results/" + m["id"]) == m
        return first

    if "static" not in sys.argv:
        r, m, link = routes()
    if dev:
        return
    assert not errors

    def permissions():
        member = account()
        uid = ids[-1]
        endpoint = root + "/members/" + uid
        source = base + "/api/revisions/" + r["id"] + "/source"
        display = base + "/api/revisions/" + r["id"] + "?run_id=" + r["run_id"]
        goto(member, link)
        show(member, "Resource unavailable")
        assert "Hydraulics" not in member.locator("main").inner_text()
        assert member.request.get(display).status in [403, 404] and member.request.get(
            source
        ).status in [403, 404]
        for role in ["owner", "engineer", "reviewer", "viewer"]:
            q = a if role == "owner" else member
            if q != a:
                api(a, endpoint, "PUT", data={"role": role})
            opened(q, link)
            expect(q.locator(".readout")).to_contain_text(m["id"])
            assert q.get_by_text("Define margin", exact=True).count() == int(
                role == "owner"
            )
            write = role in ("owner", "engineer")
            assert q.get_by_text("Define access check", exact=True).count() == int(
                write
            )
            status = q.request.get(source).status
            assert q.request.get(display).status == 200 and status == (
                200 if write else 403
            )
            if not write:
                api(
                    q,
                    rev(r) + "/paths",
                    "POST",
                    403,
                    data=m["inputs"]["spec"]["nominal"],
                )
            if role != "owner":
                api(
                    q,
                    root + "/path-rules",
                    "POST",
                    403,
                    data=api(a, root + "/path-rules")[0]["policy"],
                )
            print("01", role, "display 200 source", status)
        api(a, endpoint, "DELETE", 204)
        button(member, "Refresh workspace").click()
        show(member, "Resource unavailable")
        expect(member.locator("canvas")).to_have_count(0)
        api(a, endpoint, "PUT", data={"role": "viewer"})
        opened(member, link)
        with store.connect(target, mode="protected") as db:
            db.execute("UPDATE sessions SET expires=now() WHERE user_id=%s", (uid,))
        button(member, "Refresh workspace").click()
        show(member, "Session expired")
        expect(member.locator("canvas")).to_have_count(0)
        print("17 role loss and real expiry")

    def controls():
        opened(a, link)
        a.get_by_text("Define access check", exact=True).click()
        form = a.locator("form").filter(has=button(a, "Save specification"))
        form.get_by_label("Target solid").select_option(
            m["inputs"]["spec"]["target_id"]
        )
        form.get_by_label("Drawing or policy").fill("Unsupported fixture")
        form.get_by_label("Source units").select_option("cm")
        form.get_by_label("Direction").fill("1 0 0")
        form.get_by_label("Stroke").fill("20")
        form.get_by_label("Infer start").check()
        form.get_by_label("Trajectory").select_option("multi_segment")
        press("Save specification")
        done(a, "Saved specification")
        url = rev(r) + "/paths"
        spec = api(a, url)[-1]
        assert spec["normalized"]["travel"] == 200

        def configure():
            a.get_by_label("Evaluation version").select_option(spec["id"])
            press("Check configuration")
            expect(button(a, "Evaluate specification")).to_be_visible()

        configure()
        prev = next(
            x
            for x in api(a, root + "/path-rules")
            if x["policy"]["selectors"] == [r["model_id"]]
        )
        margin(r["model_id"], "installation", 1, [], prev["id"])
        press("Evaluate specification")
        done(a, "Conflict")
        configure()
        press("Evaluate specification")
        expect(panel).to_contain_text(
            "Only fixed orientation linear paths supported", timeout=60000
        )
        assert data("witness") == [] and canvas.get_attribute("data-start") is None
        print(
            "16 unsupported result, cm normalization, stale execution 409 and recovery"
        )
        a.get_by_text("Define margin", exact=True).click()
        form = a.locator("form").filter(has=button(a, "Save margin"))
        form.get_by_label("Policy kind").select_option("maintenance")
        form.get_by_label("Required margin").fill("3")
        form.get_by_label("Drawing or policy").fill("Access policy")
        press("Save margin")
        done(a, "Saved margin")
        incomplete = post(
            url,
            {
                "kind": "removal",
                "reference": "No target",
                "unit": "mm",
                "frame": "world",
            },
        )
        missing = evaluate(url + "/" + incomplete["id"])
        opened(a, path(r) + "?inspect=1&motion=" + missing["id"])
        expect(panel).to_contain_text("Missing target")
        assert data("witness") == []
        opened(a, link)
        expect(panel).to_contain_text("80 mm")
        print("16 policy write, missing target, historical recovery")

    def restart():
        endpoint = rev(r) + "/path-results/" + m["id"]
        before = api(a, endpoint)
        control("restart")
        assert before == api(a, endpoint) == m
        opened(a, link)
        expect(panel).to_contain_text("80 mm")
        assert data("witness") == m["obstacles"][0]["points_world_mm"]
        print("20 PostgreSQL restart identical motion", m["id"])

    if "static" not in sys.argv and "life" not in sys.argv:
        restart()
        controls()
        permissions()

    def static_checks():
        old = load(ROOT / "backend/samples/gap_65.step")
        new = load(ROOT / "backend/samples/gap_110.step")
        clash = load(ROOT / "backend/samples/gap_-5.step")
        import cadquery as cq

        file = folder / "contact.step"
        cq.Compound.makeCompound(
            [cq.Solid.makeBox(4, 5, 6, (x, 0, 0)) for x in [0, 4]]
        ).exportStep(str(file))
        contact = load(file)

        def inspect_static(row, word):
            f = row["pairs"][0]
            link = path(row) + "/findings/" + f["id"] + "?inspect=1"
            opened(a, link)
            expect(panel).to_contain_text(word)
            assert data("witness") == f["points"]
            assert {x[0] for x in data("visible")} == {f["left_id"], f["right_id"]}
            assert a.locator("[data-part][aria-pressed=true]").count() == 2
            print(
                "Static",
                word,
                row["run_id"],
                f["status"],
                f["gap"],
                f["overlap"],
                f["deficit"],
                data("witness"),
                f["evaluation"]["rule"]["minimum_mm"],
            )
            return link

        inspect_static(clash, "clash")
        inspect_static(contact, "contact")
        inspect_static(new, "Spare 10 mm")
        oldlink = inspect_static(old, "Deficit 35 mm")
        capture("static")
        a.get_by_text("Return to workspace").click()
        a.get_by_text("Inspect in 3D", exact=True).click()
        expect(panel).to_contain_text("Deficit 35 mm")
        a.go_back()
        expect(a.get_by_text("Inspect in 3D", exact=True)).to_be_visible()
        a.go_forward()
        expect(panel).to_contain_text("Deficit 35 mm")
        a.reload()
        expect(panel).to_contain_text("Deficit 35 mm")
        for bad in [
            oldlink.replace(old["model_id"], new["model_id"]),
            oldlink.replace(old["run_id"], new["run_id"]),
            oldlink + "&bundle=" + api(a, rev(new) + "/validation")["latest"],
        ]:
            goto(a, bad)
            show(a, "Resource unavailable")
            expect(canvas).to_have_count(0)
        opened(a, oldlink)
        press("Front")
        before = data("camera")
        post(
            root + "/rules",
            {
                "reference": "Policy B",
                "scope": "model",
                "selectors": [old["model_id"]],
                "source_value": 6,
                "unit": "cm",
            },
        )
        url = rev(old) + "/validation"
        bundle = post(
            url,
            {
                "configuration": api(a, url)["configuration"],
                "request_key": str(uuid4()),
            },
            200,
        )
        changed = api(a, "/revisions/" + old["id"] + "?run_id=" + bundle["run_id"])
        assert changed["digest"] == old["digest"] and changed["parts"] == old["parts"]
        inspect_static(changed, "Spare 5 mm")
        print("camera comparison", before, data("camera"))
        assert data("camera") == before
        expect(panel).to_contain_text("Policy B")
        show(a, "Pending review")
        opened(a, oldlink)
        expect(panel).to_contain_text("Deficit 35 mm")
        print("02 07 08 09 exact history, mismatches denied and unchanged camera")
        return old, oldlink

    def nested_checks():
        file = folder / "nested.step"
        fixture(file)
        nested = load(file)
        url = path(nested) + "?inspect=1"
        opened(a, url)
        parts = sorted(nested["parts"], key=lambda x: x["center"][1])
        lo, hi = [p["id"] for p in parts]
        assert data("bounds") == [[26, 20, 0], [30, 34, 6]]
        meta = api(a, rev(nested) + "/occurrences")
        for part, y in zip(parts, [20, 32], strict=True):
            t = next(x for x in meta if x["id"] == part["id"])["trace"]["path"][-1]
            assert abs(t["world"][1][0] - 1) < 1e-9 and abs(t["world"][1][3] - y) < 1e-9
            assert any(math.dist(x, [30, y + 2, 0]) < 1e-6 for x in part["v"])
        print(
            "03 04 nested",
            data("bounds"),
            lo,
            hi,
            "local (2,0,0) to world (30,22,0), (30,34,0)",
        )
        press("Top")
        canvas.scroll_into_view_if_needed()
        b = canvas.bounding_box()
        x, y = b["x"] + b["width"] / 2, b["y"] + b["height"] / 2
        d = (
            6
            * b["height"]
            / 2
            / math.tan(math.radians(19))
            / math.dist(*data("camera"))
        )

        def pick(y, oid):
            canvas.click(position={"x": b["width"] / 2, "y": y - b["y"]})
            print("pick", oid, data("visible"))
            expect(a.locator('[data-part="' + oid + '"]')).to_have_attribute(
                "aria-pressed", "true"
            )

        pick(y + d, lo)
        press("Hide")
        assert data("visible")[0][0] == hi and len(data("visible")) == 1
        press("Clear selection")
        canvas.click(position={"x": b["width"] / 2, "y": b["height"] / 2 + d})
        assert a.locator("[data-part][aria-pressed=true]").count() == 0
        pick(y - d, hi)
        press("Isolate")
        assert len(data("visible")) == 1
        press("Focus")
        press("Restore all")
        press("Reset")
        canvas.scroll_into_view_if_needed()
        b = canvas.bounding_box()
        x, y = b["x"] + b["width"] / 2, b["y"] + b["height"] / 2
        for which in ["left", "right", "wheel"]:
            before = data("camera")
            a.mouse.move(x, y)
            if which == "wheel":
                a.mouse.wheel(0, -120)
            else:
                a.mouse.down(button=which)
                a.mouse.move(x + 42, y + 12, steps=4)
                a.mouse.up(button=which)
            a.wait_for_timeout(150)
            assert before != data("camera"), which
        before = data("camera")
        a.locator('[data-part="' + lo + '"]').press("Enter")
        a.get_by_label("Pick second").check()
        a.locator('[data-part="' + hi + '"]').press("Space")
        expect(panel).to_contain_text("Gap 10 mm")
        a.get_by_label("Search", exact=True).fill("no-match")
        show(a, "No matching checks")
        press("Reset filters")
        print(
            "filter labels",
            a.locator(".dock select").evaluate_all(
                "rows=>rows.map(x=>[x.labels[0].firstChild.textContent,x.options.length])"
            ),
        )
        a.get_by_label("Type", exact=True).select_option("static")
        a.get_by_label("Status", exact=True).select_option(nested["pairs"][0]["status"])
        a.get_by_label("Severity", exact=True).select_option(index=1)
        a.get_by_label("Occurrence", exact=True).select_option(lo)
        assert a.locator("[data-check]").count() == 1
        a.locator("[data-check]").press("Enter")
        assert before == data("camera")
        fit(a)
        assert before == data("camera")
        print(
            "05 06 09 18 precise picks, hidden exclusion, camera, keyboard filters, widths"
        )
        canvas.evaluate(
            "c=>c.getContext('webgl2').getExtension('WEBGL_lose_context').loseContext()"
        )
        show(a, "WebGL unavailable")
        expect(panel).to_contain_text("Gap 10 mm")
        press("Retry 3D")
        expect(canvas).to_be_visible()
        margin(nested["model_id"], "removal", 0, [])
        spec = post(
            rev(nested) + "/paths",
            {
                "kind": "removal",
                "reference": "Bracket",
                "target_id": lo,
                "frame": "local",
                "unit": "m",
                "travel": 0.012,
                "direction": [4, 0, 0],
            },
        )
        actual = evaluate(rev(nested) + "/paths/" + spec["id"])
        opened(a, url + "&motion=" + actual["id"])
        first = actual["obstacles"][0]["first_contact_mm"]
        print("Nested API first contact mm", first)
        assert first is not None and abs(first - 10) < 1e-6
        expect(panel).to_contain_text(actual["id"])
        shown = a.evaluate("value => String(value)", first)
        expect(panel).to_contain_text("First contact travel " + shown + " mm")
        press("End 12")
        assert (
            math.dist(next(x[1] for x in data("visible") if x[0] == lo), [0, 12, 0])
            < 1e-6
        )
        print("04 local +X stroke 0.012 m to world +Y 12 mm", data("visible"))
        return url

    if "quick" in sys.argv or "engineering" in sys.argv:
        return
    if "life" in sys.argv:
        old = load(ROOT / "backend/samples/gap_65.step")
        oldlink = path(old) + "/findings/" + old["pairs"][0]["id"] + "?inspect=1"
    elif "nested" not in sys.argv:
        old, oldlink = static_checks()
    if "life" not in sys.argv:
        nested_checks()

    def life():
        # Track real control subscriptions, GL ownership and frame requests without retaining objects.
        goto(a, root)
        expect(canvas).to_have_count(0)
        a.evaluate("""()=>{
        const t=window.stats={wheel:0,keydown:0,contexts:0,draws:0,buffers:0,frames:0}
        const handlers=new WeakSet()
        for(const [name,inc] of [['addEventListener',1],['removeEventListener',-1]]){
          const orig=EventTarget.prototype[name]
          EventTarget.prototype[name]=function(k,...args){
            if(this instanceof HTMLCanvasElement&&k==='wheel'||this===document&&k==='keydown'&&args[1]?.capture){if(inc===1&&!handlers.has(args[0])){handlers.add(args[0]);t[k]++}else if(inc===-1&&handlers.delete(args[0]))t[k]--}
            return orig.call(this,k,...args)
          }
        }
        const gl=WebGL2RenderingContext.prototype
        for(const [name,key,inc] of [['createBuffer','buffers',1],['deleteBuffer','buffers',-1],['drawElements','draws',1]]){
          const orig=gl[name];gl[name]=function(...args){t[key]+=inc;return orig.apply(this,args)}
        }
        const orig=HTMLCanvasElement.prototype.getContext
        HTMLCanvasElement.prototype.getContext=function(...args){
          const result=orig.apply(this,args)
          if(result&&args[0]==='webgl2'&&!this.seen){
            this.seen=true;t.contexts++
            this.addEventListener('webglcontextlost',()=>t.contexts--)
          }
          return result
        }
        const raf=window.requestAnimationFrame
        window.requestAnimationFrame=cb=>{t.frames++;return raf(cb)}
        }""")
        baseline = None
        for i in range(10):
            opened(a, link)
            expect(panel).to_contain_text(m["id"])
            live = a.evaluate("stats")
            if not i:
                print("live", live)
            assert canvas.count() == 1 and live["wheel"] == live["keydown"] == 1
            assert live["draws"] > 0
            opened(a, path(r) + "?inspect=1")
            expect(panel.locator("h2")).to_have_text("Check results")
            expect(panel).to_contain_text("Select a result to inspect")
            expect(a.locator('[data-part][aria-pressed="true"]')).to_have_count(0)
            expect(panel).not_to_contain_text(m["id"])
            switched = a.evaluate("stats")
            assert canvas.count() == 1 and switched["wheel"] == switched["keydown"] == 1
            a.wait_for_timeout(160)
            start = a.evaluate("stats")
            a.wait_for_timeout(160)
            end = a.evaluate("stats")
            assert start["draws"] == end["draws"]
            goto(a, root)
            expect(canvas).to_have_count(0)
            a.wait_for_function("stats.contexts===0")
            closed = a.evaluate("stats")
            metrics = [
                live["buffers"],
                switched["buffers"],
                closed["buffers"],
                closed["wheel"],
                closed["keydown"],
                closed["contexts"],
                end["frames"] - start["frames"],
            ]
            print(
                "19",
                i + 1,
                "GL buffers active/switched/closed, closed controls/handlers/contexts, idle frames",
                metrics,
            )
            if baseline is None:
                baseline = metrics
            assert metrics == baseline and metrics[2:] == [0] * 5

    def races():
        another = post("/projects", {"name": "Separate", "minimum": 10})
        other = root.replace(P, another["id"])

        def delay(fragment):
            a.evaluate(
                """str=>{
            const original=window.fetch
            window.release=null
            window.fetch=async(...args)=>{
              const res=await original(...args)
              if(String(args[0]).includes(str)){
                window.fetch=original
                const copy=new Response(await res.arrayBuffer(),{headers:res.headers,status:res.status})
                await new Promise(ok=>window.release=ok)
                return copy
              }
              return res
            }}""",
                fragment,
            )
            goto(a, link)
            a.wait_for_function("!!window.release")

        delay("?run_id=")
        goto(a, other)
        show(a, "Separate")
        a.evaluate("release()")
        a.wait_for_timeout(250)
        expect(canvas).to_have_count(0)
        assert m["id"] not in a.locator("body").inner_text()
        delay("/path-results/")
        opened(a, oldlink)
        a.evaluate("release()")
        expect(panel).to_contain_text("Deficit 35 mm")
        assert m["id"] not in panel.inner_text()
        print("17 delayed real geometry and motion across project/revision rejected")

        # The backend evaluates all unordered static pairs. Remove a pair only in transit.
        def missing(route):
            response = route.fetch()
            row = response.json()
            row["pairs"] = []
            route.fulfill(response=response, json=row)

        a.route("**/api/revisions/*?run_id=*", missing, times=1)
        opened(a, path(r) + "?inspect=1")
        a.locator("[data-part]").first.press("Enter")
        a.get_by_label("Pick second").check()
        a.locator("[data-part]").last.press("Enter")
        expect(panel).to_contain_text("No evaluation for this pair")
        assert data("witness") == []

        def malformed(route):
            response = route.fetch()
            row = response.json()
            row["parts"][0]["f"][0][1] = -1
            route.fulfill(response=response, json=row)

        a.route("**/api/revisions/*?run_id=*", malformed, times=1)
        goto(a, oldlink)
        show(a, "Geometry unavailable")
        expect(panel).to_contain_text("Deficit 35 mm")
        expect(canvas).to_have_count(0)
        print("06 18 simulated omitted pair and invalid index fallback")
        opened(a, link)
        a.set_viewport_size({"width": 390, "height": 844})
        canvas.scroll_into_view_if_needed()
        b = canvas.bounding_box()
        assert b["height"] > 0 and a.evaluate(
            "document.documentElement.scrollWidth<=innerWidth"
        )
        session = a.context.new_cdp_session(a)
        session.send("Emulation.setTouchEmulationEnabled", {"enabled": True})
        before = data("camera")
        for event, dx in [
            ("touchStart", 0),
            ("touchMove", 30),
            ("touchMove", 65),
            ("touchEnd", 0),
        ]:
            session.send(
                "Input.dispatchTouchEvent",
                {
                    "type": event,
                    "touchPoints": []
                    if event == "touchEnd"
                    else [{"x": b["x"] + 100 + dx, "y": b["y"] + 110}],
                },
            )
        a.wait_for_timeout(200)
        assert data("camera") != before
        session.detach()
        print("18 emulated touch orbit at 390")
        goto(a, other)
        show(a, "Separate")
        tab = a.context.new_page()
        tab.goto(base)
        expect(tab.locator(".work")).to_be_visible()
        delay("/path-results/")
        button(tab, "Sign out").click()
        expect(a.get_by_label("Username")).to_be_visible()
        user = {"username": "new_" + uuid4().hex, "password": secrets.token_urlsafe(24)}
        with store.connect(target, mode="protected") as db:
            access.provision(db, access.Credentials(**user))
        tab.get_by_label("Username").fill(user["username"])
        tab.get_by_label("Password", exact=True).fill(user["password"])
        tab.keyboard.press("Enter")
        show(a, "No projects yet")
        a.evaluate("release()")
        expect(canvas).to_have_count(0)
        assert "Hydraulics" not in a.locator("main").inner_text()
        print("17 cross-tab logout and new account while readback held, no stale asset")

    if "static" not in sys.argv:
        life()
        races()
    assert not errors


def main():
    with cluster() as (url, control, d), sync_playwright() as pw:
        target = url("f01_test")
        p = port()
        with (
            server(create_app("protected", target), p),
            vite(p, Path(sys.argv[1]).resolve(), not "dev" in sys.argv) as base,
        ):
            browser = pw.chromium.launch(
                executable_path=os.environ["MECHDEX_CHROMIUM"],
                args=[
                    "--enable-unsafe-swiftshader",
                    "--use-gl=angle",
                    "--use-angle=swiftshader",
                ],
            )
            print("Chrome", browser.version)
            run(browser, base, target, d, "dev" in sys.argv, control)
            browser.close()
    print("F03 PASS")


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
