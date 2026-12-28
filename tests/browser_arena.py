"""Exercise the installed diagnosis studio with the real loopback Lab and Chrome.

Run from the checkout with Playwright installed. Use --screenshots DIRECTORY
to retain the public-seed views for inspection. No devices or credentials.
"""

import argparse
import json
from pathlib import Path
from threading import Thread

from playwright.sync_api import expect, sync_playwright

from instrumentzero.arena.simulator import make_case
from instrumentzero.arena.trial import ALL_POLICIES, studio
from instrumentzero.arena.verification import verify_workspace
from instrumentzero.server import make_server


def capture(page, directory, name):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert page.locator("#chart").evaluate(
        """chart => [...chart.querySelectorAll('circle')].every(
            c => Number.isFinite(Number(c.getAttribute('cx'))) &&
                 Number.isFinite(Number(c.getAttribute('cy'))))"""
    )
    if directory:
        page.screenshot(path=directory / (name + ".png"), full_page=True)


def export(page):
    with page.expect_download() as saved:
        page.locator("#download").click()
    payload = json.loads(saved.value.path().read_text())
    assert payload["evidence"] == "simulation"
    assert verify_workspace(payload)["verified"]
    assert payload["response"] == studio(payload["request"])
    assert len(payload["choices"]) == len(payload["response"]["records"])
    return payload


def ready(page):
    expect(page.locator("#workspace")).to_have_attribute("aria-busy", "false", timeout=30000)
    expect(page.locator("#feedback")).to_be_hidden()


def score(page):
    page.locator("#auto").click()
    expect(page.locator("#suggestion")).to_have_text("Ready to score", timeout=45000)
    ready(page)
    expect(page.locator("#verdict")).to_be_hidden()
    assert export(page)["response"]["result"] is None
    page.locator("#finish").click()
    expect(page.locator("#verdict")).to_be_visible()
    ready(page)
    return export(page)


def check(browser, url, width, directory):
    page = browser.new_page(viewport={"width": width, "height": 940}, reduced_motion="reduce")
    page.set_default_timeout(20000)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(url + "/arena")
    expect(page.locator("#trial")).to_contain_text("Seed 42 · Condition hidden")
    ready(page)
    expect(page.locator("#diagnosis")).to_have_text("Unresolved")
    expect(page.locator("#chart .point")).to_have_count(3)
    expect(page.locator("#remaining")).to_have_text("44 s left")
    capture(page, directory, "opening-" + str(width))
    initial = export(page)
    assert initial["request"]["actions"] == ["zero", "mid", "high"]
    assert initial["response"]["result"] is None
    assert "truth" not in json.dumps(initial)
    assert set(page.locator("#policy option").evaluate_all("opts => opts.map(o => o.value)")) == set(
        ALL_POLICIES
    )

    # An unrelated reply must leave the previous completed state exportable.
    def wrong_seed(route):
        data = route.request.post_data_json
        route.fulfill(json={**studio(data), "seed": 1})

    page.route(url + "/api/arena", wrong_seed, times=1)
    page.locator("#step").click()
    expect(page.locator("#feedback")).to_be_visible()
    expect(page.locator("#error")).to_contain_text("does not match")
    assert export(page) == initial
    page.locator("#retry").click()
    expect(page.locator("#records tr")).to_have_count(4)
    ready(page)
    page.locator("#step").click()
    expect(page.locator("#records tr")).to_have_count(5)
    ready(page)
    expect(page.locator("#diagnosis")).to_have_text("Mount")

    # The selected log row, mechanical path and highlighted point must agree.
    page.locator("#records button").nth(2).press("Enter")
    expect(page.locator("#record-id")).to_have_text("Step 3")
    expect(page.locator("#comparison")).to_contain_text("Step 3")
    page.locator("#inspection summary").click()
    expect(page.locator("#provenance")).to_contain_text("Opening sequence")
    assert len(page.locator("#samples").inner_text().split(",")) == 4
    page.locator("#inspection summary").click()
    capture(page, directory, "diagnosis-" + str(width))
    page.locator("#view").select_option("difference")
    expect(page.locator("#chart")).to_have_accessible_name(
        "Difference from nominal in millimetres by force in newtons. 3 readings. Nominal travel is 13.5 millimetres per newton. Values are in the trial log."
    )
    capture(page, directory, "deviation-" + str(width))

    first = score(page)
    result = first["response"]["result"]
    assert result["correct"] and result["truth"] == "mount" and result["score"] > 85
    assert first["response"]["spent_s"] <= 60
    expect(page.locator("#truth")).to_have_text("Mount")
    expect(page.locator("#check")).to_contain_text("N/m")
    capture(page, directory, "score-" + str(width))
    page.locator("#reset").click()
    expect(page.locator("#trial")).to_contain_text("Condition hidden")
    ready(page)
    expect(page.locator("#truth")).to_be_empty()
    assert export(page) == initial
    assert score_after_reset(page) == first

    page.locator("#again").click()
    seed = next(i for i in range(200) if make_case(i).condition == "unresolved")
    page.locator("#seed").fill(str(seed))
    page.locator("#prefill").uncheck()
    page.locator("#setup button[type=submit]").click()
    expect(page.locator("#record-id")).to_have_text("At rest")
    ready(page)
    expect(page.locator("#chart .point")).to_have_count(0)
    expect(page.locator("#interpretation")).to_contain_text("starting probabilities")
    page.locator("#manual summary").click()
    expect(page.locator('#action option[value="mount"]')).to_be_disabled()
    expect(page.locator('#action option[value="reference"]')).to_be_disabled()
    page.locator("#action").select_option("revise")
    page.locator("#apply").click()
    expect(page.locator("#records tr")).to_have_count(1)
    ready(page)
    expect(page.locator('#action option[value="revise"]')).to_be_disabled()
    page.locator("#policy").select_option("fixed")
    ready(page)
    assert export(page)["choices"] == ["manual"]
    ambiguous = score(page)
    assert ambiguous["response"]["result"]["truth"] == "unresolved"
    assert ambiguous["response"]["estimate"]["stiffness_n_m"] is None
    expect(page.locator("#actual")).to_have_text("—")
    capture(page, directory, "ambiguous-" + str(width))
    page.locator("#again").click()
    page.locator("#seed").fill("42")
    page.locator("#kind").select_option("carryover")
    page.locator("#prefill").uncheck()
    page.locator("#setup button[type=submit]").click()
    expect(page.locator("#trial")).to_contain_text("Drift and previous load")
    ready(page)
    page.locator("#policy").select_option("bracket")
    expect(page.locator("#history")).to_be_visible()
    ready(page)
    follow = score(page)
    assert follow["request"]["kind"] == "carryover"
    assert follow["request"]["actions"][:3] == ["zero", "high", "zero"]
    assert follow["response"]["estimate"]["rank"] == 7
    capture(page, directory, "bracket-" + str(width))
    page.locator("#compare").click()
    expect(page.locator("#results details")).to_have_count(len(ALL_POLICIES), timeout=40000)
    page.locator("#results summary").nth(1).click()
    expect(page.locator("#results details p").nth(1)).to_contain_text("Zero load")
    assert page.locator("#comparison-dialog").evaluate("e => e.scrollWidth <= e.clientWidth")
    capture(page, directory, "compare-" + str(width))
    page.locator("#dismiss").click()
    page.locator("#new").click()

    def attach(payload):
        page.locator("#file").set_input_files(
            {"name": "saved.json", "mimeType": "application/json", "buffer": json.dumps(payload).encode()}
        )

    attach({**initial, "choices": []})
    expect(page.locator("#open-status")).to_contain_text("Cannot reopen")
    attach(initial)
    expect(page.locator("#setup")).not_to_be_visible()
    expect(page.locator("#remaining")).to_have_text("44 s left")
    ready(page)
    assert export(page) == initial
    assert not errors, errors
    page.close()
    print(f"Checked reset, score, export, recovery and ambiguity at {width}px")


def score_after_reset(page):
    # Pause is available even while the next replay is pending.
    page.locator("#auto").click()
    page.get_by_role("button", name="Pause", exact=True).click()
    ready(page)
    expect(page.locator("#auto")).to_have_text("Run policy")
    return score(page)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=False)
    with make_server(0, Path(__file__).parents[1] / "data") as lab:
        thread = Thread(target=lab.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as playwright:
                chrome = playwright.chromium.launch(channel="chrome")
                try:
                    for viewport in (1440, 390, 320):
                        check(chrome, f"http://127.0.0.1:{lab.server_port}", viewport, args.screenshots)
                finally:
                    chrome.close()
        finally:
            lab.shutdown()
            thread.join(timeout=5)
