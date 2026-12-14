"""Check the installed Lab's recorded example in Chrome with no device access."""
from pathlib import Path
from threading import Thread

from playwright.sync_api import expect, sync_playwright

from instrumentzero.server import make_server


def check(browser, port, width):
    page = browser.new_page(viewport={"width": width, "height": 920}, reduced_motion="reduce")
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(f"http://127.0.0.1:{port}/")
    expect(page.locator("#source-badge")).to_contain_text("SYNTHETIC")
    if page.locator("#family-select").is_visible():
        page.locator("#family-select").select_option("acoustic")
    else:
        page.locator('[data-domain="acoustic"]').click()
    page.locator("#demo-button").click()
    support = page.locator("#wave-support")
    expect(support).to_contain_text("4 of 4 windows fitted", timeout=45000)
    expect(page.locator("#quantity-value")).to_have_text("440.21")
    expect(page.locator("#residual-chart")).to_have_accessible_name(
        "Recording over 27.2908 seconds. Absolute peak 0.779388 at sample 1925. "
        "Shaded analysis interval 0 to 10 seconds."
    )
    slider = page.locator("#wave-position")
    expect(slider).to_have_value("1")
    slider.press("Home")
    expect(slider).to_be_focused()
    expect(page.locator("#wave-reading")).to_contain_text("Samples 0–1637")
    slider.press("End")
    expect(page.locator("#wave-reading")).to_contain_text("1309958")
    assert slider.evaluate("s => getComputedStyle(s).outlineStyle !== 'none'")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not errors, errors
    page.close()
    print(f"Inspected the exact CC0 reference and both endpoint bins at {width}px")


if __name__ == "__main__":
    with make_server(0, Path(__file__).parents[1] / "data") as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as playwright:
                chrome = playwright.chromium.launch(channel="chrome")
                try:
                    for viewport in (390, 1280):
                        check(chrome, server.server_port, viewport)
                finally:
                    chrome.close()
        finally:
            server.shutdown()
            thread.join(timeout=5)
