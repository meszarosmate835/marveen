"""Verify the coordinator console on a narrow Chromium viewport."""

import argparse
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8765")
    parser.add_argument("--config-dir", type=Path, default=Path(".runtime/config"))
    args = parser.parse_args()
    agent = (args.config_dir / "developer.token").read_text().strip()
    operator = (args.config_dir / "operator.token").read_text().strip()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 390, "height": 844})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(args.base_url.rstrip("/") + "/admin/")
        token = page.get_by_label("Management token")
        token.fill(agent)
        page.get_by_role("button", name="Connect", exact=True).click()
        expect(page.get_by_role("status")).to_have_text("This token does not have management access.")
        token.fill(operator)
        page.get_by_role("button", name="Connect", exact=True).click()
        expect(page.get_by_role("heading", name="Coordinator overview")).to_be_visible()
        expect(page.get_by_role("heading", name="Audit log")).to_be_visible()
        search = page.get_by_label("Filter tools")
        search.fill("missing tool")
        expect(page.get_by_text("No tools match this filter.")).to_be_visible()
        search.fill("status")
        catalog = page.get_by_role("region", name="Tool catalog")
        expect(catalog.get_by_text("core__status", exact=True)).to_be_visible()
        catalog.locator("summary").filter(has_text="core__status").click()
        expect(page.get_by_role("heading", name="Input schema")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth === window.innerWidth")
        assert page.evaluate("localStorage.length + sessionStorage.length") == 0
        page.get_by_role("button", name="Disconnect", exact=True).click()
        expect(token).to_be_visible()
        expect(token).to_have_value("")
        assert not errors, errors
    print("Management token scoping, catalog filter, schema view and narrow layout verified")


if __name__ == "__main__":
    main()
