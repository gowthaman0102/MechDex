"""Protected F04 integration. Only F01's throwaway cluster is used."""

import json
import os
import secrets
import sys
import traceback
from pathlib import Path
from uuid import uuid4

from f01 import ROOT, access, cluster, create_app, port, server, store, vite
from playwright.sync_api import expect, sync_playwright


def run(browser, base, target, folder, dev, control):
    import hashlib
    import html

    from test_b04 import assembly, box, uid

    calls = []

    expect.set_options(timeout=35000)
    ev = Path(os.environ["F04_EVIDENCE"])
    print("Development" if dev else "Compiled")
    ids = []
    errors = []

    def account():
        credentials = {
            "username": "f04_" + uuid4().hex,
            "password": secrets.token_urlsafe(24),
        }
        with store.connect(target, mode="protected") as db:
            uid = str(access.provision(db, access.Credentials(**credentials)))
        q = browser.new_context(viewport={"width": 1366, "height": 768}).new_page()
        q.set_default_timeout(40000)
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
        q.on(
            "request",
            lambda req: calls.append(req.url) if "/advice" in req.url else None,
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

    owner, eng, rev = account(), account(), account()
    project = api(
        owner,
        "/projects",
        "POST",
        201,
        data={"name": "Valve <script>alert(1)</script> & pump", "minimum": 50},
    )["id"]
    root = "/projects/" + project
    prefix = "dev-" if dev else ""

    def grant(q, role):
        return api(
            owner, root + "/members/" + api(q, "/me")["id"], "PUT", data={"role": role}
        )

    grant(eng, "engineer")
    grant(rev, "reviewer")

    def model():
        return api(
            owner, root + "/models", "POST", 201, data={"name": "Drive " + uid()[:8]}
        )["id"]

    def post(url, data, code=201, q=owner):
        return api(q, url, "POST", code, data=data)

    def R(k):
        return root + "/revisions/" + k

    def B(b):
        return root + "/bundles/" + b["id"]

    def state(k):
        return api(owner, R(k) + "/validation")

    def bundle(k, recheck=False):
        st = state(k)
        if recheck:
            return post(
                R(k) + "/validation",
                {"configuration": st["configuration"], "request_key": uid()},
                200,
                eng,
            )
        assert not st["stale"]
        return api(eng, root + "/bundles/" + st["latest"])

    def rows(b):
        return api(owner, B(b) + "/decisions")

    def designate(m, who=rev, active=True):
        post(
            root + "/designations",
            {
                "reviewer": api(who, "/me")["id"],
                "model_id": m,
                "active": active,
                "reason": "Scope check",
            },
        )

    def path(b, first=None):
        return (
            root
            + "/models/"
            + b["model_id"]
            + "/revisions/"
            + b["revision_id"]
            + "/runs/"
            + b["run_id"]
            + "?review=1&bundle="
            + b["id"]
            + ("&base=" + first["id"] if first else "")
        )

    def view(q, b, first=None):
        go(q, path(b, first))
        expect(q.locator(".review")).to_be_visible()
        expect(q.locator(".review").locator("section").first).to_contain_text(b["id"])

    def press(q, s):
        button(q, s).click()

    def shot(q, sel, name):
        q.locator(sel).first.screenshot(
            path=ev / (prefix + name + ".png"), animations="disabled"
        )

    def submit(q, b, decision="approve", code=200, previous=None):
        return post(
            B(b) + "/decisions",
            {
                "decision": decision,
                "reason": "Scope test",
                "previous": previous,
                "request_key": uid(),
            },
            code,
            q,
        )

    def reason(action):
        return "Review <script>alert(2)</script> " + action

    def prepare(q, action):
        q.get_by_label("Disposition", exact=True).select_option(action)
        q.get_by_label("Decision reason").fill(reason(action))
        button(q, "Review decision").press("Enter")
        expect(q.locator("dialog")).to_be_visible()

    def decide(q, b, action):
        previous = rows(b)
        prepare(q, action)
        button(q, "Cancel").press("Enter")
        expect(button(q, "Review decision")).to_be_focused()
        assert rows(b) == previous
        prepare(q, action)
        button(q, "Confirm decision").evaluate("el=>{el.click();el.click()}")
        done(q, "Decision recorded")
        data = rows(b)
        event = data[-1]
        assert len(data) == len(previous) + 1 == event["version"]
        assert (
            event["actor"] == api(q, "/me")["id"]
            and event["reason"] == reason(action)
            and event["created"]
        )
        assert event["previous"] == (previous[-1]["id"] if previous else None)
        expect(q.locator(".decisions")).to_contain_text(event["id"])
        print(
            "10 decision",
            action,
            b["id"],
            event["id"],
            event["version"],
            event["previous"],
            event["created"],
            event["actor"],
        )
        return event

    def upload(m, raw, parent=None, minimum=50, ui=False):
        if isinstance(raw, int):
            raw = (ROOT / f"backend/samples/gap_{raw}.step").read_bytes()
        if ui:
            go(eng, root + "/models/" + m)
            if parent:
                eng.get_by_label("Intended parent").select_option(parent)
            eng.locator("input[type=file]").set_input_files(
                {
                    "name": "case.step",
                    "mimeType": "application/octet-stream",
                    "buffer": raw,
                }
            )
            press(eng, "Upload STEP")
            expect(eng.locator("canvas[data-visible]")).to_be_visible(timeout=150000)
            item = next(
                x
                for x in api(eng, "/revisions?project_id=" + project)["items"]
                if x["model_id"] == m and x["parent_id"] == parent
            )
            r = api(eng, "/revisions/" + item["id"] + "?run_id=" + item["run_id"])
        else:
            form = {
                "project_id": project,
                "model_id": m,
                "minimum": str(minimum),
                "request_key": uid(),
                "file": {
                    "name": "sample.step",
                    "mimeType": "application/octet-stream",
                    "buffer": raw,
                },
            }
            if parent:
                form["parent"] = parent
            r = api(eng, "/revisions", "POST", multipart=form)
        print("Uploaded", project, m, r["id"], r["run_id"])
        return r

    def rule(m, kind="installation", value=0, prev=None):
        return post(
            root + "/path-rules",
            {
                "kind": kind,
                "scope": "model",
                "selectors": [m],
                "unit": "mm",
                "source_value": value,
                "reference": "Fixture policy",
                "previous": prev,
            },
        )["id"]

    def spec(k, kind, target, **kw):
        return post(
            R(k) + "/paths",
            {
                "kind": kind,
                "target_id": target,
                "frame": "world",
                "unit": "mm",
                "reference": "Drawing",
                **kw,
            },
            201,
            eng,
        )

    def files(b, v, q=rev):
        k = b["revision_id"]
        return [
            B(b) + "/report?decision_version=" + str(v),
            "/revisions/" + k + "/evidence?run_id=" + b["run_id"],
        ] + [
            R(k) + "/path-results/" + m["id"] + "/evidence"
            for m in b["snapshot"]["motions"]
        ]

    def download(q, b, v, all_files=True):
        q.get_by_label("Report version", exact=True).select_option(str(v))
        hashes = []
        for j, url in enumerate(files(b, v)):
            if j and not all_files:
                break
            with q.expect_download(timeout=18000) as dl:
                control = (
                    button(q, "Download HTML report" if j == 0 else "Static JSON")
                    if j < 2
                    else q.locator(".exports button").nth(j)
                )
                control.press("Enter")
            item = dl.value
            file = folder / item.suggested_filename
            item.save_as(file)
            raw = file.read_bytes()
            response = q.request.get(base + "/api" + url)
            assert (
                response.status == 200
                and "no-store" in response.headers["cache-control"]
            )
            assert raw == response.body()
            text = raw.decode()
            assert all(
                k not in text.lower()
                for k in [
                    "mdx_session",
                    "password",
                    "csrf",
                    "localhost",
                    "c:\\users",
                    "postgresql://",
                    "https://",
                    "http://",
                ]
            )
            if j == 0:
                assert (
                    item.suggested_filename
                    == "MechDex-" + b["id"] + "-v" + str(v) + ".html"
                )
                assert (
                    "text/html" in response.headers["content-type"]
                    and "sandbox" in response.headers["content-security-policy"]
                )
                assert "private" in response.headers["cache-control"]
                assert "&lt;script&gt;" in text and all(
                    x not in text.lower()
                    for x in ["<script>", "<iframe", "<img ", "<link "]
                )
                history = rows(b)[:v]
                s = b["snapshot"]["static"]
                from reports import document

                assert text == document(b, history)
                assert all(
                    str(x) in text
                    for x in [
                        b["id"],
                        b["run_id"],
                        b["configuration"],
                        s["digest"],
                        "mm",
                        "UTC",
                        history[-1]["decision"] if v else "pending",
                    ]
                )
                for event in history:
                    assert html.escape(event["reason"]) in text
            else:
                assert "application/json" in response.headers["content-type"]
                data = json.loads(raw)
                if j == 1:
                    assert "<script>" in data["project"]
                expected = (
                    b["snapshot"]["static"]
                    if j == 1
                    else b["snapshot"]["motions"][j - 2]
                )
                if data != expected:
                    print(
                        "JSON mismatch fields",
                        [
                            k
                            for k in set(data) | set(expected)
                            if data.get(k) != expected.get(k)
                        ],
                    )
                assert data == expected
            digest = hashlib.sha256(raw).hexdigest()
            hashes.append(digest)
            print(
                "15 16 saved",
                item.suggested_filename,
                "bytes",
                len(raw),
                "sha256",
                digest,
            )
        return hashes

    def story():
        m = model()
        part, ob = uid(), uid()

        def design(y):
            return assembly([(part, box(200)), (ob, box(100, y, 5, 20, 10, 10))])

        r = upload(m, design(5), ui=True)
        k = r["id"]
        policy = rule(m)
        spec(
            k,
            "installation",
            r["parts"][0]["id"],
            direction=[1, 0, 0],
            travel=200,
            from_destination=True,
        )
        go(eng, root + "/models/" + m + "/revisions/" + k)
        press(eng, "Reevaluate")
        expect(eng.get_by_text("Compare and review", exact=True)).to_be_visible(
            timeout=120000
        )
        eng.get_by_text("Compare and review", exact=True).click()
        blocked = bundle(k)
        expect(eng.locator(".frozen")).to_contain_text("80")
        view(owner, blocked)
        owner.get_by_label("Reviewer", exact=True).select_option(ids[2])
        owner.get_by_label("Designation reason").fill("Fixture review scope")
        press(owner, "Record designation")
        done(owner, "Designation recorded")
        view(rev, blocked)
        m0 = blocked["snapshot"]["motions"][0]
        o = m0["obstacles"][0]
        assert (
            o["start_gap_mm"] == o["end_gap_mm"] == 80
            and o["contact_interval_mm"] == [80, 120]
            and abs(o["swept_overlap_mm3"] - 2000) < 1e-6
        )
        print(
            "04",
            m0["id"],
            o["obstacle_id"],
            o["contact_interval_mm"],
            o["swept_overlap_mm3"],
        )
        assert rev.locator("option[value=approve]").is_disabled()
        shot(rev, ".readiness", "blocked")
        rev.locator(".frozen a").filter(has_text="Inspect obstacle").first.press(
            "Enter"
        )
        expect(rev.locator("canvas[data-visible]")).to_be_visible()
        expect(rev.locator(".readout")).to_contain_text(o["obstacle_id"])
        button(rev, "Return to comparison").press("Enter")
        expect(rev.locator(".readiness")).to_contain_text("Approval blocked")
        decide(rev, blocked, "request_changes")
        original = download(rev, blocked, 1)
        corrected = upload(m, design(30), k, ui=True)
        new = bundle(corrected["id"])
        cm = new["snapshot"]["motions"][0]
        assert cm["obstacles"][0]["minimum_gap_mm"] == 10 and cm["outcome"] == "clear"
        view(rev, new)
        expect(rev.locator(".decisions")).to_contain_text("Pending review")
        rev.get_by_label("Baseline evaluation", exact=True).select_option(blocked["id"])
        rev.get_by_text("Open selected scope").press("Enter")
        expect(rev.locator(".comparison table")).to_contain_text("Resolved")
        rev.get_by_label("Change filter", exact=True).select_option("Resolved")
        expect(rev.locator(".comparison table")).to_contain_text("Minimum gap 10 mm")
        rev.reload()
        expect(rev.get_by_label("Change filter", exact=True)).to_have_value("Resolved")
        shot(rev, ".comparison", "comparison")
        rev.locator(".comparison a").filter(has_text="Inspect obstacle").last.press(
            "Enter"
        )
        expect(rev.locator(".readout")).to_contain_text(cm["id"])
        rev.go_back()
        expect(rev.get_by_label("Change filter", exact=True)).to_have_value("Resolved")
        fit(rev)
        rev.set_viewport_size({"width": 390, "height": 844})
        shot(rev, ".readiness", "mobile")
        decide(rev, new, "approve")
        shot(rev, ".decisions", "approved")
        shot(rev, ".exports", "report")
        approved = download(rev, new, 1)
        rev.get_by_label("Baseline evaluation", exact=True).focus()
        rev.keyboard.press("Home")
        rev.get_by_text("Open selected scope").press("Enter")
        expect(rev.locator(".comparison table")).to_have_count(0)
        rev.get_by_label("Baseline evaluation", exact=True).select_option(blocked["id"])
        rev.get_by_text("Open selected scope").press("Enter")
        expect(rev.locator(".comparison table")).to_contain_text("Resolved")
        rev.locator(".comparison a").filter(has_text="Inspect obstacle").last.press(
            "Enter"
        )
        expect(rev.locator(".readout")).to_contain_text(cm["id"])
        button(rev, "Return to comparison").press("Enter")
        expect(rev.locator(".comparison table")).to_contain_text("Resolved")
        rev.set_viewport_size({"width": 1366, "height": 768})
        decide(rev, new, "reject")
        assert download(rev, new, 1) == approved
        rule(m, "installation", 15, policy)
        failed = bundle(corrected["id"], True)
        view(rev, failed, new)
        expect(rev.locator(".comparison table")).to_contain_text("Criteria changed")
        expect(rev.locator(".comparison table")).to_contain_text("0 mm")
        expect(rev.locator(".frozen")).to_contain_text("deficit 5 mm")
        assert not rows(failed)
        print(
            "05 11 changed margin",
            new["id"],
            failed["id"],
            failed["snapshot"]["motions"][0]["obstacles"][0]["deficit_mm"],
        )
        spec(
            corrected["id"],
            "installation",
            None,
            direction=[1, 0, 0],
            travel=50,
            from_destination=True,
            previous=cm["spec_id"],
        )
        changed = bundle(corrected["id"], True)
        view(rev, changed, failed)
        expect(rev.locator(".comparison table")).to_contain_text("Route changed")
        print("06 route only", changed["id"])
        control("restart")
        for before, hashes in [(blocked, original), (new, approved)]:
            view(rev, before)
            assert api(rev, B(before)) == before
            assert download(rev, before, 1) == hashes
            assert not rev.get_by_label("Disposition", exact=True).count()
        assert [e["decision"] for e in rows(new)] == ["approve", "reject"]
        assert api(eng, B(changed)) == changed
        print(
            "20 21 historical HTML and static/motion JSON identical after later decision, policy and PG restart"
        )

    def cases():
        def minimum(v):
            api(owner, root, "PATCH", data={"minimum": v})

        minimum(100)
        go(owner, root)
        show(owner, "Create your first model")
        expect(owner.locator(".rate")).to_have_count(0)
        assert api(owner, root + "/dashboard")["counts"]["binary_denominator"] == 0
        m = model()
        r = upload(m, 110, minimum=100)
        k = r["id"]
        t = r["parts"][0]["id"]
        spec(k, "maintenance", t)
        partial = bundle(k, True)
        view(owner, partial)
        expect(owner.locator(".review")).to_contain_text("1 of 1 passed")
        expect(owner.locator(".review")).to_contain_text(
            "incomplete or review required"
        )
        go(owner, root)
        show(owner, "100%")
        show(owner, "Some checks are incomplete")
        rule(m, "removal")
        for length in [12, 150]:
            spec(k, "removal", t, direction=[1, 0, 0], travel=length)
        totals = bundle(k, True)
        counts = api(owner, root + "/dashboard")["counts"]
        assert counts["states"] == {"passed": 2, "failed": 1, "incomplete": 1}
        assert (
            counts["binary_denominator"] == 3
            and abs(counts["pass_rate"] - 200 / 3) < 1e-6
        )
        view(eng, totals)
        show(eng, "2 of 3 passed")
        go(owner, root)
        show(owner, "Checks with a pass or fail result: 3")
        show(owner, "Some checks are incomplete")
        print("14", totals["id"], counts)
        m = model()
        a = upload(m, 65, minimum=100)
        first = bundle(a["id"])
        b = upload(m, 110, a["id"], 100)
        corrected = bundle(b["id"])
        view(eng, corrected, first)
        table = eng.locator(".comparison table")
        for value in ["+45 mm", "35 mm", "spare 10 mm", "provisional", "Resolved"]:
            expect(table).to_contain_text(value)
        pressLink = eng.locator(".comparison table a").first
        pressLink.press("Enter")
        expect(eng.locator(".readout")).to_contain_text("Deficit 35 mm")
        eng.go_back()
        expect(table).to_contain_text("+45 mm")
        eng.go_forward()
        expect(eng.locator(".readout")).to_contain_text("Gap 65 mm")
        eng.go_back()
        expect(table).to_contain_text("+45 mm")
        shot(eng, ".comparison", "clearance")
        print("02", first["id"], corrected["id"], "provisional +45 mm")
        for bad in [
            path(corrected, totals),
            path(corrected).replace(m, totals["model_id"]),
            path(corrected).replace(corrected["run_id"], first["run_id"]),
            path(corrected, corrected),
        ]:
            eng.goto(base + "/?bad=" + uid() + "#" + bad)
            show(eng, "Resource unavailable")
            assert not eng.locator(".review").count()
        print(
            "01 incompatible parents, foreign model, reversed and mixed identifiers denied"
        )
        minimum(60)
        changed = bundle(a["id"], True)
        view(owner, changed, first)
        for value in [
            "Criteria changed",
            "0 mm",
            "spare 5 mm",
            "Minimum 100 mm",
            "Minimum 60 mm",
        ]:
            expect(owner.locator(".comparison table")).to_contain_text(value)
        assert first["run_id"] != changed["run_id"]
        raw = path(changed).split("&bundle=")[0] + "&base=" + first["run_id"]
        go(owner, raw)
        expect(owner.locator(".comparison table")).to_contain_text("Criteria changed")
        print("03 same revision runs", first["run_id"], changed["run_id"])
        minimum(100)

        def blocked(b, states):
            view(rev, b)
            assert rev.locator("option[value=approve]").is_disabled()
            assert states.issubset({x["state"] for x in b["snapshot"]["checks"]})
            submit(rev, b, code=409)
            print("08", b["id"], [x["state"] for x in b["snapshot"]["checks"]])

        m = model()
        designate(m)
        raw = upload(m, -5, minimum=100)
        k = raw["id"]
        t = raw["parts"][0]["id"]
        for angle in [0, 15]:
            spec(k, "removal", t, direction=[1, 0, 0], travel=5, rotation_degrees=angle)
        bad = bundle(k, True)
        blocked(bad, {"failed", "incomplete", "unsupported"})
        decide(rev, bad, "request_changes")
        download(rev, bad, 1)
        m = model()
        designate(m)
        k = upload(m, assembly([(uid(), box(0)), (uid(), box(20))]), minimum=100)["id"]
        blocked(bundle(k), {"review"})
        for n, kind in [
            ("install_narrow", "installation"),
            ("remove_blocked", "removal"),
            ("remove_clear", "removal"),
            ("service_clear", "maintenance"),
            ("tool_clear", "tool"),
        ]:
            m = model()
            row = upload(
                m,
                (ROOT / "tests/B03_Reference/step" / (n + ".step")).read_bytes(),
                minimum=100,
            )
            rule(m, kind)
            arg = {
                "removal": {"direction": [1, 0, 0], "travel": 90},
                "installation": {
                    "direction": [1, 0, 0],
                    "travel": 200,
                    "from_destination": True,
                },
                "maintenance": {
                    "envelope": {
                        "shape": "box",
                        "origin": [20, 0, 0],
                        "size": [25, 20, 20],
                    }
                },
                "tool": {
                    "envelope": {
                        "shape": "cylinder",
                        "origin": [20, 10, 10],
                        "rotation": [[0, 0, 1], [1, 0, 0], [0, 1, 0]],
                        "radius": 5,
                        "length": 25,
                    }
                },
            }[kind]
            spec(row["id"], kind, row["parts"][0]["id"], **arg)
            result = bundle(row["id"], True)
            view(eng, result)
            obs = next(
                x
                for x in result["snapshot"]["motions"][0]["obstacles"]
                if x["role"] == "obstacle"
            )
            expected = {
                "install_narrow": "72.125",
                "remove_blocked": "First contact travel 65 mm",
                "remove_clear": "Minimum gap 20 mm",
                "service_clear": "Minimum gap 6 mm",
                "tool_clear": "Minimum gap 11 mm",
            }[n]
            expect(eng.locator(".frozen")).to_contain_text(expected)
            if n == "install_narrow":
                expect(eng.locator(".frozen")).to_contain_text("73.375")
            print(
                "06",
                n,
                result["id"],
                obs["minimum_gap_mm"],
                obs["first_contact_mm"],
                obs["contact_interval_mm"],
            )
        from test_identity import fixture

        file = folder / "nested.step"
        fixture(file)
        m = model()
        designate(m)
        r = upload(m, file.read_bytes(), minimum=100)
        k = r["id"]
        t = r["parts"][0]["id"]
        rule(m, "removal")
        spec(k, "removal", t, frame="local", direction=[1, 0, 0], travel=15)
        before = bundle(k, True)
        new = upload(
            m, assembly([(uid(), box(0)), (uid(), box(70)), (uid(), box(25))]), k, 100
        )
        pending = bundle(new["id"])
        view(rev, pending, before)
        show(rev, "Unresolved")
        expect(rev.locator(".comparison table")).to_contain_text("Incomplete")
        u = R(k) + "/events"
        proposal = post(
            u,
            {
                "occurrence_id": t,
                "target_revision": new["id"],
                "target_id": new["parts"][0]["id"],
                "reason": "Fixture link",
                "source": "Test",
            },
            201,
            eng,
        )
        post(
            u + "/" + proposal["id"] + "/decisions",
            {"state": "confirmed", "reason": "Manual mapping"},
            200,
            rev,
        )
        after = bundle(new["id"], True)
        assert len(after["snapshot"]["motions"][0]["obstacles"]) == 2
        view(rev, after, before)
        show(rev, "Unmatched")
        removed = upload(
            m, assembly([(uid(), box(300)), (uid(), box(550))]), new["id"], 100
        )
        orphan = bundle(removed["id"])
        view(rev, orphan, after)
        show(rev, "Unresolved")
        expect(rev.locator(".comparison table")).to_contain_text("Incomplete")
        print("07", pending["id"], proposal["id"], after["id"], orphan["id"])

    def guards():
        viewer, other, wrong, outside = account(), account(), account(), account()
        for q in (other, wrong):
            grant(q, "reviewer")
        grant(viewer, "viewer")
        m = model()
        r = upload(m, 110)
        k = r["id"]
        spec(k, "removal", r["parts"][0]["id"], direction=[1, 0, 0], travel=5)
        rule(m, "removal")
        b = bundle(k, True)
        designate(m)
        designate(model(), wrong)
        print("09 17 scope", b["id"])
        for role, q in [
            ("owner", owner),
            ("engineer", eng),
            ("designated", rev),
            ("undesignated", other),
            ("wrong", wrong),
            ("viewer", viewer),
        ]:
            view(q, b)
            assert q.get_by_label("Disposition", exact=True).count() == int(q == rev)
            assert button(q, "Static JSON").count() == int(q != viewer)
            if q != rev:
                submit(q, b, code=403)
            for url in files(b, 0):
                assert q.request.get(base + "/api" + url).status == (
                    403 if q == viewer else 200
                )
            source = q.request.get(base + "/api/revisions/" + k + "/source").status
            assert source == (200 if q in (eng, owner) else 403)
            for u in ["/audit", "/designations"]:
                assert q.request.get(base + "/api" + root + u).status == (
                    403 if q in [eng, viewer] else 200
                )
            print(
                role,
                "export",
                403 if q == viewer else 200,
                "STEP",
                source,
                "review controls",
                q == rev,
            )
        for url in [*files(b, 0), root + "/audit", B(b) + "/decisions"]:
            assert outside.request.get(base + "/api" + url).status in [403, 404]
        outside.goto(base + "/#" + path(b))
        show(outside, "Resource unavailable")
        assert not outside.locator(".review").count()
        assert (
            rev.request.post(
                base + "/api" + B(b) + "/decisions",
                data={
                    "decision": "approve",
                    "reason": "Missing token",
                    "request_key": uid(),
                },
            ).status
            == 403
        )
        assert not rows(b)
        designate(m, other)
        view(other, b)
        prepare(other, "reject")
        prepare(rev, "approve")
        with rev.expect_response("**/decisions") as pending:
            press(rev, "Confirm decision")
        assert pending.value.status == 200
        press(other, "Confirm decision")
        done(other, "Conflict")
        expect(other.locator(".decisions")).to_contain_text("approve")
        assert len(rows(b)) == 1
        print("12 competing browser drafts", rows(b)[0]["id"])

        def lost(route):
            response = route.fetch()
            assert response.status == 200
            route.abort("connectionclosed")

        view(rev, b)
        prepare(rev, "reject")
        rev.route("**/decisions", lost, times=1)
        press(rev, "Confirm decision")
        done(rev, "Result unconfirmed")
        expect(rev.locator(".decisions")).to_contain_text("v2")
        assert len(rows(b)) == 2
        print("12 lost after commit", rows(b)[1]["id"])
        prepare(rev, "approve")
        designate(m, rev, False)
        press(rev, "Confirm decision")
        done(rev, "Access or designation changed")
        assert not rev.get_by_label("Disposition", exact=True).count()
        assert len(rows(b)) == 2
        view(other, b)
        prepare(other, "request_changes")
        api(owner, root, "PATCH", data={"minimum": 52})
        press(other, "Confirm decision")
        done(other, "Conflict")
        assert len(rows(b)) == 2
        print("12 18 rejected stale and revoked")
        for _ in range(103):
            owner.request.get(base + "/api" + B(b) + "/report?decision_version=1")
        view(owner, b)

        def pageids():
            return owner.locator("[data-event]").evaluate_all(
                "xs=>xs.map(x=>Number(x.dataset.event))"
            )

        events = api(owner, root + "/audit")
        assert pageids() == [x["id"] for x in events] and len(events) == 100
        shot(owner, ".audit article:first-of-type", "audit-event")
        owner.locator(".audit").evaluate("e=>e.scrollIntoView()")
        owner.screenshot(path=ev / "audit.png")
        press(owner, "Next events")
        after = api(owner, root + "/audit?after=" + str(events[-1]["id"]))
        assert pageids() == [x["id"] for x in after]
        print(
            "13 audit order",
            events[0]["id"],
            events[-1]["id"],
            after[-1]["id"],
            len(after),
        )
        downloads = []
        owner.on("download", lambda d: downloads.append(d.suggested_filename))
        for mime, body in [
            ("text/html", "<html>login</html>"),
            ("application/json", "{}"),
        ]:

            def invalid(route, mime=mime, body=body):
                route.fulfill(status=200, content_type=mime, body=body)

            owner.route("**/report?*", invalid, times=1)
            press(owner, "Download HTML report")
            done(owner, "Service unavailable")
            assert not downloads
        owner.context.set_offline(True)
        show(owner, "Connection unavailable")
        assert not owner.locator(".review").count()
        owner.context.set_offline(False)
        press(owner, "Retry")
        expect(owner.locator(".review")).to_be_visible()
        assert not downloads
        print("17 19 offline recovery, simulated SPA and JSON failures no downloads")

        def delay(q):
            q.evaluate("""()=>{
            window.release=null
            const f=window.fetch
            window.fetch=async(...args)=>{
            const response=await f(...args)
            if(String(args[0]).includes('/report?')){
              window.fetch=f
              const copy=new Response(await response.arrayBuffer(),{headers:response.headers})
              await new Promise(ok=>window.release=ok)
              return copy
            }
            return response
            }}""")
            press(q, "Download HTML report")
            q.wait_for_function("!!window.release")

        delay(owner)
        new = post("/projects", {"name": "Separate", "minimum": 10})
        owner.evaluate("id=>location.hash='/projects/'+id", new["id"])
        show(owner, "Separate")
        owner.evaluate("release()")
        owner.wait_for_timeout(300)
        assert not downloads and not owner.locator(".review").count()
        view(eng, b)
        eng.on("download", lambda d: downloads.append(d.suggested_filename))
        delay(eng)
        grant(eng, "viewer")
        eng.evaluate("release()")
        done(eng, "Access changed")
        assert not downloads
        view(other, b)
        other.on("download", lambda d: downloads.append(d.suggested_filename))
        with store.connect(target, mode="protected") as db:
            db.execute("UPDATE sessions SET expires=now() WHERE user_id=%s", (ids[4],))
        press(other, "Download HTML report")
        expect(other.get_by_label("Username")).to_be_visible()
        assert not downloads
        view(owner, b)
        tab = owner.context.new_page()
        tab.goto(base)
        expect(tab.locator(".work")).to_be_visible()
        delay(owner)
        press(tab, "Sign out")
        expect(owner.get_by_label("Username")).to_be_visible()
        owner.evaluate("release()")
        owner.wait_for_timeout(300)
        assert not downloads
        print(
            "17 18 held report aborted on switch, revocation and cross-tab logout. Expired session cleared."
        )

    def race():
        other = account()
        grant(other, "reviewer")
        m = model()
        b = bundle(upload(m, 110)["id"])
        statuses = []

        def record(res):
            if res.request.method == "POST" and res.url.endswith("/decisions"):
                statuses.append(res.status)

        for q, action in [(rev, "approve"), (other, "reject")]:
            designate(m, q)
            view(q, b)
            prepare(q, action)
            q.on("response", record)
            q.evaluate("""()=>{
              const native=fetch;
              window.startRequest=null;
              window.fetch=async(...args)=>{
                if(args[1]?.method==="POST"&&String(args[0]).endsWith("/decisions")){
                  window.fetch=native
                  await new Promise(ok=>window.startRequest=ok)
                }
                return native(...args)
              }
            }""")
            button(q, "Confirm decision").press("Enter")
            q.wait_for_function("!!window.startRequest")
        import time

        release = int(time.time() * 1000) + 1200
        for q in (rev, other):
            q.evaluate(
                "t=>{setTimeout(window.startRequest, Math.max(0,t-Date.now()))}",
                release,
            )
        for q in (rev, other):
            expect(q.locator(".decisions")).to_contain_text("v1")
        assert sorted(statuses) == [200, 409] and len(rows(b)) == 1
        assert (
            sum("Conflict" in q.locator(".updates").inner_text() for q in (rev, other))
            == 1
        )
        print(
            "12 overlapping confirmation requests", statuses, b["id"], rows(b)[0]["id"]
        )
        prepare(rev, "request_changes")
        rev.evaluate("""()=>{
            const native=fetch
            window.release=null
            window.fetch=async(...args)=>{
              const r=await native(...args)
              if(args[1]?.method==="POST"&&String(args[0]).endsWith("/decisions")){
                window.fetch=native
                const copy=new Response(await r.arrayBuffer(),{headers:r.headers,status:r.status})
                await new Promise(ok=>window.release=ok)
                return copy
              }
              return r
            }
        }""")
        press(rev, "Confirm decision")
        rev.wait_for_function("!!window.release")
        assert len(rows(b)) == 2
        tab = rev.context.new_page()
        tab.goto(base)
        expect(tab.locator(".work")).to_be_visible()
        press(tab, "Sign out")
        expect(rev.get_by_label("Username")).to_be_visible()
        rev.evaluate("release()")
        rev.wait_for_timeout(200)
        assert (
            not rev.locator(".review").count()
            and b["id"] not in rev.locator("body").inner_text()
        )
        assert len(rows(b)) == 2
        print(
            "18 delayed committed decision after cross-tab sign out ignored",
            rows(b)[-1]["id"],
        )

    {"race": race, "story": story, "cases": cases, "guards": guards}[sys.argv[2]]()
    assert not errors and not calls
    print("PASS", sys.argv[2], "no page errors or AI calls")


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
    print("F04 PASS")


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
