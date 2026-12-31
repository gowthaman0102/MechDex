"""Against a running MechDex instance with an isolated test database."""

import os
from pathlib import Path
from uuid import uuid4
import tempfile
from playwright.sync_api import sync_playwright, expect
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from fixture import fixture
import cadquery as cq

samples = Path(__file__).resolve().parents[1] / "backend" / "samples"
url = os.getenv("MECHDEX_TEST_BASE", "http://127.0.0.1:8000")


def snapshot(page, name):
    if folder := os.getenv("MECHDEX_SCREENSHOTS"):
        page.screenshot(path=str(Path(folder) / (name + ".png")), full_page=True)


with sync_playwright() as pw:
    browser = pw.chromium.launch(
        executable_path=os.getenv("MECHDEX_CHROMIUM"),
        args=[
            "--disable-gpu-compositing",
            "--enable-unsafe-swiftshader",
            "--use-gl=angle",
            "--use-angle=swiftshader",
        ],
    )
    page = browser.new_page(viewport={"width": 1440, "height": 940})
    errors = []
    page.on(
        "pageerror", lambda exc: (print("page error", exc), errors.append(str(exc)))
    )
    page.on(
        "console",
        lambda msg: print("console", msg.text[:150]) if msg.type == "error" else None,
    )
    page.set_default_timeout(110000)
    expect.set_options(timeout=110000)
    page.goto(url)

    def click(s):
        page.get_by_role("button", name=s, exact=True).click()

    def check(s):
        expect(page.get_by_text(s, exact=False).first).to_be_visible()

    def local(name):
        page.locator("input[type=file]").set_input_files(samples / name)

    check("New model")
    click("New model")
    page.locator("input[name=project]").fill("Service clearance " + uuid4().hex[:4])
    page.locator("input[name=model]").fill("Cover and pipe")
    page.locator("input[type=file]").set_input_files(
        {
            "name": "broken.step",
            "mimeType": "application/octet-stream",
            "buffer": b"not CAD",
        }
    )
    click("Validate and save R01")
    expect(page.get_by_role("alert")).to_be_visible()
    local("gap_65.step")
    click("Validate and save R01")
    expect(page.locator("dialog")).to_have_count(0)
    check("35 mm shortfall")
    expect(page.locator("h1")).to_contain_text("R01")
    canvas = page.locator("canvas")
    expect(canvas).to_be_visible()
    page.wait_for_function("document.querySelector('.measure').hasAttribute('x1')")
    snapshot(page, "baseline")
    original = page.locator(".measure").get_attribute("x1")
    canvas.hover()
    page.mouse.down()
    page.mouse.move(410, 291, steps=6)
    page.mouse.up()
    page.wait_for_function(
        "x=>document.querySelector('.measure').getAttribute('x1')!==x",
        arg=original,
        timeout=5000,
    )
    turned = page.locator(".measure").get_attribute("x1")
    canvas.hover()
    page.mouse.wheel(0, -100)
    page.wait_for_function(
        "x=>document.querySelector('.measure').getAttribute('x1')!==x",
        arg=turned,
        timeout=5000,
    )
    click("Fit model")
    click("Upload revision")
    local("gap_110.step")
    click("Validate and save R02")
    check("10 mm spare")
    check("+45 mm")
    check("Resolved")
    check("Pending review")
    snapshot(page, "revised")
    with page.expect_download() as evt:
        page.get_by_text("Evidence JSON").click()
    assert b'"gap":110' in evt.value.path().read_bytes()
    page.reload()
    check("10 mm spare")
    page.locator(".record button").filter(has_text="R01").click()
    check("35 mm shortfall")
    page.locator(".record button").filter(has_text="R02").click()
    check("+45 mm")
    page.set_viewport_size({"width": 390, "height": 844})
    snapshot(page, "mobile")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.set_viewport_size({"width": 1366, "height": 768})
    click("Upload revision")
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "triple.step"
        cq.Compound.makeCompound(
            fixture(65).Solids() + [cq.Solid.makeBox(20, 20, 20, (200, 20, 0))]
        ).exportStep(str(path))
        page.locator("input[type=file]").set_input_files(path)
        page.locator("input[name=minimum]").fill("90")
        click("Validate and save R03")
        check("Criteria changed")
        page.locator(".inspect select").select_option("1")
        check("Unmatched")
        click("Isolate pair")
        click("Show all")
        snapshot(page, "multi")
    assert not errors, errors
    print(
        "PASS Chromium",
        browser.version,
        "invalid upload recovery, real uploads, evidence, rotate/zoom, compare, history, mobile width, multi-solid selection, isolation, changed criteria",
    )
    browser.close()
