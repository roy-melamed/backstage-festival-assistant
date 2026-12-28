"""CI smoke check using a real browser against the offline service."""
from playwright.sync_api import expect, sync_playwright


with sync_playwright() as browser_runner:
    browser = browser_runner.chromium.launch()
    context = browser.new_context()
    page = context.new_page()
    page.goto("http://localhost:8000/", wait_until="networkidle")
    page.get_by_role("button", name="Check the Neon Orchard transfer").click()
    expect(page.get_by_text("You’d be 7 minutes late.", exact=False)).to_be_visible()
    timeline = page.get_by_role("list", name="Transfer timeline")
    expect(timeline.get_by_text("20:33")).to_be_visible()
    expect(timeline.get_by_text("20:52")).to_be_visible()
    page.get_by_text("Sources", exact=True).click()
    expect(page.get_by_text("U03", exact=True)).to_be_visible()
    page.get_by_text("Schedule history · superseded", exact=True).click()
    expect(page.get_by_text("S02", exact=True)).to_be_visible()
    page.get_by_role("textbox", name="Ask about Sidewave").fill("What about my backpack?")
    page.get_by_role("button", name="Send").click()
    expect(page.get_by_text("Backpacks are prohibited at Glasshouse.", exact=False)).to_be_visible()
    other_tab = context.new_page()
    other_tab.goto("http://localhost:8000/", wait_until="networkidle")
    other_tab.get_by_role("button", name="Check Glasshouse last entry").click()
    expect(other_tab.get_by_text("Yes. Glasshouse admits arrivals through 20:45", exact=False)).to_be_visible()
    page.get_by_role("textbox", name="Ask about Sidewave").fill("What about my backpack?")
    with page.expect_response(lambda response: response.url.endswith("/api/chat")) as stale:
        page.get_by_role("button", name="Send").click()
    assert stale.value.status == 409
    expect(page.get_by_text("This transcript is stale.", exact=False)).to_be_visible()
    browser.close()
