"""CI smoke check using a real browser against the offline service."""
from playwright.sync_api import expect, sync_playwright


with sync_playwright() as browser_runner:
    browser = browser_runner.chromium.launch()
    page = browser.new_page()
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
    browser.close()
