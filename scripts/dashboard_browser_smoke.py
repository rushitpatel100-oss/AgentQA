from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import socket, time, os, shutil
import uvicorn
from playwright.sync_api import sync_playwright
from agentqa.dashboard.app import create_dashboard

root=Path(__file__).resolve().parents[1]
output=Path(os.environ.get("AGENTQA_BROWSER_OUTPUT", "runs/dashboard_browser_smoke"))
output.mkdir(parents=True, exist_ok=True)
with TemporaryDirectory(prefix="agentqa-browser-") as tmp:
    sock=socket.socket();sock.bind(("127.0.0.1",0));port=sock.getsockname()[1];sock.close()
    server=uvicorn.Server(uvicorn.Config(create_dashboard(tmp,root/"reports"),host="127.0.0.1",port=port,log_level="error"))
    t=Thread(target=server.run,daemon=True);t.start()
    for _ in range(100):
        if server.started:break
        time.sleep(.05)
    assert server.started
    errors=[]
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path=os.environ.get("AGENTQA_CHROMIUM"),headless=True,args=["--no-sandbox"])
            page=browser.new_page(viewport={"width":1440,"height":1000},device_scale_factor=1)
            page.set_default_timeout(7000)
            page.on("pageerror",lambda err:errors.append(str(err)))
            page.goto(f"http://127.0.0.1:{port}/")
            page.get_by_role("heading",name="QA command center").wait_for()
            page.get_by_text("17/17",exact=True).wait_for()
            page.screenshot(path=str(output/"overview.png"),full_page=False)
            print("Overview rendered",flush=True)
            page.locator('[data-view="qa"]').click()
            page.get_by_text("Full eligible refund",exact=True).first.wait_for()
            page.get_by_role("button",name="Inspect →").first.click()
            page.get_by_role("dialog").get_by_text("VERIFIED",exact=True).wait_for()
            page.get_by_role("button",name="Assertions",exact=True).click()
            page.get_by_text("PASS ·",exact=False).first.wait_for()
            page.get_by_role("button",name="State changes").click()
            page.get_by_text("refund_ledger",exact=True).first.wait_for()
            page.screenshot(path=str(output/"inspector.png"))
            page.get_by_role("button",name="Close evidence").click()
            print("Evidence inspector and row state diff passed",flush=True)
            page.locator('[data-view="chaos"]').click()
            page.get_by_role("heading",name="Matched recovery").wait_for()
            page.get_by_role("button",name="Inspect →").first.wait_for()
            page.get_by_role("combobox",name="Filter category").select_option("resilient")
            page.get_by_role("searchbox").fill("CH-EXEC-ROLLBACK")
            assert "1 of 26" in page.locator(".table-count").inner_text()
            page.get_by_role("button",name="Inspect →").click()
            page.get_by_role("button",name="Fault proof").click()
            page.get_by_text("before_commit",exact=False).first.wait_for()
            page.get_by_role("button",name="Close evidence").click()
            print("Fault proof and filters passed",flush=True)
            page.locator('[data-view="mutation"]').click()
            page.get_by_role("heading",name="Mutation score").wait_for()
            page.get_by_role("combobox",name="Evidence source").select_option("archive-mutation")
            page.get_by_role("heading",name="Oracle challenge sensitivity").wait_for()
            print("Mutation source switch passed",flush=True)
            page.locator('[data-view="planner"]').click()
            page.get_by_role("heading",name="Generate proposals").wait_for()
            page.get_by_role("spinbutton",name="Candidate budget").fill("2")
            page.get_by_role("button",name="Generate proposals").click()
            page.get_by_text("2 proposed",exact=False).wait_for()
            page.screenshot(path=str(output/"planner.png"))
            page.get_by_role("checkbox",name="Approve",exact=False).first.check()
            page.get_by_role("textbox",name="Reviewer name").fill("Browser smoke test")
            page.get_by_role("button",name="Approve selected").click()
            page.get_by_role("button",name="Execute approved").wait_for()
            page.get_by_role("button",name="Execute approved").click()
            page.get_by_role("heading",name="Run history").wait_for()
            page.get_by_text("COMPLETED",exact=True).first.wait_for(timeout=20000)
            page.get_by_role("button",name="Open report →").click()
            page.get_by_role("heading",name="Approved workflow execution").wait_for()
            page.get_by_text("1/1 · 100%",exact=True).first.wait_for()
            print("Plan review + background execution + live evidence passed",flush=True)
            page.locator("#new-run").click()
            page.get_by_role("combobox",name="Case").select_option("QA-RF-001")
            page.get_by_role("button",name="Start experiment").click()
            page.get_by_role("heading",name="Run history").wait_for()
            page.get_by_text("COMPLETED",exact=True).nth(1).wait_for(timeout=20000)
            print("Live QA job passed",flush=True)
            page.set_viewport_size({"width":390,"height":844});page.locator('[data-view="overview"]').click()
            page.get_by_role("heading",name="QA command center").wait_for()
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"),"Mobile horizontal overflow"
            page.screenshot(path=str(output/"mobile.png"),full_page=False)
            print("Mobile responsive view passed",flush=True)
            browser.close()
        assert not errors,errors
    finally:
        server.should_exit=True;t.join(timeout=10)
