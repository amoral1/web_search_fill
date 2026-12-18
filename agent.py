"""Dealership search agent .

Usage:
    python agent.py                      # uses the `url` variable below
    python agent.py "https://example.com" # or pass a URL on the command line
    python agent.py --submit              # also fill + submit the inquiry form (test lead)
"""
import sys
from urllib.parse import urljoin
import re
from bs4 import BeautifulSoup
from markdownify import markdownify as md
from playwright.sync_api import sync_playwright

# >>> Put the dealership URL here (or pass it as the first argument) <<<
url = "https://www.cardealership.com"

BLOCK_SIGNATURES = [
    "just a moment...",
    "attention required! | cloudflare",
    "access denied",
    "verify you are human",
]


def is_blocked(page) -> bool:
    try:
        title = page.title().lower()
        content = page.inner_text("body")[:500].lower()
        return any(sig in title or sig in content for sig in BLOCK_SIGNATURES)
    except Exception:
        return False


class HybridBrowser:
    def __init__(self):
        self.pw = sync_playwright().start()
        # Primary browser session using standard Chromium
        self.browser = self.pw.chromium.launch(headless=True)
        self.context = self.browser.new_context(user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
        self.page = self.context.new_page()
        self.using_fallback = False

    def escalate_to_fallback(self):
        """Swaps the active browser session to an alternate stealth/remote session when blocked."""
        if self.using_fallback:
            return
        try:
            self.browser.close()
        except Exception:
            pass

        # Fallback launching with stealth configurations or alternative parameters
        # Re-launching locally with fallback arguments to maximize compatibility
        self.browser = self.pw.chromium.launch(
            headless=True,
            args=["--disable-blink-features=AutomationControlled"]
        )
        self.context = self.browser.new_context(
            user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
            viewport={"width": 1280, "height": 720}
        )
        self.page = self.context.new_page()
        self.using_fallback = True

    def goto(self, url: str) -> str:
        try:
            self.page.goto(url, wait_until="domcontentloaded", timeout=15000)
        except Exception:
            pass

        if is_blocked(self.page):
            self.escalate_to_fallback()
            try:
                self.page.goto(url, wait_until="domcontentloaded", timeout=20000)
            except Exception:
                pass

        return self.page.title()

    def find_and_click_in_stock_item(self) -> bool:
        """Scans the active page for inventory items that are in stock, and clicks one."""
        # Get active page content and locate elements that resemble products or inventory links
        html = self.page.content()
        soup = BeautifulSoup(html, "html.parser")

        # Look for typical item containers or links containing stock text
        inventory_links = []
        for link in soup.find_all("a"):
            text = link.get_text().lower()
            href = link.get("href", "")

            # Focus on product listings containing indicators of stock status
            if href and any(keyword in text for keyword in ["stock", "view", "detail", "item", "product", "inventory"]):
                if not any(out_keyword in text for out_keyword in ["out of stock", "sold out", "unavailable"]):
                    inventory_links.append((link, href))

        # Attempt to click on the first identified in-stock element
        if inventory_links:
            target_href = inventory_links[0][1]
            try:
                # Click utilizing Playwright selector locator via href
                self.page.locator(f'a[href="{target_href}"]').first.click(timeout=10000)
                self.page.wait_for_load_state("domcontentloaded")
                return True
            except Exception:
                # Fallback directly navigating to the product URL if physical click fails
                if target_href.startswith("http"):
                    self.goto(target_href)
                else:
                    # Resolve relative paths
                    absolute_url = urljoin(self.page.url, target_href)
                    self.goto(absolute_url)
                return True

        # Secondary attempt via button or element selectors matching common listing keywords
        try:
            elements = self.page.query_selector_all("a, button, div.product-item")
            for element in elements:
                text = (element.inner_text() or "").lower()
                if "in stock" in text or "add to cart" in text or "view details" in text:
                    element.click()
                    self.page.wait_for_load_state("domcontentloaded")
                    return True
        except Exception:
            pass

        return False

    def close(self):
        try:
            self.browser.close()
        except Exception:
            pass
        self.pw.stop()


def read_webpage_via_browser(browser: HybridBrowser, url: str) -> str:
    """Fetches a webpage using the HybridBrowser and returns its content as clean Markdown."""
    browser.goto(url)
    html = browser.page.content()

    # Strip non-content tags before converting
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "nav", "footer", "header", "aside"]):
        tag.decompose()

    return md(str(soup), heading_style="ATX").strip()

def _extract_zip_code_from_page(page) -> str:
    """Return the first US ZIP code (5 digits) found in the page text, else ''."""
    try:
        text = page.inner_text("body")
    except Exception:
        return ""
    match = re.search(r"\b\d{5}(?:-\d{4})?\b", text)
    return match.group(0)[:5] if match else ""

def submit_inquiry_and_confirm(browser: HybridBrowser, lead_data: dict = None) -> str:
    """Fills out a contact/inquiry form on the current page and returns the success/confirmation text."""
    if lead_data is None:
        lead_data = {
            "first_name": "Test",
            "last_name": "Lead",
            "phone": "847-654-3210",
            "email": "test@gmail.com",
            "zip_code": ""
        }

    page = browser.page

    if not lead_data.get("zip_code"):
        detected_zip = _extract_zip_code_from_page(page)
        if detected_zip:
            lead_data["zip_code"] = detected_zip

    # Try to identify and fill input fields based on common placeholder, name, or label attributes
    fields_mapping = {
        "first_name": ["first", "fname", "first_name", "firstname"],
        "last_name": ["last", "lname", "last_name", "lastname"],
        "phone": ["phone", "tel", "cell", "phone_number"],
        "email": ["email", "e-mail", "mail"],
        "zip_code": ["zip", "postal", "zipcode"]
    }

    # Find all inputs on the current active page
    inputs = page.query_selector_all("input, textarea")

    for inp in inputs:
        name_attr = (inp.get_attribute("name") or "").lower()
        id_attr = (inp.get_attribute("id") or "").lower()
        placeholder_attr = (inp.get_attribute("placeholder") or "").lower()
        type_attr = (inp.get_attribute("type") or "").lower()

        # Skip hidden or submit fields
        if type_attr in ["hidden", "submit", "button"]:
            continue

        matched = False
        for field, keywords in fields_mapping.items():
            if any(keyword in name_attr or keyword in id_attr or keyword in placeholder_attr for keyword in keywords):
                value_to_fill = lead_data.get(field, "")
                if value_to_fill:
                    inp.fill(value_to_fill)
                    matched = True
                    break

    # Search for and click the submit button
    submit_selectors = [
        "button[type='submit']",
        "input[type='submit']",
        "button:has-text('Submit')",
        "button:has-text('Send')",
        "button:has-text('Inquire')",
        "a:has-text('Submit')"
    ]

    submitted = False
    for selector in submit_selectors:
        try:
            btn = page.locator(selector).first
            if btn.is_visible():
                btn.click()
                submitted = True
                break
        except Exception:
            continue

    if not submitted:
        # Fallback to pressing enter on an input field
        try:
            page.keyboard.press("Enter")
            submitted = True
        except Exception:
            pass

    # Wait for navigation or standard dynamic confirmation messages to load
    try:
        page.wait_for_load_state("networkidle", timeout=5000)
    except Exception:
        pass

    # Search for confirmation message clues on the loaded screen
    confirmation_keywords = ["thank you", "thanks", "submitted", "success", "received", "confirmed"]
    body_text = page.inner_text("body").lower()

    for kw in confirmation_keywords:
        if kw in body_text:
            # Try to extract the block containing the message
            for tag_name in ["div", "p", "h1", "h2"]:
                elements = page.query_selector_all(tag_name)
                for el in elements:
                    txt = el.inner_text()
                    if kw in txt.lower() and len(txt.strip()) < 300:
                        return f"Confirmation Received: {txt.strip()}"

            return f"Confirmation keyword found! : '{kw}'. Sent. "

    return "Inquiry submitted, without any confirmation keywords. "


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    target = args[0] if args else url
    do_submit = "--submit" in sys.argv

    browser = HybridBrowser()
    try:
        title = browser.goto(target)
        print(f"Title: {title}\nFinal URL: {browser.page.url}\n")

        print("=== Page content (markdown, first 3000 chars) ===")
        print(read_webpage_via_browser(browser, target)[:3000])

        print("\n=== Clicking an in-stock item ===")
        clicked = browser.find_and_click_in_stock_item()
        print(f"Clicked: {clicked}; now at {browser.page.url}")

        if do_submit:
            print("\n=== Submitting inquiry ===")
            print(submit_inquiry_and_confirm(browser))
    finally:
        browser.close()


if __name__ == "__main__":
    main()
