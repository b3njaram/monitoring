"""Exercise actual responsive UI through the running container."""
import os
from pathlib import Path
from playwright.sync_api import sync_playwright
out=Path("browser-results");out.mkdir(exist_ok=True)
with sync_playwright() as p:
    browser=p.chromium.launch()
    for width,height in [(1440,900),(390,844),(320,720)]:
        context=browser.new_context(viewport={"width":width,"height":height},http_credentials={"username":"admin","password":os.environ["FLEET_BROWSER_PASSWORD"]})
        page=context.new_page()
        page.goto("http://127.0.0.1:8795/")
        page.get_by_role("heading",name="Your fleet at a glance").wait_for()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"),f"Overview overflow at {width}"
        page.screenshot(path=str(out/f"overview-{width}.png"),full_page=True)
        page.get_by_role("link",name="+ Add appliance").click()
        page.locator(".wizard-progress").wait_for()
        assert page.locator("fieldset:visible").count()==1
        page.get_by_role("button",name="Continue").click()
        assert page.locator("fieldset:visible").count()==1
        page.locator("input[name=client]").fill(f"Fixture {width}")
        page.locator("input[name=location]").fill("Test")
        page.get_by_role("button",name="Continue").click()
        page.get_by_role("button",name="Continue").click()
        page.get_by_role("button",name="Continue").click()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"),f"Editor overflow at {width}"
        page.screenshot(path=str(out/f"editor-{width}.png"),full_page=True)
        page.get_by_role("button",name="Save appliance").click()
        page.get_by_role("heading",name=f"Fixture {width}").wait_for()
        page.get_by_role("link",name="Open",exact=True).last.click()
        page.get_by_role("heading",name="Remove appliance").wait_for()
        page.locator('input[name="confirm"]').fill("REMOVE")
        page.get_by_role("button",name="Remove appliance",exact=True).click()
        page.get_by_role("heading",name="Appliances",exact=True).wait_for()
        assert page.get_by_role("heading",name=f"Fixture {width}").count()==0
        page.get_by_role("link",name="Hardware",exact=True).click()
        page.get_by_role("heading",name="Hardware sourcing").wait_for()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"),f"Hardware overflow at {width}"
        page.get_by_role("link",name="Discovery",exact=True).click()
        page.get_by_role("heading",name="Discover appliances").wait_for()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"),f"Discovery overflow at {width}"
        page.screenshot(path=str(out/f"discovery-{width}.png"),full_page=True)
        context.close()
    browser.close()
