"""Website scanner (FR-3, FR-12): Playwright/Chromium crawl + consent-reject flow -> signals."""
import base64
import logging
import ipaddress
import os
import socket
from urllib.parse import urldefrag, urlparse

from .. import rulepack
from ..masking import mask_text

log = logging.getLogger("dpdp_guard.website")
MAX_PAGES = int(os.environ.get("DPDP_MAX_PAGES", "10"))
TRACKER_COOKIE_PREFIXES = ("_ga", "_gid", "_gat", "_gcl", "_fbp", "_fbc", "_hj", "_clck", "_clsk", "mp_", "ajs_",
                           "_uetsid", "_uetvid", "__utm", "_tt_", "_pin_", "li_", "bcookie", "IDE", "test_cookie")
SKIP_EXT = (".pdf", ".jpg", ".jpeg", ".png", ".gif", ".svg", ".zip", ".mp4", ".mp3", ".webp", ".doc", ".docx", ".xls", ".xlsx")

BANNER_JS = """(phrases) => {
  for (const el of document.querySelectorAll('body *')) {
    const st = getComputedStyle(el);
    const idc = ((el.id || '') + ' ' + (typeof el.className === 'string' ? el.className : '')).toLowerCase();
    const role = (el.getAttribute('role') || '').toLowerCase();
    const candidate = st.position === 'fixed' || st.position === 'sticky' || role.includes('dialog')
      || /cookie|consent|gdpr|cmp|onetrust|didomi|cookiebot|privacy-banner/.test(idc);
    if (!candidate || st.display === 'none' || st.visibility === 'hidden') continue;
    const t = (el.innerText || '').toLowerCase();
    if (t.length > 0 && t.length < 4000 && phrases.some(p => t.includes(p))) {
      const buttons = [...el.querySelectorAll('button,a,[role=button],input[type=button],input[type=submit]')]
        .map(b => (b.innerText || b.value || b.getAttribute('aria-label') || '').trim().toLowerCase()).filter(Boolean);
      return {text: t.slice(0, 300), buttons};
    }
  }
  return null;
}"""

CHECKBOX_JS = """() => [...document.querySelectorAll('input[type=checkbox]')].filter(c => c.checked).map(c => {
  const lab = (c.id && document.querySelector('label[for="' + c.id + '"]')) || c.closest('label') || c.parentElement;
  return ((lab && lab.innerText) || c.name || '').trim().slice(0, 200);
})"""

FORMS_JS = """(hints) => [...document.querySelectorAll('form')].map((f, i) => {
  const fields = [...f.querySelectorAll('input,select,textarea')].map(e =>
    [e.type, e.name, e.id, e.placeholder, e.getAttribute('autocomplete'), e.getAttribute('aria-label')].join(' ').toLowerCase());
  const pii = hints.filter(h => fields.some(x => x.includes(h)));
  return {index: i, action: f.getAttribute('action') || '', pii};
}).filter(f => f.pii.length)"""

LINKS_JS = """() => [...document.querySelectorAll('a[href]')].map(a => ({text: (a.innerText || '').trim().toLowerCase().slice(0, 100), href: a.href}))"""
HREFLANG_JS = """() => [...document.querySelectorAll('link[hreflang],a[hreflang]')].map(l => l.getAttribute('hreflang').toLowerCase())"""
FRAME_BANNER_JS = """(phrases) => {
  const t = (document.body && document.body.innerText || '').toLowerCase();
  if (!t || t.length > 4000 || !phrases.some(p => t.includes(p))) return null;
  const buttons = [...document.querySelectorAll('button,a,[role=button],input[type=button],input[type=submit]')]
    .map(b => (b.innerText || b.value || b.getAttribute('aria-label') || '').trim().toLowerCase()).filter(Boolean);
  return buttons.length ? {text: t.slice(0, 300), buttons} : null;
}"""
CLICK_JS = """(label) => {
  const els = [...document.querySelectorAll('button,a,[role=button],input[type=button],input[type=submit]')];
  const el = els.find(b => (b.innerText || b.value || b.getAttribute('aria-label') || '').trim().toLowerCase() === label);
  if (el) { el.click(); return true; } return false;
}"""


def _launch(p):
    exe = os.environ.get("CHROMIUM_PATH") or ("/opt/pw-browsers/chromium" if os.path.exists("/opt/pw-browsers/chromium") else None)
    kw = {"args": ["--no-sandbox"]}
    if exe:
        kw["executable_path"] = exe
    return p.chromium.launch(**kw)


def normalise(url: str) -> str:
    url = url.strip()
    if not urlparse(url).scheme:
        url = "https://" + url
    u = urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ValueError("Website URL must be http(s)://host")
    if os.environ.get("DPDP_ALLOW_PRIVATE") != "1":
        try:
            ips = {i[4][0] for i in socket.getaddrinfo(u.hostname, None)}
        except socket.gaierror:
            raise ValueError(f"Cannot resolve {u.hostname}")
        if any(not ipaddress.ip_address(ip).is_global for ip in ips):
            raise ValueError("Private/internal addresses are not allowed (set DPDP_ALLOW_PRIVATE=1 for local testing)")
    return url


def _site(host: str) -> str:
    """Registrable domain via the Public Suffix List (tldextract, bundled snapshot): example.com, example.co.in."""
    from ..validators import tldextract  # configured for offline use
    ext = tldextract.extract((host or "").lower().rstrip("."))
    return ".".join(p for p in (ext.domain, ext.suffix) if p) or (host or "").lower()


_PUBLIC_CACHE: dict[str, bool] = {}


def _is_public(host: str) -> bool:
    """True when every address the host resolves to is public. Cached per host."""
    if os.environ.get("DPDP_ALLOW_PRIVATE") == "1":
        return True
    host = (host or "").lower()
    if host not in _PUBLIC_CACHE:
        try:
            ips = {i[4][0] for i in socket.getaddrinfo(host, None)}
            _PUBLIC_CACHE[host] = bool(ips) and all(ipaddress.ip_address(ip.split("%")[0]).is_global for ip in ips)
        except (socket.gaierror, ValueError):
            _PUBLIC_CACHE[host] = False
    return _PUBLIC_CACHE[host]


def _guard(route):
    """Every request the browser makes (pages, redirects, scripts, images) must go to a public http(s) host."""
    u = urlparse(route.request.url)
    if u.scheme in ("data", "blob", "about"):
        return route.continue_()
    if u.scheme not in ("http", "https") or not _is_public(u.hostname):
        return route.abort("blockedbyclient")
    return route.continue_()


def _new_context(browser):
    ctx = browser.new_context(viewport={"width": 1280, "height": 800}, ignore_https_errors=False,
                              user_agent="Mozilla/5.0 (X11; Linux x86_64) DPDPGuard/1.1 Chrome/130 Safari/537.36")
    ctx.route("**/*", _guard)
    return ctx


def _goto(page, url, timeout=30000):
    log.info("open %s", url)
    resp = page.goto(url, wait_until="load", timeout=timeout)
    if resp is None or not resp.ok or resp.status in (204, 205):
        raise RuntimeError(f"Page unavailable ({resp.status if resp else 'no response'})")
    try:
        page.wait_for_load_state("networkidle", timeout=6000)
    except Exception:
        pass
    page.wait_for_timeout(800)
    return resp


def _match_trackers(urls, trackers, site_host):
    found = {}
    for r in urls:
        low = r.lower()
        for key, name in trackers.items():
            if key in low and key not in site_host:
                found.setdefault(name, urlparse(r).hostname)
    return found


def _score_link(link, cfg):
    t = link["text"] + " " + urlparse(link["href"]).path.lower()
    for i, k in enumerate(cfg["crawl_priority"]):
        if k in t:
            return i
    return len(cfg["crawl_priority"])


def _find_banner(page, cfg):
    """Banner in the page itself, or inside an iframe (some consent platforms)."""
    b = page.evaluate(BANNER_JS, cfg["consent_banner"])
    if b:
        return {**b, "frame": "main"}
    for fr in page.frames[1:]:
        try:
            b = fr.evaluate(FRAME_BANNER_JS, cfg["consent_banner"])
        except Exception:
            continue
        if b:
            return {**b, "frame": fr.url or "iframe"}
    return None


def _click_everywhere(page, label):
    for fr in page.frames:
        try:
            if fr.evaluate(CLICK_JS, label):
                return True
        except Exception:
            continue
    return False


def _sitemap_urls(ctx, base_url, limit=200):
    """URLs from /sitemap.xml (one level of sitemap index)."""
    import re
    from urllib.parse import urljoin
    out, todo = [], [urljoin(base_url, "/sitemap.xml")]
    for _ in range(4):
        if not todo or len(out) >= limit:
            break
        nxt = todo.pop(0)
        h = urlparse(nxt).hostname
        # Direct requests bypass the browser guard, so check the host here and do not follow redirects
        if urlparse(nxt).scheme not in ("http", "https") or _site(h) != _site(urlparse(base_url).hostname) \
                or not _is_public(h):
            continue
        try:
            r = ctx.request.get(nxt, timeout=15000, max_redirects=0)
            if not r.ok:
                continue
            locs = re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", r.text())
        except Exception:
            continue
        for u in locs:
            (todo if u.lower().endswith(".xml") else out).append(u)
    return out[:limit]


def _page_info(page, cfg, link_text=""):
    return {"url": page.url, "link_text": link_text, "text": page.inner_text("body").lower(),
            "lang": (page.evaluate("document.documentElement.lang") or "").lower(),
            "forms": page.evaluate(FORMS_JS, cfg["pii_input_hints"]), "checked": page.evaluate(CHECKBOX_JS),
            "hreflang": page.evaluate(HREFLANG_JS)}


def scan_website(url: str, progress=lambda m: None, activity=lambda text: None,
                 outcome=lambda step, state: None) -> dict:
    from playwright.sync_api import sync_playwright

    cfg = rulepack.load()["website"]
    url = normalise(url)
    signals, skipped, errors = [], set(), []
    add = lambda rule, ev: signals.append({"rule_id": rule, "evidence": ev})

    with sync_playwright() as p:
        browser = _launch(p)
        try:
            # ---------- Pass 1: crawl without interacting (what a visitor gets before choosing) ----------
            ctx = _new_context(browser)
            page = ctx.new_page()
            requests = []
            page.on("request", lambda r: requests.append(r.url))
            try:
                activity("Opening the first page")
                resp = _goto(page, url, 45000)
            except Exception as e:
                raise RuntimeError(f"Could not load {url}: {str(e).splitlines()[0]}")
            final_url = page.url
            site_host = urlparse(final_url).hostname or ""
            headers = {k.lower(): v for k, v in (resp.all_headers() if resp else {}).items()}
            shot = base64.b64encode(page.screenshot(type="jpeg", quality=55)).decode()
            banner = _find_banner(page, cfg)

            if urlparse(final_url).scheme != "https":
                add("WEB-SEC-001", {"url": final_url, "snippet": "Page served over plain HTTP"})
            missing = [h for h in cfg["security_headers"] if h not in headers]
            if missing:
                add("WEB-SEC-002", {"url": final_url, "snippet": "Missing: " + ", ".join(missing)})

            activity("Finding links and checking the sitemap")
            pages = [_page_info(page, cfg)]
            seen, queue = {urldefrag(final_url)[0]}, []
            for link in page.evaluate(LINKS_JS):
                h = urldefrag(link["href"])[0]
                pu = urlparse(h)
                if pu.scheme in ("http", "https") and _site(pu.hostname) == _site(site_host) and h not in seen \
                        and not pu.path.lower().endswith(SKIP_EXT):
                    seen.add(h)
                    queue.append(link)
            for u in _sitemap_urls(ctx, final_url):
                h = urldefrag(u)[0]
                pu = urlparse(h)
                if _site(pu.hostname) == _site(site_host) and h not in seen and not pu.path.lower().endswith(SKIP_EXT):
                    seen.add(h)
                    queue.append({"text": "", "href": h, "from": "sitemap"})
            queue.sort(key=lambda link: _score_link(link, cfg))
            selected = queue[:max(0, MAX_PAGES - 1)]
            for index, link in enumerate(selected, start=2):
                rank = _score_link(link, cfg)
                priorities = cfg["crawl_priority"]
                hint = f" · {priorities[rank]}" if rank < len(priorities) else ""
                activity(f"Opening page {index} of {len(selected) + 1}{hint} · {len(pages)} loaded")
                try:
                    _goto(page, link["href"])
                    pages.append(_page_info(page, cfg, link["text"]))
                except Exception as e:
                    errors.append(f"Could not open {link['href']}: {str(e).splitlines()[0][:120]}")

            activity(f"Checking forms and trackers · {len(pages)} of {len(selected) + 1} pages loaded")
            trackers = _match_trackers(requests, cfg["trackers"], site_host)
            cookies = [{"name": c["name"], "domain": c["domain"],
                        "tracker": c["name"].startswith(TRACKER_COOKIE_PREFIXES),
                        "third_party": _site(c["domain"].lstrip(".")) != _site(site_host)}
                       for c in ctx.cookies()]
            tracker_cookies = [c for c in cookies if c["tracker"] or c["third_party"]]
            ctx.close()

            for name, host in trackers.items():
                add("WEB-CON-001", {"url": final_url, "snippet": f"{name} ({host}) loaded before any consent choice"})
            if trackers or tracker_cookies:
                if not banner:
                    add("WEB-CON-002", {"url": final_url, "snippet": f"{len(trackers)} tracker(s), {len(tracker_cookies)} non-essential cookie(s), no consent banner detected"})
            else:
                skipped.add("WEB-CON-002")

            preselected = False
            forms = []
            for pg in pages:
                for label in pg["checked"]:
                    if any(w in label.lower() for w in cfg["consent_checkbox_words"]):
                        preselected = True
                        add("WEB-CON-003", {"url": pg["url"], "snippet": mask_text(label)})
                for f in pg["forms"]:
                    forms.append({**f, "url": pg["url"]})
                    add("WEB-INV-001", {"url": pg["url"], "snippet": "Form collects: " + ", ".join(f["pii"])})

            # ---------- Pass 2: banner options + reject flow ----------
            outcome("Crawling website", "partial" if len(pages) < len(selected) + 1 else "done")
            progress("Testing consent banner")
            reject_result = reject_label = preferences = None
            if banner:
                btns = banner["buttons"]
                find = lambda words: next((b for b in btns if any(w == b or w in b for w in words)), None)
                reject_label = find(cfg["reject_buttons"])
                if not reject_label:
                    add("WEB-CON-005", {"url": final_url, "snippet": "Banner buttons: " + ", ".join(btns[:6] or ["none"])})
                preferences = find(cfg["preference_buttons"])
                if not preferences:
                    add("WEB-CON-006", {"url": final_url, "snippet": "No manage/preferences option in banner"})
                if reject_label:
                    activity("Looking for the Reject button in a fresh session")
                    ctx2 = _new_context(browser)
                    pg2 = ctx2.new_page()
                    try:
                        _goto(pg2, final_url)
                        if _click_everywhere(pg2, reject_label):
                            activity("Checking tracker requests after rejection")
                            pg2.wait_for_timeout(1500)
                            after = []
                            pg2.on("request", lambda r: after.append(r.url))
                            _goto(pg2, final_url)
                            late = _match_trackers(after, cfg["trackers"], site_host)
                            reject_result = {"button": reject_label, "trackers_after_reject": list(late)}
                            for name, host in late.items():
                                add("WEB-CON-004", {"url": host, "snippet": f"{name} loaded after clicking '{reject_label}'"})
                        else:
                            skipped.add("WEB-CON-004")
                            errors.append(f"Could not click the banner's '{reject_label}' button")
                    except Exception as e:
                        skipped.add("WEB-CON-004")
                        errors.append(f"Reject-flow check failed: {str(e).splitlines()[0][:120]}")
                    finally:
                        ctx2.close()
                else:
                    skipped.add("WEB-CON-004")
            else:
                skipped.update({"WEB-CON-004", "WEB-CON-005", "WEB-CON-006"})
        finally:
            browser.close()

    # ---------- Notice analysis ----------
    def is_privacy(pg):
        t = pg.get("link_text", "") + " " + urlparse(pg["url"]).path.lower()
        return any(k in t for k in cfg["privacy_link"])

    notice = next((pg for pg in pages if is_privacy(pg) and len(pg["text"]) > 500), None)
    contact_pages = [pg for pg in pages if any(k in pg.get("link_text", "") + urlparse(pg["url"]).path.lower()
                                               for k in ("contact", "grievance", "complaint", "dpo", "support"))]
    notice_rules = set(cfg["notice_phrases"]) | {"WEB-NOT-006"}
    if not notice:
        add("WEB-NOT-001", {"url": final_url, "snippet": f"No privacy notice found in {len(pages)} crawled page(s)"})
        skipped.update(notice_rules)
    else:
        wide = {"WEB-DPO-001", "WEB-GRV-001"}  # also look at contact / grievance pages
        for rule, phrases in cfg["notice_phrases"].items():
            text = notice["text"] + (" " + " ".join(pg["text"] for pg in contact_pages) if rule in wide else "")
            if not any(ph in text for ph in phrases):
                add(rule, {"url": notice["url"], "snippet": "None of: " + ", ".join(phrases[:4])})
        if notice["lang"] and notice["lang"].split("-")[0] not in cfg["indian_langs"]:
            add("WEB-NOT-006", {"url": notice["url"], "snippet": f"Notice language: {notice['lang']}"})

    # Indian-language availability
    langs = cfg["indian_langs"]
    hreflangs = [h for pg in pages for h in pg["hreflang"]]
    all_text = " ".join(pg["text"][:20000] for pg in pages)
    indic = {h for h in hreflangs if h.split("-")[0] in langs and h.split("-")[0] != "en"}
    indic |= {n for n in cfg["indian_language_names"] if n in all_text}
    indic |= {pg["lang"] for pg in pages if pg["lang"] and pg["lang"].split("-")[0] in langs and not pg["lang"].startswith("en")}
    if not indic:
        add("WEB-NOT-012", {"url": final_url, "snippet": "No hreflang, language switch or page in an Indian language found"})

    return {
        "signals": signals, "skipped": skipped, "errors": errors,
        "observations": {
            "WEB-SEC-001": urlparse(final_url).scheme == "https",
            "WEB-SEC-002": not missing,
            "WEB-NOT-001": notice is not None,
            "WEB-CON-001": not trackers,
            "WEB-CON-002": bool(banner) if trackers or tracker_cookies else None,
            "WEB-CON-003": not preselected,
            "WEB-CON-004": None if reject_result is None else not reject_result["trackers_after_reject"],
            "WEB-CON-005": bool(reject_label) if banner else None,
            "WEB-CON-006": bool(preferences) if banner else None,
        },
        "inventory": {
            "final_url": final_url, "privacy_url": notice["url"] if notice else None,
            "consent_banner": bool(banner), "banner_buttons": banner["buttons"][:8] if banner else [],
            "banner_location": banner["frame"] if banner else None,
            "reject_flow": reject_result,
            "pages": [{"url": pg["url"], "lang": pg["lang"]} for pg in pages],
            "trackers": [{"name": n, "host": h} for n, h in trackers.items()],
            "cookies": cookies, "forms": forms,
            "headers_present": [h for h in cfg["security_headers"] if h in headers],
            "requests": len(requests), "screenshot": shot,
            "indian_languages": sorted(indic),
        },
    }
