"""Exercise actual responsive UI through the running container."""
import os,json
from pathlib import Path
from playwright.sync_api import sync_playwright
out=Path("browser-results");out.mkdir(exist_ok=True)
with sync_playwright() as p:
    browser=p.chromium.launch(**({"executable_path":os.environ["FLEET_BROWSER_CHROMIUM"]} if os.environ.get("FLEET_BROWSER_CHROMIUM") else {}))
    for width,height in [(1440,900),(390,844),(320,720)]:
        context=browser.new_context(viewport={"width":width,"height":height},http_credentials={"username":"admin","password":os.environ["FLEET_BROWSER_PASSWORD"]})
        page=context.new_page()
        page.goto("http://127.0.0.1:8795/")
        page.get_by_role("heading",name="Your operations at a glance").wait_for()
        assert page.locator(".metric .tile-icon").count()==4
        assert page.locator(".health-overview progress").count()==3
        assert page.locator(".inventory-panel").count()==0
        assert page.locator(".sidebar-foot, .top .private, .shell main > footer").count()==0
        if width>=1024:
            assert abs(page.locator(".top").bounding_box()["y"]) < 2, "Overview header must start at top"
        assert page.locator("#appliance-updates").get_by_role("heading",name="Appliances",exact=True).is_visible()
        assert page.get_by_role("heading",name="Appliances",exact=True).count()==1
        page.locator("#language-toggle").click()
        assert page.get_by_role("heading",name="Tus operaciones de un vistazo").is_visible()
        assert page.locator("html").get_attribute("lang")=="es"
        page.reload()
        assert page.get_by_role("heading",name="Tus operaciones de un vistazo").is_visible()
        page.locator("#language-toggle").click()
        assert page.get_by_role("heading",name="Your operations at a glance").is_visible()
        for appearance in ("Light","Dark","Auto"):
            page.locator("#theme-toggle").click()
            assert appearance in page.locator("#theme-toggle").inner_text()
        for name in ("Overview","Appliances","Discovery","Hardware"):
            assert page.get_by_role("link",name=name,exact=True).first.is_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"),f"Overview overflow at {width}"
        page.screenshot(path=str(out/f"overview-{width}.png"),full_page=True)
        assert page.get_by_role("link",name="Rollouts",exact=True).count()==0
        assert page.get_by_role("link",name="Settings",exact=True).count()==0
        page.goto("http://127.0.0.1:8795/?view=settings")
        assert page.get_by_role("heading",name="Your operations at a glance").is_visible()
        page.locator(".heading").get_by_role("link",name="Update appliances").click()
        assert page.locator("#appliance-updates").is_visible()
        assert page.evaluate("location.hash")=="#appliance-updates"
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"),f"Update picker overflow at {width}"
        fixture_id=os.environ.get("FLEET_BROWSER_MAINTENANCE_ID")
        if fixture_id:
            row=page.locator(f'#bulk-update-form .update-appliance[data-appliance="{fixture_id}"]')
            check=row.locator('input[name="appliance"]')
            open_link=row.get_by_role("link",name="Open",exact=True)
            edit_link=row.get_by_role("link",name="Edit",exact=True)
            assert open_link.is_visible() and edit_link.is_visible()
            assert open_link.get_attribute("href")==f"/?view=device&id={fixture_id}"
            assert edit_link.get_attribute("href")==f"/?view=edit&id={fixture_id}"
            row.locator("summary").click()
            assert row.locator(".update-facts").is_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"),f"Expanded appliance overflow at {width}"
            row.locator("summary").click()
            edit_link.click()
            page.get_by_role("heading",name="Edit appliance").wait_for()
            page.get_by_role("link",name="Overview",exact=True).click()
            row=page.locator(f'#bulk-update-form .update-appliance[data-appliance="{fixture_id}"]')
            row.get_by_role("link",name="Open",exact=True).click()
            page.get_by_role("heading",name="Remote maintenance requests").wait_for()
            page.get_by_role("link",name="Overview",exact=True).click()
            check=page.locator(f'#bulk-update-form input[name="appliance"][value="{fixture_id}"]')
            assert page.get_by_role("button",name="Update selected").is_disabled()
            check.check()
            page.get_by_role("button",name="Update selected").click()
            assert "1 queued" in page.locator("#appliance-updates [role=status]").inner_text()
            assert page.get_by_role("button",name="Update all",exact=True).is_disabled()
            page.locator("#appliance-updates").get_by_role("button",name="Cancel request").click()
            page.get_by_role("button",name="Update all",exact=True).click()
            assert "1 queued" in page.locator("#appliance-updates [role=status]").inner_text()
            page.locator("#appliance-updates").get_by_role("button",name="Cancel request").click()
        page.locator("#language-toggle").click()
        assert page.get_by_role("button",name="Actualizar todos",exact=True).is_visible()
        page.locator("#language-toggle").click()
        page.screenshot(path=str(out/f"updates-{width}.png"),full_page=True)

        page.get_by_role("link",name="+ Add appliance").click()
        page.locator(".wizard-progress").wait_for()
        assert page.locator("fieldset:visible").count()==1
        page.get_by_role("button",name="Continue").click()
        assert page.locator("fieldset:visible").count()==1
        assert page.locator("input[name=serial]").count()==0
        page.locator("input[name=client]").fill(f"Fixture {width}")
        page.locator("input[name=location]").fill("Test")
        page.get_by_role("button",name="Continue").click()
        page.get_by_role("button",name="Continue").click()
        page.get_by_role("button",name="Continue").click()
        services=page.locator('input[name="services"]')
        assert services.count()>0
        page.get_by_role("button",name="Select all",exact=True).click()
        assert page.locator('input[name="services"]:not(:checked)').count()==0
        assert not page.locator('input[name="consent"]').is_checked()
        page.get_by_role("button",name="Deselect all",exact=True).click()
        assert page.locator('input[name="services"]:checked').count()==0
        page.locator("#language-toggle").click()
        page.get_by_role("button",name="Seleccionar todos",exact=True).click()
        assert page.locator('input[name="services"]:not(:checked)').count()==0
        page.locator("#language-toggle").click()
        assert page.get_by_role("button",name="Deselect all",exact=True).is_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"),f"Editor overflow at {width}"
        page.screenshot(path=str(out/f"editor-{width}.png"),full_page=True)
        page.get_by_role("button",name="Save appliance").click()
        fixture_row=page.locator(".inventory-full tbody tr:visible, .inventory-cards .appliance:visible").filter(has_text=f"Fixture {width}")
        fixture_row.wait_for()
        assert "JS-" in fixture_row.inner_text()
        reference=__import__('re').search(r'JS-[0-9A-F]{12}',fixture_row.inner_text()).group(0)
        fixture_row.get_by_role("link",name="Edit",exact=True).click()
        assert page.locator("input[name=serial]").count()==0
        for _ in range(3):page.get_by_role("button",name="Continue").click()
        assert page.locator('input[name="services"]:not(:checked)').count()==0
        page.get_by_role("button",name="Save appliance").click()
        fixture_row.wait_for()
        assert reference in fixture_row.inner_text()
        fixture_row.get_by_role("link",name="Open",exact=True).click()
        page.get_by_role("heading",name="Remove appliance").wait_for()
        assert page.locator(".device-jump a").count()==6
        assert page.locator("#cross-network").is_visible()
        page.get_by_role("link",name="Maintenance",exact=True).click()
        assert page.evaluate("location.hash")=="#maintenance"
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"),f"Device overflow at {width}"
        page.screenshot(path=str(out/f"device-{width}.png"),full_page=True)
        page.locator('input[name="confirm"]').fill("REMOVE")
        page.get_by_role("button",name="Remove appliance",exact=True).click()
        page.get_by_role("heading",name="Appliances",exact=True).wait_for()
        if width>=1024:
            assert abs(page.locator(".top").bounding_box()["y"]) < 2, "Short inventory page must not center vertically"
        assert page.locator(".inventory-full tbody tr:visible, .inventory-cards .appliance:visible").filter(has_text=f"Fixture {width}").count()==0
        page.get_by_role("link",name="Hardware",exact=True).click()
        page.get_by_role("heading",name="Hardware sourcing").wait_for()
        assert page.locator(".device-jump a").count()==4
        assert page.locator("#final-quote").is_visible()
        q=dict(schema=1,region="US",apps=["music","movies","photos","files","passwords","tasks","dns","remote","monitor"],requestedTB=4,mirror=False,ramGB=16,ssdGB=256,customerHardware=False,supportMonths=6)
        raw=json.dumps(q,indent=2)
        field=page.locator("#quote-input");field.fill(raw)
        assert field.input_value()==raw
        context.grant_permissions(["clipboard-read","clipboard-write"])
        page.evaluate("(value)=>navigator.clipboard.writeText(value)",raw)
        field.fill("");page.locator("#paste-quote").click()
        from playwright.sync_api import expect
        expect(field).to_have_value(raw)
        page.get_by_role("button",name="Match hardware",exact=True).click()
        expect(page.get_by_role("heading",name="Selected hardware")).to_be_visible()
        assert "6 physical CPU cores · 16 GB RAM · 256 GB system SSD · 4 TB usable data" in page.locator("main").inner_text()
        assert page.get_by_role("button",name="Search matching profile").is_visible()
        page.locator(".use-listing").first.click()
        expect(page.locator("#final-computer")).to_have_value("124.99")
        page.locator("#final-drive").fill("120")
        page.locator("#final-extra").fill("0")
        expect(page.locator("#final-total")).to_have_text("USD\u00a0523.39")
        icon=page.get_by_role("button",name="About the hardware markup")
        expect(page.locator("#markup-help")).to_be_hidden()
        icon.focus();expect(page.locator("#markup-help")).to_be_visible()
        expect(page.locator("#markup-help")).to_contain_text("covered warranty replacements")
        icon.press("Escape");expect(page.locator("#markup-help")).to_be_hidden()
        for tip_id, phrase in [("support-help","tutorials"),("annual-help","backup status review")]:
            tip=page.locator("#"+tip_id)
            expect(tip).to_be_hidden()
            control=page.locator('button[aria-describedby="'+tip_id+'"]')
            control.focus()
            expect(tip).to_be_visible()
            expect(tip).to_contain_text(phrase)
            control.press("Escape")
        expect(page.locator("#final-annual")).to_have_text("USD\u00a099.00")
        assert page.locator("#final-copy").is_disabled()
        page.locator("#final-confirm").check()
        page.locator("#final-copy").click()
        expect(page.locator("#final-status")).to_have_text("Final quote copied.")
        assert "523.39" in page.evaluate("navigator.clipboard.readText()")
        page.locator("#final-currency").select_option("MXN")
        expect(page.locator("#final-service")).to_have_text("MXN\u00a04,482.00")
        expect(page.locator("#final-annual")).to_have_text("MXN\u00a01,782.00")
        expect(page.locator("#final-market")).to_have_value("US")
        expect(page.locator("#final-computer")).to_have_value("")
        assert page.locator("#final-copy").is_disabled()
        field=page.locator("#quote-input");field.fill("{invalid")
        page.get_by_role("button",name="Match hardware",exact=True).click()
        expect(page.locator(".quote-error")).to_be_visible()
        expect(page.locator("#quote-input")).to_have_value("{invalid")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"),f"Hardware overflow at {width}"
        page.get_by_role("link",name="Discovery",exact=True).click()
        page.get_by_role("heading",name="Discover appliances").wait_for()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"),f"Discovery overflow at {width}"
        page.screenshot(path=str(out/f"discovery-{width}.png"),full_page=True)
        fixture_id=os.environ.get("FLEET_BROWSER_MAINTENANCE_ID")
        if fixture_id:
            page.goto("http://127.0.0.1:8795/?view=device&id="+fixture_id)
            op=page.locator('.maintenance-form select[name="operation"]')
            target=page.locator('.maintenance-form select[name="target"]')
            revision=page.locator('.maintenance-form input[name="revision"]')
            op.select_option("backup")
            assert target.is_hidden() and revision.is_hidden()
            op.select_option("restart")
            assert target.is_visible() and revision.is_hidden()
            assert target.locator('optgroup[label="Application groups"]').evaluate('el=>el.disabled')
            target.select_option("backend")
            op.select_option("vendor-update")
            assert target.input_value()=="" and target.locator('optgroup[label="Services"]').evaluate('el=>el.disabled')
            target.select_option("music")
            op.select_option("package-update")
            assert target.is_hidden() and revision.is_visible()
            revision.fill("jobbi-home-v1.0.0")
            assert revision.evaluate("el=>el.checkValidity()")
            op.select_option("host-verify")
            revision.fill("a"*40)
            assert revision.evaluate("el=>el.checkValidity()")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"),f"Maintenance overflow at {width}"
            page.screenshot(path=str(out/f"maintenance-{width}.png"),full_page=True)
        # Operations pages are usable on all three widths; create a real linked
        # sale and record payment/cost once, through the browser.
        page.goto("http://127.0.0.1:8795/?view=customers")
        page.get_by_role("heading",name="Customers",exact=True).first.wait_for()
        assert page.title()=="JobbiSoft Operations"
        for view in ("customers","orders","profitability","documents"):
            page.goto("http://127.0.0.1:8795/?view="+view)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"),f"Operations {view} overflow at {width}"
            page.screenshot(path=str(out/f"{view}-{width}.png"),full_page=True)
        if width==1440:
            page.goto("http://127.0.0.1:8795/?view=customers")
            page.get_by_text("Add customer",exact=True).click()
            page.locator(".ops-form input[name=name]").fill("Operations browser customer")
            page.locator(".ops-form input[name=location]").fill("Test")
            page.get_by_role("button",name="Save customer").click()
            page.get_by_role("heading",name="Operations browser customer").wait_for()
            cid=page.locator('input[name=customer_id]').input_value()
            page.goto("http://127.0.0.1:8795/?view=orders&new=1")
            form=page.locator('form[action="/ops/order"]')
            form.locator('select[name=customer_id]').select_option(cid)
            form.locator('input[name=total]').fill("100.00")
            form.get_by_role("button",name="Save order").click()
            page.get_by_role("heading",name="Payments").wait_for()
            payment=page.locator('form[action="/ops/payment"]')
            payment.locator('input[name=amount]').fill("25.00")
            payment.get_by_role("button",name="Record payment").click()
            page.get_by_role("heading",name="Payments").wait_for()
            assert "USD 25.00" in page.locator(".ops-kpis").inner_text()
            oid=page.locator('input[name=order_id]').first.input_value()
            page.goto("http://127.0.0.1:8795/?view=profitability&order="+oid)
            expense=page.locator('form[action="/ops/expense"]')
            expense.locator('input[name=amount]').fill("10.00")
            expense.get_by_role("button",name="Record expense").click()
            page.get_by_role("heading",name="Recorded expenses").wait_for()
            assert "USD 10.00" in page.locator(".ops-table").last.inner_text()
            page.goto("http://127.0.0.1:8795/?view=documents&order="+oid)
            page.get_by_role("heading",name="Customer documents").wait_for()
            with page.expect_download() as d:
                page.get_by_role("link",name="English",exact=True).first.click()
            assert Path(d.value.path()).read_bytes().startswith(b"%PDF")
            page.goto("http://127.0.0.1:8795/?view=customers")
            page.locator("#language-toggle").click()
            page.get_by_role("heading",name="Clientes",exact=True).first.wait_for()
            page.locator("#language-toggle").click()
        context.close()
    browser.close()

