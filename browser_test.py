"""Use a disposable warehouse for desktop ordering and mobile review."""
from pathlib import Path
import os
import socket
import tempfile
from threading import Thread
import time

from playwright.sync_api import expect, sync_playwright
import uvicorn

from app import create_app


def smoke(page):
    expect(page.locator("#save")).to_be_disabled()
    page.get_by_label("Item 4").select_option("C43")
    page.get_by_text("Reserve stock").click()
    expect(page.locator("#status")).to_contain_text("EY-204 reserved")
    with page.expect_download() as response:
        page.get_by_text("Download CSV").click()
    assert "EY-204,East Yard,C43,6,bag" in Path(response.value.path()).read_text()
    page.on("dialog", lambda dialog: dialog.accept())
    page.get_by_role("button", name="Release", exact=True).click()
    expect(page.locator("#history")).to_contain_text("Released")
    page.get_by_label("Materials").fill("99 bags opc 43")
    page.get_by_text("Check catalog").click()
    expect(page.locator("#badge")).to_have_text("Stock shortage")
    expect(page.locator("#save")).to_be_disabled()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, socket.socket() as sock, sync_playwright() as p:
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(create_app(Path(tmp)), log_level="error"))
        worker = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        worker.start()
        for _ in range(100):
            if server.started:
                break
            time.sleep(.05)
        browser = p.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH"))
        try:
            for width in [1260, 390]:
                page = browser.new_page(viewport={"width": width, "height": 880})
                page.goto(f"http://127.0.0.1:{sock.getsockname()[1]}")
                expect(page.locator(".line")).to_have_count(4)
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                if width == 1260:
                    page.screenshot(path="preview.png", full_page=True)
                else:
                    page.get_by_label("Materials").fill("4 pcs 12mm screws")
                    page.get_by_text("Check catalog").click()
                    expect(page.locator("#lines")).to_contain_text("No close match")
                    expect(page.locator("#save")).to_be_disabled()
                if width == 1260:
                    smoke(page)
                page.close()
            print("Desktop reservation and mobile lookup passed.")
        finally:
            browser.close()
            server.should_exit = True
            worker.join(5)
