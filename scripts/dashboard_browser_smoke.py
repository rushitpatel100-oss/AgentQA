"""Real-browser acceptance test with isolated local fixtures and screenshots."""
import re
import tempfile
import threading
import time
from pathlib import Path

import uvicorn
from playwright.sync_api import sync_playwright
from agentqa.dashboard.app import create_dashboard
from agentqa.dashboard.launcher import reserve_socket

ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / "runs" / "ui-browser"


def wait_heading(page, heading):
    page.get_by_role("heading", name=heading, exact=True, level=1).wait_for(timeout=30000)
    assert page.locator("main .message.error").count() == 0, page.locator("main").inner_text()


def no_page_overflow(page):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), page.url


def run(browser, url):
    page = browser.new_page(viewport={"width": 1440, "height": 1000}, device_scale_factor=1)
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.goto(url)
    wait_heading(page, "Quality overview")
    main = page.locator("main")
    assert all(value in main.inner_text() for value in ("15/15", "31/31", "11/11", "17/17", "Historical baseline"))
    assert "Portfolio Release" not in page.locator("body").inner_text()
    no_page_overflow(page)
    page.screenshot(path=ARTIFACTS / "overview-desktop.png", full_page=True)
    views = [
        ("overview", "Quality overview"), ("runs", "Run history"),
        ("qa", "Agent evaluation"), ("adversarial", "Adversarial testing"),
        ("chaos", "Resilience testing"), ("mutation", "Mutation testing"),
        ("modelbench", "Model benchmarks"), ("planner", "Test planning"),
        ("workflows", "Workflow evaluation"), ("ci", "Continuous QA"),
        ("monitoring", "Monitoring"), ("triage", "Defect triage"),
        ("learning", "Regression learning"), ("portfolio", "Integrated assurance"),
        ("release", "Release management"), ("deployment", "Deployment readiness"),
        ("performance", "Performance testing"), ("security", "Security testing"),
    ]
    for view, heading in views:
        page.locator(f'nav [data-view="{view}"]').click()
        wait_heading(page, heading)
        no_page_overflow(page)
        print(f"PASS view: {heading}", flush=True)
    page.locator('nav [data-view="qa"]').click()
    wait_heading(page, "Agent evaluation")
    page.locator("main .data-table").get_by_role("button", name=re.compile("^Inspect")).first.click()
    page.locator("#detail-content .tabs").wait_for(timeout=20000)
    page.get_by_role("button", name="Assertions", exact=True).click()
    assert "PASS" in page.locator("#detail-content").inner_text()
    page.screenshot(path=ARTIFACTS / "evidence-inspector.png")
    page.locator("#close-detail").click()
    page.locator("#new-run").click()
    page.locator("#job-dialog").wait_for()
    page.locator("#job-case").select_option("QA-RF-001")
    page.locator("#start-job").click()
    wait_heading(page, "Run history")
    page.locator("main").get_by_text("COMPLETED", exact=True).first.wait_for(timeout=30000)
    assert "PASS" in page.locator("main").inner_text()
    print("PASS live synthetic regression run", flush=True)
    page.locator('nav [data-view="overview"]').click()
    wait_heading(page, "Quality overview")
    page.screenshot(path=ARTIFACTS / "overview-after-run.png", full_page=True)

    mobile = browser.new_page(viewport={"width": 390, "height": 844},
                              is_mobile=True, device_scale_factor=1, has_touch=True)
    mobile.on("pageerror", lambda exc: errors.append(str(exc)))
    mobile.goto(url)
    wait_heading(mobile, "Quality overview")
    no_page_overflow(mobile)
    mobile.screenshot(path=ARTIFACTS / "overview-mobile.png", full_page=True)
    mobile.locator("#nav-toggle").click()
    mobile.locator('nav [data-view="portfolio"]').click()
    wait_heading(mobile, "Integrated assurance")
    assert mobile.locator("#nav-toggle").get_attribute("aria-expanded") == "false"
    no_page_overflow(mobile)
    assert not errors, errors
    print("PASS mobile navigation, responsive bounds and browser error checks", flush=True)


if __name__ == "__main__":
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="agentqa-browser-") as tmp, reserve_socket(8769) as sock:
        app = create_dashboard(Path(tmp) / "workspace", ROOT / "reports")
        port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, workers=1))
        thread = threading.Thread(target=lambda: server.run(sockets=[sock]), daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 20
            while not server.started and time.monotonic() < deadline:
                time.sleep(.05)
            assert server.started, "Dashboard startup failed"
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True)
                try:
                    run(browser, f"http://127.0.0.1:{port}/")
                finally:
                    browser.close()
        finally:
            server.should_exit = True
            thread.join(timeout=20)
            assert not thread.is_alive(), "Dashboard did not shut down"
