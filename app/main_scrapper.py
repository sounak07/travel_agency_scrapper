#!/usr/bin/env python3
import re
import json
import time
from datetime import datetime, timezone, timedelta
from urllib.parse import urljoin, urlparse
from typing import Dict, Optional, Tuple, Set, Any

import requests
from bs4 import BeautifulSoup
from tqdm import tqdm

from selenium import webdriver
from selenium.webdriver.chrome.service import Service as ChromeService
from webdriver_manager.chrome import ChromeDriverManager
from selenium.webdriver.chrome.options import Options as ChromeOptions
from selenium.common.exceptions import WebDriverException, TimeoutException

from constants import AGENCIES, HEADERS, REQUEST_TIMEOUT, MAX_PACKAGE_PAGES_PER_SITE, SLEEP_BETWEEN_REQUESTS, PACKAGE_KEYWORDS, CURRENCY_SYMBOLS


def now_iso() -> str:
    tz = timezone(timedelta(hours=5, minutes=30))
    return datetime.now(tz).isoformat()

def safe_request_get(url: str, session: requests.Session, timeout=REQUEST_TIMEOUT) -> Optional[requests.Response]:
    try:
        r = session.get(url, headers=HEADERS, timeout=timeout)
        if r.status_code == 200:
            return r
        else:
            return None
    except Exception:
        return None

def make_soup(html: str) -> BeautifulSoup:
    return BeautifulSoup(html, "lxml")

def find_candidate_links(base_url: str, soup: BeautifulSoup) -> Set[str]:
    """
    Find anchor links likely to be package detail pages or lists.
    """
    anchors = soup.find_all("a", href=True)
    found = set()
    base_domain = urlparse(base_url).netloc
    for a in anchors:
        href = a.get("href").strip()
        if href.startswith("mailto:") or href.startswith("tel:") or href.startswith("#"):
            continue
        href_l = href.lower()
        if any(kw in href_l for kw in PACKAGE_KEYWORDS) or any(kw in (a.get_text() or "").lower() for kw in PACKAGE_KEYWORDS):
            full = urljoin(base_url, href)
            if urlparse(full).netloc.endswith(base_domain):
                found.add(full)
    return found

def extract_title(soup: BeautifulSoup) -> Optional[str]:
    h1 = soup.find("h1")
    if h1 and h1.get_text(strip=True):
        return h1.get_text(strip=True)
    for hdr in ("h2", "h3", "title"):
        tag = soup.find(hdr)
        if tag and tag.get_text(strip=True):
            return tag.get_text(strip=True)
    og = soup.find("meta", property="og:title")
    if og and og.get("content"):
        return og.get("content").strip()
    return None

def extract_price_currency(text: str) -> Tuple[Optional[float], Optional[str]]:
    """
    Find monetary amounts in text and return (amount, currency code).
    """
    # look for symbol+number patterns
    # strip thousands separators and convert
    # patterns: ₹12,345; Rs. 12,345; INR 12345; $1,234.56
    # Currency symbol
    # First search for symbol+number
    patterns = [
        r"(?P<sym>₹|Rs\.?|INR|USD|\$|€|EUR|£|GBP|AUD|CAD)\s*[:\s]?\s*(?P<amt>[0-9\.,]+)",
        r"(?P<amt>[0-9\.,]+)\s*(?P<sym>INR|USD|EUR|GBP|AUD|CAD|Rs\.?|₹|\$|€|£)"
    ]
    for pat in patterns:
        for m in re.finditer(pat, text, flags=re.IGNORECASE):
            sym = m.groupdict().get("sym") or ""
            amt = m.groupdict().get("amt") or ""
            amt_clean = amt.replace(",", "")
            try:
                val = float(amt_clean)
            except Exception:
                amt_alt = amt_clean.replace(".", "")
                try:
                    val = float(amt_alt)
                except Exception:
                    continue
            sym_key = sym.strip()
            for s, code in CURRENCY_SYMBOLS.items():
                if s.lower().replace(".", "") in sym_key.lower().replace(".", ""):
                    return val, code
            if sym_key in ("$",):
                return val, "USD"
            if sym_key.isalpha() and len(sym_key) <= 4:
                return val, sym_key.upper()
            return val, None
    return None, None

def extract_duration(text: str) -> Optional[str]:
    m = re.search(r"(\d+\s*(?:days|day|nights|night))", text, flags=re.IGNORECASE)
    if m:
        return m.group(1).strip()
    m2 = re.search(r"(\d+\s*[dD]\s*[/\-]?\s*\d*\s*[nN])", text)
    if m2:
        return m2.group(1).strip()
    m3 = re.search(r"(\d+)\s*days?\s*(?:/|,|\s)\s*(\d+)\s*nights?", text, flags=re.IGNORECASE)
    if m3:
        return f"{m3.group(1)} days / {m3.group(2)} nights"
    return None

def extract_destination(soup: BeautifulSoup, url: str) -> Optional[str]:
    crumbs = soup.select("nav[aria-label*='breadcrumb'] li, .breadcrumb li, .breadcrumbs a, .bc")
    for c in crumbs:
        txt = c.get_text(" ", strip=True)
        if txt and len(txt) < 60 and not re.search(r"home|packages|trip|tour", txt, flags=re.I):
            pass
    meta_desc = soup.find("meta", property="og:description") or soup.find("meta", attrs={"name": "description"})
    if meta_desc and meta_desc.get("content"):
        text = meta_desc.get("content")
        m = re.search(r"(?:to|in)\s+([A-Z][A-Za-z,\s&-]{2,60})", text)
        if m:
            return m.group(1).strip().strip(".")
    for tag in ("h2", "h3"):
        t = soup.find(tag)
        if t:
            txt = t.get_text(strip=True)
            if txt and len(txt) < 60:
                return txt
    path = urlparse(url).path.strip("/")
    if path:
        last = path.split("/")[-1].replace("-", " ").replace("_", " ")
        if len(last) > 2 and not any(k in last.lower() for k in PACKAGE_KEYWORDS):
            return last
    return None

def text_from_page(soup: BeautifulSoup) -> str:
    texts = soup.stripped_strings
    return " ".join(list(texts)[:2000])  # limit size

MONTHS = {
    "jan":1,"january":1,"feb":2,"february":2,"mar":3,"march":3,"apr":4,"april":4,"may":5,"jun":6,"june":6,
    "jul":7,"july":7,"aug":8,"august":8,"sep":9,"sept":9,"september":9,"oct":10,"october":10,"nov":11,"november":11,"dec":12,"december":12
}

def _try_parse_date(token: str) -> Optional[str]:
    token = token.strip().replace(",", "").strip()
    # ISO YYYY-MM-DD
    m_iso = re.match(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})$", token)
    if m_iso:
        y,mm,dd = m_iso.groups()
        try:
            d = datetime(int(y), int(mm), int(dd))
            return d.date().isoformat()
        except Exception:
            return None
    # DD/MM/YYYY or DD-MM-YYYY
    m = re.match(r"(\d{1,2})[\/\-](\d{1,2})[\/\-](\d{4})$", token)
    if m:
        dd,mm,y = m.groups()
        try:
            d = datetime(int(y), int(mm), int(dd))
            return d.date().isoformat()
        except Exception:
            return None
    # D Month YYYY or Month D YYYY
    parts = token.split()
    if len(parts) >= 3:
        # D Month YYYY
        if parts[0].isdigit() and parts[1].lower() in MONTHS and parts[2].isdigit():
            try:
                d = datetime(int(parts[2]), MONTHS[parts[1].lower()], int(parts[0]))
                return d.date().isoformat()
            except Exception:
                pass
        # Month D YYYY
        if parts[1].isdigit() and parts[0].lower() in MONTHS and parts[2].isdigit():
            try:
                d = datetime(int(parts[2]), MONTHS[parts[0].lower()], int(parts[1]))
                return d.date().isoformat()
            except Exception:
                pass
    # 'Mar 15 2025' pattern
    m2 = re.match(r"([A-Za-z]{3,9})\s+(\d{1,2})\s+(\d{4})$", token)
    if m2:
        mon,dd,y = m2.groups()
        mon_l = mon.lower()
        if mon_l in MONTHS:
            try:
                d = datetime(int(y), MONTHS[mon_l], int(dd))
                return d.date().isoformat()
            except Exception:
                pass
    return None

def extract_trip_dates(text: str) -> list[Dict[str, Any]]:
    """
    Extract trip date mentions. Returns list of dicts:
      - {"type":"datex", "date":"YYYY-MM-DD"}
      - {"type":"range", "start":"YYYY-MM-DD", "end":"YYYY-MM-DD"}
      - {"type":"text", "text":"raw snippet"}
    """
    if not text or not text.strip():
        return []
    candidates = []
    txt = text.replace("\u2013", "-").replace("\u2014", "-")
    # 1) explicit ranges with month names: "15 March 2025 - 20 March 2025"
    pat_range1 = re.compile(r"(\d{1,2}\s+(?:[A-Za-z]{3,9})\s+\d{4})\s*[-–]\s*(\d{1,2}\s+(?:[A-Za-z]{3,9})\s+\d{4})", flags=re.I)
    for m in pat_range1.finditer(txt):
        a,b = m.groups()
        da = _try_parse_date(a); db = _try_parse_date(b)
        if da and db:
            candidates.append({"type":"range","start":da,"end":db})
    # 2) ranges like "March 15 - 20, 2025"
    pat_range2 = re.compile(r"((?:[A-Za-z]{3,9})\s+\d{1,2})\s*[-–]\s*(\d{1,2}),\s*(\d{4})", flags=re.I)
    for m in pat_range2.finditer(txt):
        a_no_year, b_day, y = m.groups()
        a = f"{a_no_year} {y}"
        b = f"{b_day} {y}"
        da = _try_parse_date(a); db = _try_parse_date(b)
        if da and db:
            candidates.append({"type":"range","start":da,"end":db})
    # 3) numeric date ranges like "15/03/2025 - 20/03/2025"
    pat_range3 = re.compile(r"(\d{1,2}[\/\-]\d{1,2}[\/\-]\d{2,4})\s*[-–]\s*(\d{1,2}[\/\-]\d{1,2}[\/\-]\d{2,4})")
    for m in pat_range3.finditer(txt):
        a,b = m.groups()
        da = _try_parse_date(a); db = _try_parse_date(b)
        if da and db:
            candidates.append({"type":"range","start":da,"end":db})
    # 4) departure lists: "Departures: 01 Apr 2025, 15 Apr 2025"
    pat_list = re.compile(r"(?:Departures|Departure|Depart|Available dates|Dates|Start dates)[:\s]+([^\n]{0,150})", flags=re.I)
    for m in pat_list.finditer(txt):
        blob = m.group(1)
        parts = re.split(r"[;,]| and ", blob)
        for part in parts:
            d = _try_parse_date(part.strip())
            if d:
                candidates.append({"type":"datex","date":d})

    # 5) single explicit dates (several patterns)
    single_date_patterns = [
        r"\d{1,2}\s+(?:[A-Za-z]{3,9})\s+\d{4}",    # 15 March 2025
        r"(?:[A-Za-z]{3,9})\s+\d{1,2},?\s+\d{4}",  # March 15, 2025
        r"\d{4}[-/]\d{1,2}[-/]\d{1,2}",            # 2025-03-15
        r"\d{1,2}[\/\-]\d{1,2}[\/\-]\d{2,4}",      # 15/03/2025
    ]
    for pat in single_date_patterns:
        for m in re.finditer(pat, txt):
            token = m.group(0)
            d = _try_parse_date(token)
            if d:
                # avoid duplicates
                exists = False
                for c in candidates:
                    if c.get("type")=="single" and c.get("date")==d:
                        exists = True
                        break
                    if c.get("type")=="range" and (d==c.get("start") or d==c.get("end")):
                        exists = True
                        break
                if not exists:
                    candidates.append({"type":"single","date":d})
    # 6) weekly mention fallback like 'Every Saturday'
    pat_weekly = re.compile(r"\bEvery\s+(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)s?\b", flags=re.I)
    for m in pat_weekly.finditer(txt):
        candidates.append({"type":"text","text":m.group(0)})
    # 7) month-year fallback like 'March 2025'
    pat_month_year = re.compile(r"\b(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t)?(?:ember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s+\d{4}\b", flags=re.I)
    for m in pat_month_year.finditer(txt):
        candidates.append({"type":"text","text":m.group(0)})
    # deduplicate preserving order
    seen = set()
    ordered = []
    for c in candidates:
        key = json.dumps(c, sort_keys=True)
        if key not in seen:
            ordered.append(c)
            seen.add(key)
    return ordered

def make_selenium_driver(headless=True, window_size=(1200, 800)):
    opts = ChromeOptions()
    if headless:
        opts.add_argument("--headless=new")
    opts.add_argument("--disable-gpu")
    opts.add_argument("--no-sandbox")
    opts.add_argument("--disable-dev-shm-usage")
    opts.add_argument(f"--window-size={window_size[0]},{window_size[1]}")
    opts.add_argument("--disable-blink-features=AutomationControlled")
    try:
        service = ChromeService(ChromeDriverManager().install())
        driver = webdriver.Chrome(service=service, options=opts)
        driver.set_page_load_timeout(25)
        return driver
    except WebDriverException as e:
        print("Selenium driver failed to start:", e)
        return None

def fetch_rendered_html(url: str, driver) -> Optional[str]:
    try:
        driver.get(url)
        time.sleep(1.0)  # allow some JS to run
        return driver.page_source
    except (WebDriverException, TimeoutException):
        return None

def scrape_package_page(url: str, session: requests.Session, driver=None) -> Dict:
    result = {
        "title": None, "destination": None, "price": None, "currency": None,
        "duration": None, "url": url, "scraped_at": now_iso()
    }
    r = safe_request_get(url, session)
    html = None
    if r:
        html = r.text
    elif driver:
        html = fetch_rendered_html(url, driver)
    if not html:
        return result
    soup = make_soup(html)
    text = text_from_page(soup)
    title = extract_title(soup)
    if title:
        result["title"] = title
    price, currency = extract_price_currency(text)
    if price is not None:
        result["price"] = price
    if currency:
        result["currency"] = currency
    dur = extract_duration(text)
    if dur:
        result["duration"] = dur
    dest = extract_destination(soup, url)
    if dest:
        result["destination"] = dest
    try:
        result["dates"] = extract_trip_dates(text)
    except Exception:
        result["dates"] = []
    return result

def scrape_agency(agency: Dict, session: requests.Session, driver=None) -> Dict:
    """
    For an agency: find candidate package pages and scrape up to MAX_PACKAGE_PAGES_PER_SITE.
    """
    base_url = agency["url"]
    data = {
        "id": agency["id"],
        "name": agency["name"],
        "url": base_url,
        "packages": []
    }
    print(f"\n[+] Scraping agency: {agency['name']} -> {base_url}")
    r = safe_request_get(base_url, session)
    html = None
    if r:
        html = r.text
    elif driver:
        html = fetch_rendered_html(base_url, driver)
    if not html:
        print("  ! Could not fetch base page (requests & selenium failed). Skipping.")
        return data
    soup = make_soup(html)
    candidate_links = find_candidate_links(base_url, soup)
    if len(candidate_links) < 6:
        for a in soup.find_all("a", href=True):
            href = a["href"].strip()
            full = urljoin(base_url, href)
            lower = full.lower()
            if any(p in lower for p in ["/trips", "/tours", "/packages", "/experience", "/itinerary"]) and urlparse(full).netloc == urlparse(base_url).netloc:
                candidate_links.add(full)
    parsed = urlparse(base_url)
    likely_list_pages = set([
        urljoin(base_url, "/trips"),
        urljoin(base_url, "/packages"),
        urljoin(parsed.scheme + "://" + parsed.netloc, "/trips"),
        urljoin(parsed.scheme + "://" + parsed.netloc, "/packages"),
        urljoin(parsed.scheme + "://" + parsed.netloc, "/tours"),
    ])
    for p in likely_list_pages:
        if p not in candidate_links:
            r2 = safe_request_get(p, session)
            if r2:
                s2 = make_soup(r2.text)
                candidate_links |= find_candidate_links(p, s2)
    base_domain = urlparse(base_url).netloc
    candidate_links = {l for l in candidate_links if urlparse(l).netloc.endswith(base_domain)}
    if not candidate_links:
        print("  ! No candidate package links found on initial discovery. Trying Selenium to render base page...")
        if driver:
            rendered = fetch_rendered_html(base_url, driver)
            if rendered:
                s = make_soup(rendered)
                candidate_links |= find_candidate_links(base_url, s)
    candidate_list = list(candidate_links)[:MAX_PACKAGE_PAGES_PER_SITE]
    print(f"  - Found {len(candidate_list)} candidate package/list pages (will attempt to scrape up to {len(candidate_list)})")
    visited = set()
    for link in tqdm(candidate_list, desc=f"  Scraping pages for {agency['id']}", leave=False):
        if link in visited:
            continue
        visited.add(link)
        r3 = safe_request_get(link, session)
        html3 = r3.text if r3 else (fetch_rendered_html(link, driver) if driver else None)
        if not html3:
            continue
        s3 = make_soup(html3)
        inner_candidates = find_candidate_links(link, s3)
        if inner_candidates and len(inner_candidates) > 0:
            for p_link in list(inner_candidates)[:10]:
                if len(data["packages"]) >= MAX_PACKAGE_PAGES_PER_SITE:
                    break
                pkg = scrape_package_page(p_link, session, driver=driver)
                if pkg.get("title") or pkg.get("price"):
                    data["packages"].append(pkg)
                    time.sleep(SLEEP_BETWEEN_REQUESTS)
        else:
            pkg = scrape_package_page(link, session, driver=driver)
            if pkg.get("title") or pkg.get("price"):
                data["packages"].append(pkg)
        if len(data["packages"]) >= MAX_PACKAGE_PAGES_PER_SITE:
            break
        time.sleep(SLEEP_BETWEEN_REQUESTS)
    print(f"  -> Collected {len(data['packages'])} packages for {agency['name']}")
    return data

def main():
    session = requests.Session()
    driver = None
    try:
        driver = make_selenium_driver(headless=True)
        if driver:
            print("[*] Selenium driver started (headless Chrome).")
        else:
            print("[*] Selenium driver unavailable; continuing with requests-only mode.")
    except Exception as e:
        print("[!] Selenium init error:", e)
        driver = None

    results = []
    try:
        for agency in AGENCIES:
            try:
                ag_data = scrape_agency(agency, session, driver=driver)
                results.append(ag_data)
            except Exception as e:
                print(f"Error scraping {agency['name']}: {e}")
    finally:
        if driver:
            try:
                driver.quit()
            except Exception:
                pass

    out_file = "travel_packages.json"
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    print(f"\nSaved scraped data to {out_file} (agencies: {len(results)})")

if __name__ == "__main__":
    main()
