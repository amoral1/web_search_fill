import re
import random
import argparse
from urllib.parse import urljoin
from bs4 import BeautifulSoup
from markdownify import markdownify as md
from playwright.sync_api import sync_playwright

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
    def __init__(self, proxy: dict = None):
        self.pw = sync_playwright().start()
        self.proxy = proxy
        self.using_fallback = False
        self._launch_browser(fallback=False)

    def _launch_browser(self, fallback: bool = False):
        chrome_args = [
            "--disable-blink-features=AutomationControlled",
            "--disable-infobars",
            "--window-size=1920,1080",
            "--no-sandbox",
            "--disable-setuid-sandbox",
            "--disable-web-security",
            "--disable-features=IsolateOrigins,site-per-process",
            "--use-fake-ui-for-media-stream",
            "--use-fake-device-for-media-stream"
        ]

        if fallback:
            user_agent = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
            viewport = {"width": 1440, "height": 900}
        else:
            user_agent = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36"
            viewport = {"width": 1280, "height": 720}

        self.browser = self.pw.chromium.launch(
            headless=True,
            args=chrome_args,
            proxy=self.proxy
        )

        self.context = self.browser.new_context(
            user_agent=user_agent,
            viewport=viewport,
            device_scale_factor=1,
            is_mobile=False,
            has_touch=False,
            locale="en-US",
            timezone_id="America/New_York"
        )

        self.context.set_extra_http_headers({
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7",
            "Accept-Language": "en-US,en;q=0.9",
            "Upgrade-Insecure-Requests": "1",
            "Sec-Ch-Ua": '"Google Chrome";v="123", "Not:A-Brand";v="8", "Chromium";v="123"',
            "Sec-Ch-Ua-Mobile": "?0",
            "Sec-Ch-Ua-Platform": '"Windows"' if not fallback else '"macOS"',
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "none",
            "Sec-Fetch-User": "?1"
        })

        self.page = self.context.new_page()

        self.page.add_init_script("""
            Object.defineProperty(navigator, 'webdriver', {
                get: () => undefined
            });
            Object.defineProperty(navigator, 'languages', {
                get: () => ['en-US', 'en']
            });
            Object.defineProperty(navigator, 'plugins', {
                get: () => [1, 2, 3, 4, 5]
            });
        """)

    def escalate_to_fallback(self): 
        if self.using_fallback:
            return
        try:
            self.browser.close()
        except Exception:
            pass
        self._launch_browser(fallback=True)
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

    def find_listings_via_javascript(self) -> list:
        """Evaluates client-side JavaScript inside the page context to locate all vehicle links. 
        Broadened to include Dealer.com subdirectory patterns (/new/, /used/, /certified/, /detail/)."""
        js_extractor = """() => {
            const links = Array.from(document.querySelectorAll('a[href]'));
            const extracted = [];

            links.forEach(a => {
                const href = a.getAttribute('href') || '';
                const text = a.textContent || '';
                const imgAlt = Array.from(a.querySelectorAll('img')).map(img => img.getAttribute('alt') || '').join(' ');
                const blob = (href + ' ' + text + ' ' + imgAlt).toLowerCase();

                // Match standard dynamic structures /vdp/, /inventory/, /vehicle/ OR typical direct dealer.com listing paths like /new/, /used/, /certified/, /detail/
                if (/\\/vdp\\/|\\/inventory\\/|\\/vehicle|\\/new\\/|\\/used\\/|\\/certified\\/|\\/detail/i.test(href)) {
                    if (!/sold|unavailable|out of stock|\\/index\\.htm/i.test(blob) && !href.endsWith('index.htm') && !href.endsWith('index.html')) {
                        const matches = blob.match(/(20[0-3]\\d)/g);
                        const year = matches ? Math.max(...matches.map(Number)) : 0;
                        const isNew = /(^|[-/ _])new([-/ _]|$)/.test(blob) && !/used|pre-?owned|certified/.test(blob);

                        extracted.push({
                            href: href,
                            is_new: isNew,
                            year: year
                        });
                    }
                }
            });
            return extracted;
        }"""
        try:
            return self.page.evaluate(js_extractor)
        except Exception as e:
            print(f"JavaScript extraction failed: {e}")
            return []

    def find_and_click_in_stock_item(self, prefer_new: bool = True) -> bool:
        # Step 1: Attempt static parsing (incorporating broadened Dealer.com subdirectory paths)
        soup = BeautifulSoup(self.page.content(), "html.parser")
        listings = []
        for a in soup.find_all("a", href=True):
            href = a["href"]
            blob = (href + " " + a.get_text(" ") + " " + (a.find("img") or {}).get("alt", "")).lower()
            if not re.search(r"/vdp/|/inventory/|/vehicle|/new/|/used/|/certified/|/detail", href.lower()):
                continue
            if re.search(r"sold|unavailable|out of stock|/index\.htm", blob):
                continue
            years = [int(y) for y in re.findall(r"(20[0-3]\d)", blob)]
            is_new = bool(re.search(r"(^|[-/ _])new([-/ _]|$)", blob)) and not re.search(r"used|pre-?owned|certified", blob)
            listings.append({"href": href, "is_new": is_new, "year": max(years) if years else 0})

        # Step 2: Fallback to evaluating client-side JavaScript DOM mapping if static parser got nothing
        if not listings:
            print("Static parser found no listings. Invoking evaluation of live client-side DOM properties...")
            listings = self.find_listings_via_javascript()

        # Step 3: Scan directories if still empty
        if not listings:
            print("No listings found on current page. Scanning for inventory directory link...")
            inventory_dirs = []
            for a in soup.find_all("a", href=True):
                href = a["href"]
                text = a.get_text(" ").lower()
                if any(k in href.lower() or k in text for k in ["/new-inventory", "/inventory", "/all-inventory", "/used-inventory"]):
                    if not any(bad in href.lower() for bad in ["calculator", "finance", "pre-approved"]):
                        inventory_dirs.append(href)

            if inventory_dirs:
                target_dir = inventory_dirs[0]
                print(f"Navigating to inventory directory: {target_dir}")
                self.goto(urljoin(self.page.url, target_dir))
                self.page.wait_for_load_state("domcontentloaded")

                # Use JS extraction directly on loaded inventory directory page
                listings = self.find_listings_via_javascript()

        if not listings:
            print("Failed to find any vehicle detail page listings.")
            return False

        pool = [l for l in listings if l["is_new"]]
        if prefer_new and pool:
            target_item = max(pool, key=lambda l: l["year"])
        else:
            target_item = max(listings, key=lambda l: l["year"])
            
        target_href = target_item["href"]
        print(f"Opening: {target_href} (new-only pool: {bool(prefer_new and pool)})")
        absolute = urljoin(self.page.url, target_href)
        try:
            self.page.locator(f'a[href="{target_href}"]').first.click(timeout=10000)
            self.page.wait_for_load_state("domcontentloaded")
        except Exception:
            self.goto(absolute)
        return True

    def close(self):
        try:
            self.browser.close()
        except Exception:
            pass
        self.pw.stop()

def read_webpage_via_browser(browser: HybridBrowser, url: str) -> str:
    browser.goto(url)
    html = browser.page.content()
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "nav", "footer", "header", "aside"]):
        tag.decompose()
    return md(str(soup), heading_style="ATX").strip()

def _extract_zip_code_from_page(page) -> str:
    try:
        text = page.inner_text("body")
        matches = re.findall(r"\b(?:[A-Z]{2})\s+(\d{5})(?:-\d{4})?\b", text)
        if matches:
            return matches[0]
        any_zip = re.findall(r"\b(\d{5})\b", text)
        if any_zip:
            return any_zip[0]
    except Exception:
        pass
    return ""

def submit_inquiry_and_confirm(browser: HybridBrowser, lead_data: dict = None) -> str:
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

    fields_mapping = {
        "first_name": ["first", "fname", "first_name", "firstname"],
        "last_name": ["last", "lname", "last_name", "lastname"],
        "phone": ["phone", "tel", "cell", "phone_number"],
        "email": ["email", "e-mail", "mail"],
        "zip_code": ["zip", "postal", "zipcode"]
    }

    inputs = page.query_selector_all("input, textarea")
    for inp in inputs:
        try:
            if not inp.is_visible() or not inp.is_enabled():
                continue
        except Exception:
            continue

        name_attr = (inp.get_attribute("name") or "").lower()
        id_attr = (inp.get_attribute("id") or "").lower()
        placeholder_attr = (inp.get_attribute("placeholder") or "").lower()
        type_attr = (inp.get_attribute("type") or "").lower()

        if type_attr in ["hidden", "submit", "button"]:
            continue

        if type_attr == "checkbox":
            consent_keywords = ["agree", "consent", "terms", "privacy", "disclaimer", "opt-in", "receive", "subscribe", "sms", "contact"]
            combined_label = (name_attr + " " + id_attr + " " + placeholder_attr).lower()
            try:
                if id_attr:
                    label_element = page.query_selector(f"label[for='{id_attr}']")
                    if label_element:
                        combined_label += " " + label_element.inner_text().lower()
            except Exception:
                pass

            if any(kw in combined_label for kw in consent_keywords):
                try:
                    if not inp.is_checked():
                        inp.check(timeout=2000)
                except Exception:
                    pass
            continue

        matched = False
        for field, keywords in fields_mapping.items():
            if any(keyword in name_attr or keyword in id_attr or keyword in placeholder_attr for keyword in keywords):
                value_to_fill = lead_data.get(field, "")
                if value_to_fill:
                    try:
                        inp.fill(value_to_fill, timeout=3000)
                        matched = True
                    except Exception:
                        pass
                    break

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
                btn.click(timeout=3000)
                submitted = True
                break
        except Exception:
            continue

    if not submitted:
        try:
            page.keyboard.press("Enter")
            submitted = True
        except Exception:
            pass

    try:
        page.wait_for_load_state("networkidle", timeout=5000)
    except Exception:
        pass

    confirmation_keywords = ["thank you", "thanks", "submitted", "success", "received", "confirmed"]
    body_text = page.inner_text("body").lower()

    for kw in confirmation_keywords:
        if kw in body_text:
            for tag_name in ["div", "p", "h1", "h2"]:
                elements = page.query_selector_all(tag_name)
                for el in elements:
                    txt = el.inner_text()
                    if kw in txt.lower() and len(txt.strip()) < 300:
                        return f"Confirmation Received: {txt.strip()}"
            return f"Confirmation keyword found! : '{kw}'. Sent."

    return "Inquiry submitted, without any confirmation keywords."

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Stealth Scraper and Form Submitter")
    parser.add_argument("--url", type=str, required=True, help="Target URL to browse")
    parser.add_argument("--submit", action="store_true", help="Whether to fill out and submit inquiry forms")
    args = parser.parse_args()

    print(f"Initializing Hybrid Browser to load: {args.url}")
    browser = HybridBrowser()

    try:
        markdown_content = read_webpage_via_browser(browser, args.url)
        print("--- Extracted Content (First 1000 chars) ---")
        print(markdown_content[:1000])
        print("--------------------------------------------")

        if args.submit:
            print("Locating an in-stock item and initiating contact...")
            has_item = browser.find_and_click_in_stock_item()
            if has_item:
                print("Item found and navigated. Filling form field templates...")
            else:
                print("No specific item/link identified, attempting form extraction directly on active viewport...")

            result = submit_inquiry_and_confirm(browser)
            print(f"Submission Result: {result}")

    finally:
        browser.close()
        print("Browser session ended.")
