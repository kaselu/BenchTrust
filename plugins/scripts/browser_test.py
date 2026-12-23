"""Offline QA of the local demonstration using a fresh headless browser context."""

import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright


def exercise(page_path: Path, screenshot: Path) -> dict:
    """Click every state at desktop and narrow phone widths, with networking disabled."""
    with sync_playwright() as browser_api:
        browser = browser_api.chromium.launch(channel="msedge", headless=True)
        summary = []
        for width in [1280, 360]:
            page = browser.new_page(
                viewport={"width": width, "height": 880}, offline=True
            )
            errors = []
            page.on("pageerror", lambda exc, found=errors: found.append(str(exc)))
            page.goto(page_path.resolve().as_uri())
            page.set_default_timeout(3500)
            buttons = page.locator("#tabs button")
            assert buttons.count() == 4
            for index, code in enumerate(
                [
                    "METRIC_MISMATCH",
                    "METRIC_MISMATCH",
                    "CONDITION_UNMET",
                    "MISSING_EVIDENCE",
                ]
            ):
                buttons.nth(index).click()
                assert page.locator("#issue").inner_text() == code
                if index == 1 and width == 1280:
                    page.screenshot(path=str(screenshot))
                page.locator("#fixed").click()
                assert "通过" in page.locator("#state").inner_text()
                assert "release_within_scope" in page.locator("#raw").text_content()
                page.locator("#original").click()
                assert page.locator("#issue").inner_text() == code
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            assert not errors, errors
            summary.append(
                {"width": width, "scenarios": 4, "states_checked": 8, "errors": 0}
            )
            page.close()
        browser.close()
    return {"mode": "offline", "browser": "Edge", "checks": summary}


if __name__ == "__main__":
    print(json.dumps(exercise(Path(sys.argv[1]), Path(sys.argv[2]))))
