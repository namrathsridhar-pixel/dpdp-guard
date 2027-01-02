"""Public website scan V1 (spec WS-01 to WS-05): a bounded, scope-checked browser collector.

The collector only *observes*. It returns typed observations (page attempts, notice candidates, forms,
consent journeys, network services); website_rules.evaluate() turns them into rule outcomes.

Safety and privacy:
- Every request the browser makes is checked when it is made: http(s) only, public destinations only
  (private, loopback, link-local, reserved and metadata addresses, IPv4 and IPv6, are refused).
- Main-frame navigation stays on the approved hosts (the entered host and its www variant); third-party
  resources are allowed so their behaviour can be observed, but are never crawled.
- TLS certificates are validated. Redirects, requests, page waits and total run time are bounded.
- Nothing is submitted, no form is filled and only verified consent controls inside the banner are clicked.
- Persisted evidence holds URLs without query strings, header names, cookie names and categories,
  structural observations and counts. No cookie values, field values, request bodies or full HTML.
- Every connection of the browser passes gate.py, which looks up an address once and connects to that one. So a
  redirect in a frame, a WebSocket or a name server that changes its answer does not lead inside a network.
Known limitation: where a company proxy makes the connection, that proxy looks the name up again.
"""

from __future__ import annotations

import copy
import ipaddress
import logging
import os
import re
import socket
import time
from urllib.parse import parse_qsl, unquote, urldefrag, urljoin, urlparse

from .. import childenv, datatypes, rulepack, whyfailed
from . import gate, published, website_rules
from .gate import ip_is_public
from .repo import split_ident

log = logging.getLogger("dpdp_guard.website")
MAX_PAGES = int(os.environ.get("DPDP_MAX_PAGES", "10"))


def _tracker_cookie(name):
    return bool(
        re.fullmatch(
            r"(?:_ga|_gid|_gat|_gcl|_fbp|_fbc|_clck|_clsk|_uetsid|_uetvid|bcookie|IDE|test_cookie)(?:_[A-Za-z0-9_-]+)?|(?:_hj|mp_|ajs_|__utm|_tt_|_pin_|li_)[A-Za-z0-9_-]+",
            name,
        )
    )


def _measurement(url):
    """Classify the request while in memory. Keep no path, query or parameter values."""
    parsed = urlparse(url)
    if parsed.path.rstrip("/") not in ("/g/collect", "/collect", "/j/collect", "/mp/collect"):
        return ""
    params = dict(parse_qsl(parsed.query[:8192], keep_blank_values=False))
    if (
        params.get("v") in ("1", "2")
        and re.fullmatch(r"(?:G|UA)-[\w-]+", params.get("tid", ""))
        and (params.get("en") or params.get("t"))
    ):
        return "Google Analytics"
    return "Possible measurement endpoint"


_PLUGIN = re.compile(r"/(?:sdk|all)(?:/debug)?\.js/?$|/sdk/xfbml\.[\w.]+\.js$")  # Facebook's page plugin, chat or login
_PLAYERS = ("youtube.com", "youtube-nocookie.com")


def embedded(url, frames):
    """The name of a video or plugin that made this request, or "". frames: the address of the frame that asked, and of the
    frames around it. The player of YouTube calls the advertising server of Google by itself: that is no advertisement of the
    site. The plugin of Facebook comes from the host of its pixel. What they collect is a question for a person."""

    def of(host, *names):
        return any(host == n or host.endswith("." + n) for n in names)

    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if host == "connect.facebook.net" and _PLUGIN.search(parsed.path):
        return "Facebook plugin"
    if of(host, "doubleclick.net") and any(of((urlparse(f).hostname or "").lower(), *_PLAYERS) for f in frames):
        return "Embedded YouTube video"
    return ""


def _frames(request):
    """The address of the frame that made a request and of every frame around it."""
    out = []
    try:
        frame = request.frame
        while frame and len(out) < 10:
            out.append(frame.url)
            frame = frame.parent_frame
    except Exception:  # a service worker has no frame, and a frame can be gone
        pass
    return out


SKIP_EXT = (
    ".jpg",
    ".jpeg",
    ".png",
    ".gif",
    ".svg",
    ".zip",
    ".mp4",
    ".mp3",
    ".webp",
    ".doc",
    ".docx",
    ".xls",
    ".xlsx",
    ".css",
    ".js",
    # downloads: Chromium aborts these navigations, so they would count as failed page attempts
    ".ico",
    ".bmp",
    ".tif",
    ".tiff",
    ".avif",
    ".heic",
    ".woff",
    ".woff2",
    ".ttf",
    ".otf",
    ".eot",
    ".webm",
    ".mov",
    ".avi",
    ".mkv",
    ".wav",
    ".ogg",
    ".flac",
    ".m4a",
    ".m4v",
    ".ppt",
    ".pptx",
    ".odt",
    ".ods",
    ".odp",
    ".rtf",
    ".epub",
    ".chm",
    ".exe",
    ".msi",
    ".msix",
    ".dmg",
    ".pkg",
    ".deb",
    ".rpm",
    ".apk",
    ".appimage",
    ".iso",
    ".img",
    ".bin",
    ".tar",
    ".tgz",
    ".gz",
    ".bz2",
    ".xz",
    ".zst",
    ".7z",
    ".rar",
    ".whl",
    ".jar",
    ".war",
    ".nupkg",
)
UNSUPPORTED_DOC = (".pdf",)
SKIPPED_MEDIA = {"image", "media", "font"}  # first-party only, see Collector._context
JOURNEY_MIN_S = 10  # a consent journey loads the home page up to three times; it does not start with less time left


def limits() -> dict:
    """Crawl limits from the rule pack."""
    d = rulepack.load()["website_v1"]["limits"]
    env = lambda k, v: int(os.environ.get(k, v))
    return {
        "default_pages": env("DPDP_MAX_PAGES", d["default_pages"]),
        "page_cap": env("DPDP_WEB_PAGE_CAP", d["page_cap"]),
        "page_timeout_ms": env("DPDP_WEB_PAGE_TIMEOUT", d["page_timeout_ms"]),
        "max_redirects": d["max_redirects"],
        "max_requests": d["max_requests_per_journey"],
        "time_budget_s": env("DPDP_WEB_TIME_BUDGET", d["time_budget_s"]),
        "sitemap_urls": d["sitemap_urls"],
        "observe_ms": env("DPDP_WEB_OBSERVE_MS", d["observe_after_action_ms"]),
    }


# ---------------------------------------------------------------- URL handling (WS-02.1)
def prepare_url(raw: str) -> str:
    """Trim, default to HTTPS, keep the path, drop the fragment; refuse credentials and sensitive query input."""
    s = (raw or "").strip()
    if not s or any(ch.isspace() for ch in s):
        raise ValueError("Enter a website address without spaces, for example example.com")
    if "://" not in s:
        s = "https://" + s
    u = urlparse(s)
    if u.scheme not in ("http", "https"):
        raise ValueError("Only http:// and https:// websites can be scanned")
    if u.username or u.password or "@" in u.netloc:
        raise ValueError("Remove the user name or password from the address; scans never use credentials")
    if not u.hostname or "." not in u.hostname.strip(".") and u.hostname != "localhost":
        raise ValueError("Enter a full website address, for example example.com")
    keys = {k.lower() for k, _ in parse_qsl(u.query, keep_blank_values=True)}
    sens = [
        k
        for k in keys
        if any(
            k == w or re.search(r"(^|[_\-.])" + re.escape(w) + r"($|[_\-.])", k)
            for w in rulepack.load()["website_v1"]["sensitive_query_keys"]
        )
    ]
    if sens:
        raise ValueError("Remove sensitive query parameters and try again")
    try:
        host = u.hostname.encode("idna").decode("ascii").lower()
    except UnicodeError:
        raise ValueError("The host name is not valid")
    port = f":{u.port}" if u.port else ""
    if safe_path(u.path) != (u.path or "/"):
        raise ValueError("Remove personal identifiers or credentials from the website path")
    return f"{u.scheme}://{host}{port}{u.path or '/'}"


def safe_path(path):
    """Avoid retaining identifiers and opaque tokens in page locations."""
    path = path or "/"
    if re.search(
        r"@|[?#]|[0-9]{7,}|[A-Za-z0-9_-]{32,}|[A-Z]{5}[0-9]{4}[A-Z]|(?:token|password|secret|session)[=/]",
        unquote(path),
        re.I,
    ):
        return "/[redacted]"
    return path


def safe_url(url: str) -> str:
    """URL safe to persist: scheme, host, port and path only."""
    u = urlparse(url or "")
    if u.scheme not in ("http", "https"):
        return u.scheme + ":" if u.scheme else ""
    port = f":{u.port}" if u.port else ""
    return f"{u.scheme}://{(u.hostname or '').lower()}{port}{safe_path(u.path)}"


def _shortened(url: str) -> bool:
    """True when safe_url leaves out something that decides which page opens: "?page=3" or "#/privacy"."""
    u = urlparse(url or "")
    return bool(u.query) or u.fragment.startswith(("/", "!"))


def approved_hosts(url: str) -> set[str]:
    """Hosts the crawler may visit for a starting URL (the site and its www variant)."""
    h = (urlparse(url).hostname or "").lower()
    return {h, h.removeprefix("www.") if h.startswith("www.") else "www." + h}


# ---------------------------------------------------------------- destination policy (WS-02.2/3)
_PUBLIC_CACHE: dict[str, tuple[bool, float]] = {}
_PUBLIC_FOR = 60  # seconds: an address can change, and one failed lookup must not block a site until the next start


def _is_public(host: str) -> bool:
    """True when every address the host resolves to is public. Kept for a minute; a failed lookup is not kept."""
    if os.environ.get("DPDP_ALLOW_PRIVATE") == "1":  # isolated local testing only; never set on deployed workers
        return True
    host = (host or "").lower().strip("[]")
    kept = _PUBLIC_CACHE.get(host)
    if kept is None or time.monotonic() - kept[1] > _PUBLIC_FOR:
        try:
            try:
                ips = {str(ipaddress.ip_address(host))}
            except ValueError:
                ips = {i[4][0] for i in socket.getaddrinfo(host, None)}
            kept = _PUBLIC_CACHE[host] = (bool(ips) and all(ip_is_public(ip) for ip in ips), time.monotonic())
        except (socket.gaierror, ValueError, UnicodeError):
            _PUBLIC_CACHE.pop(host, None)
            return False
    return kept[0]


# Demo mode (brief §10): the app serves its own demo website under /demo-site/ on the loopback port it runs on.
# Only that exact origin and path prefix is exempt from the private-address guard, and only with DPDP_DEMO_SITE=1.
# The demo pages load two well-known tracker URLs; in a demo scan Chromium resolves those hosts to the local app,
# which answers with an inert stub, so no request leaves the machine.
DEMO_PREFIX = "/demo-site/"
DEMO_TRACKERS = ("www.google-analytics.com", "connect.facebook.net")


def demo_port() -> int:
    """Port the app serves the demo site on (DPDP_DEMO_PORT, default 8000)."""
    try:
        return int(os.environ.get("DPDP_DEMO_PORT", "8000"))
    except ValueError:
        return 8000


def is_demo_site(url: str) -> bool:
    """True only for the app's own demo-site pages, in demo mode."""
    if os.environ.get("DPDP_DEMO_SITE") != "1":
        return False
    u = urlparse(url)
    return (
        u.scheme == "http"
        and (u.hostname or "") in ("127.0.0.1", "localhost")
        and (u.port or 80) == demo_port()
        and u.path.startswith(DEMO_PREFIX)
    )


def destination_decision(
    url: str, approved: set[str], main_navigation: bool, demo: bool = False, inside: dict | None = None
) -> str | None:
    """None when allowed, otherwise the reason it is blocked. demo: this scan targets the app's own demo site. inside: the
    one internal website that an Admin allowed for this scan."""
    u = urlparse(url)
    if u.scheme in ("data", "blob", "about"):
        return None
    if u.scheme not in ("http", "https"):
        return "scheme not allowed"
    if is_demo_site(url) or (demo and (u.hostname or "").lower() in DEMO_TRACKERS):
        return (
            None
            if not main_navigation or (u.hostname or "").lower() in approved
            else f"navigation outside approved hosts ({(u.hostname or '').lower()})"
        )
    if not _listed(u, inside) and not _is_public(u.hostname or ""):
        return "private, local or reserved destination"
    if main_navigation and (u.hostname or "").lower() not in approved:
        return f"navigation outside approved hosts ({(u.hostname or '').lower()})"
    return None


def _listed(u, inside: dict | None) -> bool:
    try:
        port = u.port or (443 if u.scheme == "https" else 80)
    except ValueError:
        return False
    return bool(inside) and ((u.hostname or "").lower(), port) == (inside["host"], inside["port"])


INSIDE = (
    "This address is inside a network. The quick check reads public websites only. In My organisation an Admin can allow an "
    "internal website under Allowed servers."
)


def inside_a_network(url: str) -> bool:
    """True when the address itself says that it is not public: 10.0.0.5, localhost, intranet, portal.internal. Nobody is
    asked for the address of a name here; the scan does that before it opens a page."""
    host = (urlparse(url).hostname or "").lower()
    if os.environ.get("DPDP_ALLOW_PRIVATE") == "1" or is_demo_site(url):
        return False
    try:
        return not ip_is_public(host)
    except ValueError:
        return "." not in host or host.endswith(
            (".local", ".internal", ".intranet", ".lan", ".corp", ".home", ".localhost")
        )


def normalise(url: str) -> str:
    """Compatibility wrapper: prepared URL whose host must be public."""
    url = prepare_url(url)
    if not _is_public(urlparse(url).hostname) and not is_demo_site(url):
        raise ValueError(INSIDE)
    return url


def _site(host: str) -> str:
    """Registrable domain (Public Suffix List). Used only to label first- vs third-party cookies, never for scope."""
    from ..validators import tldextract

    ext = tldextract.extract((host or "").lower().rstrip("."))
    return ".".join(p for p in (ext.domain, ext.suffix) if p) or (host or "").lower()


class BrowserUnavailable(Exception):
    """Chromium could not be started, so the website checks are marked Not tested."""

    pass


def _maps(demo: bool) -> dict:
    """Hosts that are answered on this computer: the two trackers of the demo, and what a test asked for."""
    here = {h: ("127.0.0.1", demo_port()) for h in DEMO_TRACKERS} if demo else {}
    if os.environ.get("DPDP_ALLOW_PRIVATE") == "1":
        for host, to, port in re.findall(
            r"MAP (\S+) (~NOTFOUND|[\d.]+)(?::(\d+))?", os.environ.get("DPDP_CHROMIUM_ARGS", "")
        ):
            here.setdefault(host, None if to == "~NOTFOUND" else (to, int(port or 80)))
    return here


def _gate(demo=False, inside=None) -> gate.Gate:
    return gate.Gate(_maps(demo), is_demo_site, os.environ.get("DPDP_ALLOW_PRIVATE") == "1", inside)


# With a gate the browser has one way out. It looks up no name itself, and a call between browsers (WebRTC), which would go
# past a proxy, is not made.
ONE_WAY = (
    "--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1",
    "--webrtc-ip-handling-policy=disable_non_proxied_udp",
    "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",  # its name in other versions of the browser
    "--disable-quic",
)


_SANDBOX = {"works": True}  # until one start has shown that this computer does not allow it


def sandbox_wanted() -> bool:
    """The browser's own walls around a page. They need an ordinary user, never root. DPDP_BROWSER_SANDBOX=0: without."""
    root = hasattr(os, "geteuid") and os.geteuid() == 0
    return _SANDBOX["works"] and not root and os.environ.get("DPDP_BROWSER_SANDBOX", "1") != "0"


def _launch(p, out: gate.Gate | None = None):
    """The browser. A scan gives it a gate. Without one it only shows pages that the app made itself."""
    exe = os.environ.get("CHROMIUM_PATH") or (
        "/opt/pw-browsers/chromium" if os.path.exists("/opt/pw-browsers/chromium") else None
    )
    more = [a for a in os.environ.get("DPDP_CHROMIUM_ARGS", "").split("||") if a]
    kw: dict = {"env": childenv.plain()}  # a page that breaks out of the browser finds no password there
    if out:
        kw["proxy"] = {"server": out.address, "bypass": "<-loopback>"}
        more = [*ONE_WAY, *(a for a in more if not re.match(r"--(no-proxy|proxy|host-resolver)", a))]
    kw["args"] = more
    if exe:
        kw["executable_path"] = exe
    if sandbox_wanted():
        try:
            browser = p.chromium.launch(**kw, chromium_sandbox=True)
            browser.new_page().close()  # on some computers it starts, and then no page opens
            return browser
        except Exception:
            _SANDBOX["works"] = False
            log.warning("The browser runs without its own sandbox: this computer does not allow it. See hosting.md.")
    try:
        return p.chromium.launch(**kw, chromium_sandbox=False)
    except Exception:
        raise BrowserUnavailable() from None


# ---------------------------------------------------------------- page scripts (read-only)
# Consent tools often draw their banner inside a shadow root, which querySelectorAll does not enter. A closed one cannot be
# read by anybody; then the name of the tool is all there is (CMP_JS).
DEEP_JS = r"""const deep = (sel, root = document) => { const out = [...root.querySelectorAll(sel)];
    for (const h of root.querySelectorAll('*')) if (h.shadowRoot) out.push(...deep(sel.replace(/^body /, ''), h.shadowRoot)); return out; };
  const BUTTONS = 'button,a,[role=button],input[type=button],input[type=submit]';
  const words = b => (b.innerText || b.value || b.getAttribute('aria-label') || '').replace(/\s+/g, ' ').trim().toLowerCase();"""
BANNER_JS = r"""([phrases, controls]) => {
  @DEEP@
  const up = e => e.parentElement || (e.getRootNode() instanceof ShadowRoot ? e.getRootNode().host : null);
  const vis = el => { const st = getComputedStyle(el); const r = el.getBoundingClientRect();
    if (st.display === 'none' || st.visibility === 'hidden' || !r.width || !r.height) return false;
    // a banner that faded out or slid out of the window after a choice is still in the page, but nobody can see it
    for (let e = el; e && e !== document.body; e = up(e)) {
      const s = getComputedStyle(e), b = e.getBoundingClientRect();
      if (+s.opacity < 0.05) return false;
      if (s.position === 'fixed' && (b.bottom <= 1 || b.top >= innerHeight - 1 || b.right <= 1 || b.left >= innerWidth - 1)) return false;
    }
    return true; };
  const take = (el, t, buttons) => {
    deep('[data-dpdp-banner]').forEach(x => x.removeAttribute('data-dpdp-banner'));
    el.setAttribute('data-dpdp-banner', '1');
    return {text: t.slice(0, 4000), buttons}; };
  let fallback = null;  // a matching container without controls, used only if nothing better exists
  let plain = null;  // an ordinary block that asks about cookies and holds a control to accept or refuse them
  for (const el of deep('body *')) {
    if (el.matches('button,a,input,select,textarea,[role=button],[role=link],script,style')) continue;  // a footer "Cookie settings" control is not a banner
    const st = getComputedStyle(el);
    const idc = ((el.id || '') + ' ' + (typeof el.className === 'string' ? el.className : '')).toLowerCase();
    const role = (el.getAttribute('role') || '').toLowerCase();
    const candidate = st.position === 'fixed' || st.position === 'sticky' || role.includes('dialog')
      || /cookie|consent|gdpr|cmp|onetrust|didomi|cookiebot|privacy-banner/.test(idc);
    const t = (el.innerText || '').toLowerCase();
    if (!t.length || t.length > 30000 || (!candidate && t.length > 1500) || !phrases.some(p => t.includes(p)) || !vis(el)) continue;
    const buttons = [...el.querySelectorAll(BUTTONS)].filter(vis).map(words).filter(Boolean);
    const asks = buttons.some(b => controls.includes(b));
    if (!candidate) { if (asks && (!plain || t.length <= plain.t.length)) plain = {el, t, buttons}; continue; }
    if (t.length > 4000 && !asks) continue;  // the page itself, not a banner
    if (!buttons.length) { if (!fallback) fallback = {el, t}; continue; }
    return take(el, t, buttons);
  }
  if (plain) return take(plain.el, plain.t, plain.buttons);
  if (fallback) return take(fallback.el, fallback.t, []);
  return null;
}""".replace("@DEEP@", DEEP_JS)
# A consent tool that was loaded, by the names of its objects and scripts. Then "no banner" may only mean "not seen by us".
CMP_JS = r"""() => {
  const names = {OneTrust: 'OneTrust', Cookiebot: 'Cookiebot', UC_UI: 'Usercentrics', Didomi: 'Didomi', __tcfapi: 'a consent tool (TCF)',
    CookieYes: 'CookieYes', getCkyConsent: 'CookieYes', Osano: 'Osano', _iub: 'iubenda', truste: 'TrustArc', Termly: 'Termly',
    complianz: 'Complianz', klaro: 'Klaro', CookieConsent: 'CookieConsent', axeptioSettings: 'Axeptio', Securiti: 'Securiti'};
  for (const [k, v] of Object.entries(names)) if (window[k]) return v;
  const src = [...document.scripts].map(x => x.src || '').join(' ').toLowerCase();
  const m = src.match(/onetrust|cookiebot|usercentrics|didomi|cookieyes|osano|iubenda|trustarc|termly|complianz|klaro|axeptio|quantcast|securiti|consentmanager/);
  return m ? m[0] : null;
}"""
FRAME_BANNER_JS = r"""(phrases) => {
  const t = (document.body && document.body.innerText || '').toLowerCase();
  if (!t || t.length > 4000 || !phrases.some(p => t.includes(p))) return null;
  const buttons = [...document.querySelectorAll('button,a,[role=button],input[type=button],input[type=submit]')]
    .map(b => (b.innerText || b.value || b.getAttribute('aria-label') || '').trim().toLowerCase()).filter(Boolean);
  if (buttons.length) document.body.setAttribute('data-dpdp-banner', '1');
  return buttons.length ? {text: t.slice(0, 4000), buttons} : null;
}"""
# Click only an element inside the recognised banner whose label equals the verified control label.
CLICK_IN_BANNER_JS = r"""(label) => {
  @DEEP@
  const root = deep('[data-dpdp-banner]')[0]; if (!root) return 'no-banner';
  const els = [...root.querySelectorAll('button,a,[role=button],input[type=button],input[type=submit]')]
    .filter(b => (b.innerText || b.value || b.getAttribute('aria-label') || '').trim().toLowerCase() === label);
  if (els.length !== 1) return els.length ? 'ambiguous' : 'missing';
  const a = els[0]; if (a.tagName === 'A' && a.getAttribute('href') && !a.getAttribute('href').startsWith('#')
      && !a.getAttribute('href').startsWith('javascript')) return 'navigates';
  if (a.form || a.closest('form') || a.matches('input[type=submit]')) return 'form';
  a.click(); return 'clicked';
}""".replace("@DEEP@", DEEP_JS)
# Preferences panel: a visible dialog-like element with switches. Returns categories; can untick optional ones.
PANEL_JS = r"""([necessary, untick]) => {
  const vis = el => { const st = getComputedStyle(el); const r = el.getBoundingClientRect();
    return st.display !== 'none' && st.visibility !== 'hidden' && r.width > 0 && r.height > 0; };
  const boxes = [...document.querySelectorAll('input[type=checkbox],[role=switch]')].filter(b => vis(b) || (b.labels && [...b.labels].some(vis)));
  const out = [];
  for (const b of boxes) {
    if (b.form || b.closest('form')) continue;
    const lab = ((b.id && document.querySelector('label[for="' + CSS.escape(b.id) + '"]')) || b.closest('label') || b.parentElement);
    const text = ((lab && lab.innerText) || b.getAttribute('aria-label') || b.name || '').trim().toLowerCase().slice(0, 80);
    const on = b.matches('[role=switch]') ? b.getAttribute('aria-checked') === 'true' : b.checked;
    const optional = /\b(?:non[\s‐‑–-]*essential|not (?:required|necessary|essential)|optional|advertising|marketing|analytics)\b/i.test(text);
    const nec = !optional && necessary.some(w => text.split(/[^a-z]+/).includes(w));
    if (untick && on && !nec && !b.disabled) { b.click(); }
    out.push({label: text, initial: on, necessary: nec});
  }
  return out;
}"""
CLICK_BUTTON_JS = r"""(label) => {
  const els = [...document.querySelectorAll('button,[role=button],input[type=button],input[type=submit]')]
    .filter(b => (b.innerText || b.value || b.getAttribute('aria-label') || '').trim().toLowerCase() === label);
  if (els.length !== 1) return els.length ? 'ambiguous' : 'missing';
  if (els[0].form || els[0].closest('form') || els[0].matches('input[type=submit]')) return 'form';
  els[0].click(); return 'clicked';
}"""
# Error reporting and session replay on the page, from the settings the libraries expose (Sentry, Datadog RUM); LogRocket
# exposes none. Settings only: never a value, a key or a user.
ERROR_JS = r"""() => {
  const out = [];
  try {
    const S = window.Sentry, carrier = window.__SENTRY__;
    if (S || carrier) {
      let client = null, ver = (S && S.SDK_VERSION) || (carrier && carrier.version) || null;
      try { if (S && S.getClient) client = S.getClient(); } catch (e) {}
      try { if (!client && S && S.getCurrentHub) client = S.getCurrentHub().getClient(); } catch (e) {}
      try { if (!client && carrier && carrier.hub && carrier.hub.getClient) client = carrier.hub.getClient(); } catch (e) {}
      try { const v = ver && carrier && carrier[ver]; if (!client && v && v.defaultCurrentScope) client = v.defaultCurrentScope.getClient(); } catch (e) {}
      const o = client && client.getOptions ? client.getOptions() : null;
      const ints = o && Array.isArray(o.integrations) ? o.integrations : [];
      const replay = ints.find(i => i && i.name === 'Replay');
      const ro = replay ? (replay._initialOptions || replay.options || {}) : null;
      out.push({tool: 'Sentry', version: ver ? String(ver).slice(0, 20) : null, read: !!o,
        send_default_pii: o ? !!o.sendDefaultPii : null, replay: !!replay,
        replay_unmasked: ro ? (ro.maskAllText === false || ro.maskAllInputs === false || ro.blockAllMedia === false) : null});
    }
  } catch (e) {}
  try {
    if (window.DD_RUM) {
      const c = window.DD_RUM.getInitConfiguration ? window.DD_RUM.getInitConfiguration() : null;
      out.push({tool: 'Datadog RUM', read: !!c, privacy: c ? String(c.defaultPrivacyLevel || 'mask').slice(0, 20) : null});
    }
  } catch (e) {}
  try { if (window.LogRocket) out.push({tool: 'LogRocket', read: false}); } catch (e) {}
  return out;
}"""
_AGE_WORDS = {"age", "dob", "birth", "birthday", "bday", "birthdate", "yob"}
_ADULT_TICK = re.compile(r"\b18\b|eighteen|\badult\b|of (legal )?age|\bmajority\b|18\+|१८", re.I)


def age_question(asks: list, boxes: list, typed) -> dict | None:
    """Whether a form asks for age (a date of birth, an age, or an "I am 18 or older" tick box) and whether it must be
    answered. Names and labels are read here and dropped."""
    for x in asks:
        words = set(split_ident(re.sub(r"[^A-Za-z0-9]+", "_", f"{x.get('name', '')} {x.get('label', '')}")))
        if typed(x) == "DOB" or words & _AGE_WORDS or "years old" in (x.get("label") or "").lower():
            how = (
                "date of birth"
                if words & {"dob", "birth", "birthday", "bday", "birthdate"} or typed(x) == "DOB"
                else "age"
            )
            return {"asked": True, "required": bool(x.get("required")), "how": how}
    for b in boxes:
        if b.get("kind") == "checkbox" and _ADULT_TICK.search(b.get("label") or ""):
            return {"asked": True, "required": bool(b.get("required")), "how": "an 18+ tick box"}
    return None


_LABEL_FILLER = {"do", "you", "are", "is", "have", "a", "an", "the", "of", "to", "or", "and", "any", "your", "belong"}


_CARE_WORDS = {
    "treatment",
    "treated",
    "diagnosed",
    "diagnosis",
    "suffer",
    "suffering",
    "history",
    "medication",
    "therapy",
}
_VACCINE = {"vaccination", "vaccine", "vaccines", "immunisation", "immunization", "dose"}
_ASKED_CONDITION = {
    "depression",
    "anxiety",
    "bipolar",
    "schizophrenia",
    "ptsd",
    "ocd",
    "adhd",
    "psychiatric",
    "psychiatrist",
}


def asks_for(name: str, auto: str, label: str, names) -> str | None:
    """The type a form field asks for: its autocomplete token, name or the start of its label (datatypes.field_type),
    then any run of up to three words later in a long label ("Do you belong to a Scheduled Caste ...?"), then a
    question put to the person that names a condition or a baby that is due."""
    found = datatypes.field_type(name, auto, label, names)
    if found or not label:
        return found
    raw = split_ident(re.sub(r"[^A-Za-z0-9]+", "_", label[:120]))
    said = set(raw)
    if {"you", "your"} & said and not names.ignore_parts.intersection(raw):
        if _ASKED_CONDITION & said and (_CARE_WORDS & said or {"psychiatric", "psychiatrist"} & said):
            return "MENTAL_HEALTH"  # "Are you receiving treatment for depression?", not "depression-era recipes"
        if {"pregnant", "expecting"} & said or ({"due", "date", "baby"} <= said and not _VACCINE & said):
            return "PREGNANCY"  # "Due date of your baby", not "Is your baby due for a vaccination?"
    words = [w for w in raw if w not in _LABEL_FILLER]
    if len(raw) <= 5 or names.ignore_parts.intersection(words):
        return None  # a short label was read whole; "max salary" or a button stays what it is
    if any(words[i : i + len(r)] == r for r in names.ignore_runs for i in range(len(words))):
        return None  # "salary range for this job", "income statement of the company"
    for size in (3, 2, 1):
        for i in range(len(words) - size + 1):
            if found := names.classify("_".join(words[i : i + size])):
                return found
    return None


FORMS_JS = r"""(cats) => {
  // a short word counts only alone: "hotel" holds tel and "capacity" holds city, but "customeremail" is an e-mail address
  const word = (text, w) => w.length > 4 || w === 'name' ? text.includes(w)
    : new RegExp('(^|[^a-z])' + w + '(no|num|number|name|code|id)?([^a-z]|$)').test(text);
  const all = [...document.querySelectorAll('input,select,textarea')];
  const groups = [...document.forms];
  if (all.some(e => !e.form && !['hidden','button','submit','image','reset'].includes(e.type))) groups.push(null);
  return groups.map((f, i) => {
  const controls = all.filter(e => e.form === f);
  // "search by product name or city": what is typed there names a thing. A sign-up form is sent with POST, or asks more
  const typed = controls.filter(e => !['hidden', 'submit', 'button', 'checkbox', 'radio', 'image', 'reset'].includes(e.type));
  const get = !f || (f.getAttribute('method') || 'get').toLowerCase() === 'get';
  const looks = get && typed.length > 0 && (typed.every(e => e.type === 'search' || /^(q|s|query|search|keyword|find)$/i.test(e.name || ''))
    || !!f && (/search/i.test(f.getAttribute('role') || '') || typed.length === 1 && /search|find/i.test(f.getAttribute('action') || '')));
  const desc = e => [e.type, e.name, e.id, e.placeholder, e.getAttribute('autocomplete'), e.getAttribute('aria-label'),
    (e.id && document.querySelector('label[for="' + CSS.escape(e.id) + '"]') || {}).innerText, (e.closest('label') || {}).innerText]
    .filter(Boolean).join(' ').toLowerCase();
  const fields = [], asks = [];
  for (const e of controls) {
    if (['hidden', 'submit', 'button', 'checkbox', 'radio', 'image', 'reset'].includes(e.type)) continue;
    const d = desc(e), n = fields.length;
    for (const [cat, words] of looks ? [] : Object.entries(cats)) { if (words.some(w => word(d, w))) { fields.push({category: cat, label: (e.name || e.id || cat).slice(0, 40)}); break; } }
    const lab = (e.id && document.querySelector('label[for="' + CSS.escape(e.id) + '"]')) || e.closest('label') || {};
    asks.push({name: (e.name || e.id || '').slice(0, 60), auto: (e.getAttribute('autocomplete') || '').slice(0, 60),
      label: (lab.innerText || e.getAttribute('aria-label') || e.placeholder || '').slice(0, 80), group: fields.length > n ? fields[n].category : '',
      required: !!(e.required || e.getAttribute('aria-required') === 'true')});
  }
  const checkboxes = controls.filter(c => c.type === 'checkbox' || c.type === 'radio').flatMap(c => {
    const lab = c.labels?.[0] || c.closest('label');
    const label = (lab?.innerText || c.getAttribute('aria-label') || c.name || '').trim().slice(0, 200);
    if (c.type === 'radio') {
      if (/^(no|decline|deny|नहीं|ಇಲ್ಲ|இல்லை)$/i.test(label)) return [];
      const question = c.closest('fieldset')?.querySelector('legend') || (lab || c).previousElementSibling;
      const prefix = question?.matches('p,legend,h2,h3,span') ? question.innerText : '';
      return [{label: (prefix + ' ' + label).trim().slice(0,200), checked: c.defaultChecked || c.checked, kind:'radio'}];
    }
    return [{label, checked: c.defaultChecked || c.checked, kind:'checkbox', required: !!c.required}];
  });
  let action = f ? (f.getAttribute('action') || location.href) : '';
  if (action) { try { action = new URL(action, location.href).href } catch (e) { action=''; } }
  const notice = !f ? "" : [...f.querySelectorAll('p,small,div,span,label')].map(x => x.innerText || '').filter(t => t.length >= 20 && /privacy|personal data|personal information|\bwe (use|collect|process|store|share)\b|\b(used|collected|processed) (to|for|only)\b/i.test(t))
    .sort((a, b) => b.length - a.length)[0] || '';
  return {id: 'f' + i, action, method: (f?.getAttribute('method') || 'get').toLowerCase(), fields, asks, checkboxes, notice: notice.slice(0, 3000)};
}); }"""
LINKS_JS = r"""() => [...document.querySelectorAll('a[href]')].map(a => {
  let href = a.href;  // a link in a drawing (SVG) holds its address in an object
  if (typeof href !== 'string') { try { href = new URL(href.baseVal, location.href).href } catch (e) { return null } }
  return {text: String(a.innerText || a.getAttribute('aria-label') || a.textContent || '').trim().toLowerCase().slice(0, 100), href}; }).filter(Boolean)"""
LANG_JS = r"""(names) => {
  const v = [...document.querySelectorAll('link[hreflang],a[hreflang]')].map(l => l.getAttribute('hreflang').toLowerCase());
  const t = [...document.querySelectorAll('a,button,option')].map(a => (a.innerText || '').trim().toLowerCase()).filter(x => names.includes(x));
  return [...new Set([...v, ...t])];
}"""
INLINE_NOTICE_JS = r"""(heads) => [...document.querySelectorAll('section,aside,div,p,details')].filter(el => {
  const h = el.querySelector('h1,h2,h3,h4,summary,strong'); const t = ((h && h.innerText) || '').toLowerCase();
  return heads.some(w => t.includes(w)) && !el.closest('form') && (el.innerText || '').length >= 40;
}).map(el => (el.innerText || '').slice(0, 20000)).slice(0, 2)"""


# ---------------------------------------------------------------- pictures of the public pages
# A picture is taken only of a public page as a first-time visitor sees it, after the page was read. Before it, every
# email address, long number and PAN in the text is masked and every form field is emptied, so none can be in a picture.
PREPARE_PICTURE_JS = r"""(keepFixed) => {
  document.documentElement.style.scrollBehavior = 'auto';
  const mask = t => t.replace(/([\w])[\w.+-]*@([\w-]+\.[\w.-]+)/g, '$1…@$2').replace(/\b[A-Z]{5}\d{4}[A-Z]\b/g, '••••••••••')
    .replace(/\+?\d[\d ()-]{7,}\d/g, m => m.replace(/\D/g, '').length < 10 ? m : m.replace(/\d(?=(?:\D*\d){2})/g, '•'));
  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let n = walk.nextNode(); n; n = walk.nextNode()) { const t = mask(n.data); if (t !== n.data) n.data = t; }
  for (const e of document.querySelectorAll('input,textarea,select')) {
    if (['checkbox', 'radio', 'submit', 'button'].includes(e.type)) continue;
    e.value = ''; e.placeholder = mask(e.placeholder || '');
  }
  if (!keepFixed) for (const e of document.querySelectorAll('body *')) {
    if (['fixed', 'sticky'].includes(getComputedStyle(e).position)) e.style.visibility = 'hidden';
  }
}"""
# The smallest visible element that holds the words (or matches the selector), marked and scrolled into view.
PLACE_PICTURE_JS = r"""([words, selector, mark]) => {
  const norm = t => t.replace(/\s+/g, ' ').trim().toLowerCase(), want = norm(words || '');
  let best = null;
  for (const e of document.querySelectorAll(selector || 'body *')) {
    if (!selector && (!norm(e.textContent || '').includes(want) || e.matches('script,style,noscript,title'))) continue;
    const r = e.getBoundingClientRect(), s = getComputedStyle(e);
    if (r.width < 40 || r.height < 8 || s.visibility === 'hidden' || s.display === 'none') continue;
    if (!best || r.width * r.height <= best.a) best = {e, a: r.width * r.height};
    if (selector) break;
  }
  if (!best) return null;
  let e = best.e;
  while (!selector && getComputedStyle(e).display.startsWith('inline') && e.parentElement) e = e.parentElement;
  if (mark) { e.style.background = '#fde68a'; e.style.color = '#1f2937'; }
  window.scrollTo(0, Math.max(0, e.getBoundingClientRect().top + scrollY - 90));
  const r = e.getBoundingClientRect();
  return {x: r.x, y: r.y, w: r.width, h: r.height, vw: innerWidth, vh: innerHeight};
}"""
BANNER_WAIT = 6.0  # seconds: consent tools often draw their banner some seconds after the page
PAGES_AT_ONCE = 4  # pages opened side by side while crawling
READING_WIDTH = 760  # window width for a picture of a passage in a notice
MASKED_IN_PICTURE = r"\S*@\S*|\+?\d[\d ()-]{7,}\d|\b[A-Z]{5}\d{4}[A-Z]\b"  # what PREPARE_PICTURE_JS hides
PICTURE_MAX = 300_000  # bytes for one picture; a larger one is not kept


# ---------------------------------------------------------------- PDF notices (spec WEB-05)
PDF_MAX_BYTES = 10 * 1024 * 1024
PDF_MAX_PAGES = 60
PDF_MAX_CHARS = 200_000


def pdf_text(data: bytes) -> tuple[str, int, str]:
    """Text of a PDF read locally with pypdf: bounded pages and characters, never a network fetch, no OCR.
    Returns (text, pages read, reason when unreadable). Empty or image-only PDFs stay unreadable (Needs Review)."""
    try:
        from io import BytesIO

        from pypdf import PdfReader

        reader = PdfReader(BytesIO(data))
        if reader.is_encrypted:
            return "", 0, "The PDF is encrypted"
        out, n = [], 0
        for page in reader.pages[:PDF_MAX_PAGES]:
            n += 1
            out.append(page.extract_text() or "")
            if sum(map(len, out)) > PDF_MAX_CHARS:
                break
        text = re.sub(r"\s+", " ", " ".join(out)).strip()[:PDF_MAX_CHARS]
        if len(text) < 200:
            return "", n, "No readable text in the PDF (it may be scanned images)"
        return text, n, ""
    except Exception as e:  # malformed or unsupported PDF: unread, never a pass or a fail
        return "", 0, f"The PDF could not be read ({type(e).__name__})"


DEFAULT_DEPTH = 4
# Controls that reopen consent choices after a visitor accepted (withdrawal journey). Matched on visible text of a
# link or button only. Integration note: these belong in rulepack/dictionaries/website_v1.yaml (withdraw_labels).
WITHDRAW_LABELS = (
    "cookie settings",
    "cookie preferences",
    "manage cookies",
    "manage consent",
    "change consent",
    "withdraw consent",
    "privacy settings",
    "consent preferences",
    "your privacy choices",
    "कुकी सेटिंग्स",
    "सहमति वापस",
    "ಕುಕೀ ಸೆಟ್ಟಿಂಗ್",
    "ಸಮ್ಮತಿ ಹಿಂಪಡೆ",
)
FIND_WITHDRAW_JS = """(labels) => {
  const els = [...document.querySelectorAll('a,button,[role=button]')];
  for (const el of els) {
    const t = (el.innerText || el.textContent || '').trim().toLowerCase();
    if (!t || t.length > 60) continue;
    if (el.form || el.closest('form')) continue;
    if (labels.some(l => t.includes(l))) { const r = el.getBoundingClientRect();
      if (r.width && r.height) { el.setAttribute('data-dpdp-withdraw', '1'); return t; } }
  }
  return null;
}"""


# ---------------------------------------------------------------- collector
def _challenge(text, phrases):
    # A footer disclosure does not turn an ordinary form into a challenge page.
    body = re.sub(r"\bprotected by (?:google )?recaptcha\b", "", text.lower())
    return len(body) < 1500 and any(ph in body for ph in phrases)


ASK_S = 20  # seconds: a page answers in milliseconds, a busy one in a second or two


class PageStuck(Exception):
    """A script on the page never ends, so the page answers nothing any more."""


def ask(target, js: str, arg=None):
    """Run our own script in a page or a frame. Playwright waits for the answer without any limit, so a page whose script
    never ends would hold up the scan, and every scan after it, for ever."""
    import asyncio

    from playwright.sync_api._generated import mapping

    page = getattr(target, "page", None) or target
    if getattr(page, "_dpdp_stuck", False):
        raise PageStuck("the page does not answer")  # asked once: not again for every question
    inner = target._impl_obj
    try:
        return mapping.from_maybe_impl(target._sync(asyncio.wait_for(inner.evaluate(js, mapping.to_impl(arg)), ASK_S)))
    except TimeoutError:
        if target in (page, page.main_frame):
            page._dpdp_stuck = True
        raise PageStuck("the page does not answer") from None


class Collector:
    """Visit a website with Chromium and collect the observations the rules need."""

    def __init__(self, url, settings=None, progress=lambda m: None, picture=None):
        self.cfg, self.cfg1, self.lim = rulepack.load()["website"], rulepack.load()["website_v1"], limits()
        s = settings or {}
        self.cookie_choices = s.get("cookie_choices", True)  # False: every check that needs them was left out
        self.picture, self.pictured = picture, set()  # callback for pictures of public pages; None: none are taken
        self.page_limit = max(1, min(int(s.get("page_limit") or self.lim["default_pages"]), self.lim["page_cap"]))
        self.run_accept = bool(s.get("accept_journey"))
        self.run_prefs = s.get("preferences_journey", True) is not False
        self.max_depth = max(1, min(int(s.get("max_depth") or DEFAULT_DEPTH), 10))  # link depth from the start page
        self.names = datatypes.ColumnClassifier(s.get("own_types") or [])
        self.notice_url = s.get("notice_url") or ""
        self.exclude = [p for p in (s.get("exclude_paths") or []) if p.startswith("/")]
        self.url = prepare_url(url)
        self.approved = approved_hosts(self.url)
        self.demo = is_demo_site(self.url)
        self.inside = s.get("inside")  # set by the app itself (inside.py), never by a form
        self.gate = gate.Gate()  # the open one comes with the browser (scan_website)
        self.progress = progress
        budget = s.get("time_budget_s") or self.lim["time_budget_s"]
        self.deadline = time.monotonic() + min(int(budget), 3600)
        # Real pages load 60-100 requests each, so the allowance grows with the page limit, and the consent
        # journeys (run after the pages) keep a reserved share of the time so they are never starved.
        self.max_requests = max(self.lim["max_requests"], 120 * self.page_limit)
        self.reserve_s = min(150, int(budget) // 3)
        self.obs = {
            "settings": {
                "page_limit": self.page_limit,
                "max_depth": self.max_depth,
                "accept_journey": self.run_accept,
                "preferences_journey": self.run_prefs,
                "notice_url": safe_url(self.notice_url) if self.notice_url else "",
                "exclude_paths": self.exclude,
            },
            "limits": self.lim,
            "approved_hosts": sorted(self.approved),
            "pages": [],
            "notice_docs": [],
            "blocked": [],
            "excluded": [],
            "journeys": {},
            "banner": None,
            "notice_elsewhere": [],  # hosts of other websites that a link to a privacy notice leads to
            "errors": [],
            "scope": {"discovered": 0, "attempted": 0, "inspected": 0, "failed": 0, "omitted": []},
        }

    def _pdf_notice(self, ctx, url):
        """Download one notice PDF within scope: every hop checked, at most 5 redirects, at most 10 MiB."""
        doc = {"url": safe_url(url), "kind": "pdf", "inspected": False}
        cur = url
        try:
            for _ in range(6):
                why = destination_decision(cur, self.approved, True, self.demo, self.inside)
                if why:
                    doc["reason"] = f"Blocked: {why}"
                    return doc
                resp = ctx.request.get(cur, max_redirects=0, timeout=self.lim["page_timeout_ms"])
                if resp.status in (301, 302, 303, 307, 308) and resp.headers.get("location"):
                    cur = urljoin(cur, resp.headers["location"])
                    continue
                break
            else:
                doc["reason"] = "Too many redirects"
                return doc
            if resp.status >= 400:
                doc["reason"] = f"HTTP {resp.status} for the notice PDF"
                return doc
            if int(resp.headers.get("content-length") or 0) > PDF_MAX_BYTES:
                doc["reason"] = "The notice PDF is larger than 10 MiB"
                return doc
            data = resp.body()
            if len(data) > PDF_MAX_BYTES or not data.startswith(b"%PDF"):
                doc["reason"] = "Not a readable PDF within the size limit"
                return doc
            text, pages, reason = pdf_text(data)
            if reason:
                doc["reason"] = reason
                return doc
            doc.update(inspected=True, text=text, pdf_pages=pages, lang="en" if re.search(r"[a-zA-Z]{4}", text) else "")
            return doc
        except Exception as e:
            doc["reason"] = f"The notice PDF could not be fetched ({type(e).__name__})"
            return doc

    # ----- network observation per journey
    def _context(self, browser, journey, scripts=True):
        ctx = browser.new_context(
            java_script_enabled=scripts,
            viewport={"width": 1280, "height": 800},
            ignore_https_errors=False,
            user_agent="Mozilla/5.0 (X11; Linux x86_64) DPDPGuard/1.10 Chrome/130 Safari/537.36",
        )
        rec = {"requests": [], "phase": "load", "page": "", "count": 0, "blocked": [], "tabs": {}, "ended": {}}

        pending = {}

        def guard(route):
            req = route.request
            try:
                nav = req.is_navigation_request() and req.frame == req.frame.page.main_frame
            except Exception:
                nav = False
            try:  # several tabs load at the same time: a request belongs to the page in its own tab
                tab = rec["tabs"].get(req.frame.page, rec["page"])
            except Exception:  # a service worker has no tab
                tab = rec["page"]
            why = destination_decision(req.url, self.approved, nav, self.demo, self.inside)
            rec["count"] += 1
            if why is None and rec["count"] > self.max_requests:
                why = "request limit reached"
            if why:
                rec["blocked"].append({"url": safe_url(req.url), "reason": why, "journey": journey})
                return route.abort("blockedbyclient")
            rec["requests"].append(
                {
                    "measurement": _measurement(req.url),
                    "embedded": embedded(req.url, _frames(req)),
                    "host": (urlparse(req.url).hostname or "").lower(),
                    "phase": rec["phase"],
                    "page": tab,
                    "done": False,
                }
            )
            pending[req] = rec["requests"][-1]
            # The site's own pictures, video and fonts carry no consent or tracking evidence and only slow the
            # crawl, so they are recorded and then not downloaded. Other hosts load as before: whether a known
            # service "loaded" or "was requested" is evidence.
            wanted = rec.get("media") and req.resource_type in ("image", "font")  # the first page's picture
            if req.resource_type in SKIPPED_MEDIA and rec["requests"][-1]["host"] in self.approved and not wanted:
                return route.abort()
            return route.continue_()

        ctx.route("**/*", guard)

        def done(request):
            entry = pending.pop(request, None)
            if entry is not None:
                entry["done"] = True
                if entry["phase"] in ("immediate", "reload", "revisit"):
                    try:
                        # Discard the header immediately. No cookie values or names leave this callback.
                        entry["tracker_sent"] = any(
                            _tracker_cookie(part.partition("=")[0].strip())
                            for part in (request.header_value("cookie") or "").split(";")
                        )
                    except Exception:
                        entry["cookies_unread"] = True

        ctx.on("requestfinished", done)

        def failed(request):
            pending.pop(request, None)
            first = request
            while first.redirected_from is not None:
                first = first.redirected_from
            if first is not request:  # where a redirect ended: the page that was asked for is not the one that failed
                rec["ended"][safe_url(first.url)] = (urlparse(request.url).hostname or "").lower()

        ctx.on("requestfailed", failed)
        return ctx, rec

    def _live(self, rule, services, journey):
        from .. import live

        opt = set(self.cfg1.get("optional_categories") or [])
        for s in services:
            if s.get("category") in opt:
                live.emit(rule, f"{s['name']} ({s['host']}) · {journey}", "website")

    def _services(self, rec):
        """Known services by host (dictionary is versioned); requests attempted vs completed are kept apart."""
        trackers, cats = self.cfg["trackers"], self.cfg1["tracker_categories"]
        out, third = [], set()
        for r in rec["requests"]:
            host = r["host"]
            for flag, label in (
                ("tracker_sent", "Tracker cookie transmitted"),
                ("cookies_unread", "Cookie capture incomplete"),
            ):
                if r.get(flag):
                    out.append(
                        {
                            "name": label,
                            "host": host,
                            "category": "unclassified",
                            "phase": r["phase"],
                            "page": r["page"],
                            "completed": r["done"],
                        }
                    )
            if host in self.approved:
                name = r.get("measurement") or _measurement(r.get("url", ""))
                if name:
                    out.append(
                        {
                            "name": name,
                            "host": host,
                            "category": cats.get(name, "unclassified"),
                            "phase": r["phase"],
                            "page": r["page"],
                            "completed": r["done"],
                        }
                    )
                continue
            name = r.get("embedded") or next(
                (
                    n
                    for k, n in trackers.items()
                    if "/" not in k and (host == k or host.endswith("." + k) or k in host.split("."))
                ),
                None,
            )
            if name:
                out.append(
                    {
                        "name": name,
                        "host": host,
                        "category": cats.get(name, "unclassified"),
                        "phase": r["phase"],
                        "page": r["page"],
                        "completed": r["done"],
                    }
                )
            else:
                third.add(host)
        return out, sorted(third)

    def _visit(self, page, url, rec, kind, link_text=""):
        """One page attempt. Returns the observation; never raises."""
        return self._visit_all([(page, url, kind, link_text)], rec)[0]

    def _visit_again(self, page, url, rec, kind):
        """As _visit, and asks once more after a short pause when the fault may be a passing one."""
        o, tries = self._visit(page, url, rec, kind), 1
        if _too_busy(o) and self._left_ms() > 5000:
            page.wait_for_timeout(2000)
            o, tries = self._visit(page, url, rec, kind), 2
        return {**o, "tries": tries}

    def _visit_all(self, wanted, rec):
        """Open each (tab, url, kind, link text) side by side, wait once for all of them, then read them in order.
        Returns one observation per page; never raises."""
        from playwright.sync_api import Error as PlaywrightError

        if len(wanted) > 1 and self._left_ms() >= 1000:
            open_ = self._open_together(wanted, rec)
        else:
            open_ = [(page, *self._open(page, url, rec, kind, text)) for page, url, kind, text in wanted]
        self._settle([(page, o) for page, o, _ in open_ if not o["error"]])
        for page, o, resp in open_:
            if o["error"]:
                continue
            try:
                self._read(page, o, resp)
            except (PlaywrightError, ValueError):
                # Navigation during DOM extraction can invalidate the execution context.
                o.update(
                    ok=False,
                    error_kind="inspection",
                    error="The page could not be inspected after navigation. Retry with the final page address.",
                )
        return [o for _, o, _ in open_]

    def _left_ms(self):
        return (self.deadline - time.monotonic()) * 1000

    def _open(self, page, url, rec, kind, link_text):
        """Ask for a page and return as soon as the site answers; it goes on loading in its tab."""
        rec["page"] = rec["tabs"][page] = safe_url(url)
        o = self._blank(url, kind, link_text)
        if self._left_ms() < 1000:
            o.update(error="Time budget reached before this page", error_kind="budget")
            return o, None
        try:  # no page runs past the scan's deadline
            timeout = min(self.lim["page_timeout_ms"], self._left_ms())
            return o, page.goto(url, wait_until="commit", timeout=timeout)
        except Exception as e:
            self._load_failed(o, e, rec)
            return o, None

    @staticmethod
    def _blank(url, kind, link_text):
        return {
            "url": safe_url(url),
            "path": safe_path(urlparse(url).path),
            "cut": _shortened(url),  # the kept address is not the whole one: no link to it (report.src_link)
            "kind": kind,
            "link_text": link_text[:80],
            "ok": False,
            "status": None,
            "error": None,
            "error_kind": None,
        }

    def _open_together(self, wanted, rec):
        """Ask for several pages at the same moment, one per tab, and return when each has answered or failed. A tab
        counts as open only once its new document is in place, so the page before it can never be read by mistake."""
        jobs = []
        for page, url, kind, text in wanted:
            rec["tabs"][page] = safe_url(url)
            jobs.append(job := {"page": page, "o": self._blank(url, kind, text), "resp": None, "in": False, "why": ""})
            main = page.main_frame
            own = lambda r, main=main: r.is_navigation_request() and r.frame == main

            def answered(r, job=job, own=own):
                if own(r.request):
                    job["resp"] = r

            def failed(r, job=job, own=own):
                if own(r):
                    job["why"] = r.failure or "failed"

            def in_place(frame, job=job, main=main):
                job["in"] = job["in"] or (frame == main and not frame.url.startswith("chrome-error:"))

            job["on"] = {
                "response": answered,
                "requestfailed": failed,
                "framenavigated": in_place,
                "download": lambda d, job=job: job.update(why="Download is starting"),
            }
            for name, handler in job["on"].items():
                page.on(name, handler)
            try:
                ask(page, "u => { setTimeout(() => location.assign(u), 0) }", url)
            except Exception as e:
                job["why"] = str(e)
        until = time.monotonic() + min(self.lim["page_timeout_ms"], self._left_ms()) / 1000
        while any(not j["in"] and not j["why"] for j in jobs) and time.monotonic() < until:
            wanted[0][0].wait_for_timeout(40)
        for j in jobs:
            for name, handler in j["on"].items():
                j["page"].remove_listener(name, handler)
            if not j["in"]:
                self._load_failed(j["o"], j["why"] or "Timeout", rec)
        return [(j["page"], j["o"], j["resp"]) for j in jobs]

    def _settle(self, tabs):
        """Wait until every tab has loaded and gone quiet. They load side by side, so a site that never goes quiet
        costs six seconds for the whole group, not for each page."""
        opened = time.monotonic()
        for page, o in tabs:
            try:
                left = self.lim["page_timeout_ms"] - (time.monotonic() - opened) * 1000
                page.wait_for_load_state("load", timeout=max(1, min(left, self._left_ms())))
            except Exception as e:
                self._load_failed(o, e, {})
                continue
            try:
                loaded = ask(page, "Date.now() - (performance.timing.loadEventEnd || Date.now())")
                quiet = min(6000 - loaded, self._left_ms())
                page.wait_for_load_state("networkidle", timeout=max(1, quiet))
            except Exception:
                pass
        rest = [page for page, o in tabs if not o["error"]]
        if rest:
            rest[0].wait_for_timeout(600)

    def _load_failed(self, o, e, rec):
        msg = str(e).partition("\n")[0][:160]
        host = (urlparse(o["url"]).hostname or "").lower()
        if "TUNNEL_CONNECTION_FAILED" in msg or "EMPTY_RESPONSE" in msg:  # the gate knows more than the browser
            host = (rec.get("ended") or {}).get(o["url"], host)
            if host in self.gate.refused:
                o.update(error=f"Blocked: {self.gate.refused[host]}", error_kind="blocked", error_code="")
                return
            msg = f"net::ERR_{self.gate.failed[host]}" if host in self.gate.failed else msg
        if "Download is starting" in msg:  # the link serves a file, not a page: not a failed observation
            o.update(error="Not a web page (file download)", error_kind="not_html")
            return
        kind = (
            "tls"
            if "CERT" in msg or "SSL" in msg
            else "timeout"
            if "Timeout" in msg
            else "blocked"
            if "ERR_BLOCKED_BY_CLIENT" in msg
            else "dns"
            if "NAME_NOT_RESOLVED" in msg
            else "network"
        )
        code = whyfailed.code_of(msg)
        error = whyfailed.happened(kind, code)
        if kind == "blocked":
            blocked = rec.get("blocked") or []
            mine = [b for b in blocked if b["url"] == o["url"]] or blocked
            error = f"Blocked: {mine[-1]['reason'] if mine else 'destination not allowed'}"
        o.update(error=error, error_kind=kind, error_code=code)

    def _read(self, page, o, resp):
        """What the rules need from a loaded page. Never a value typed into it."""
        o["url"], o["cut"] = safe_url(page.url), _shortened(page.url)
        o["status"] = resp.status if resp else None
        hops, r = 0, resp.request if resp else None
        while r is not None and r.redirected_from is not None:
            hops, r = hops + 1, r.redirected_from
        if hops > self.lim["max_redirects"]:
            o.update(error=f"Too many redirects ({hops})", error_kind="redirects")
            return
        if (urlparse(page.url).hostname or "").lower() not in self.approved:
            o.update(error=f"Redirected outside approved hosts to {urlparse(page.url).hostname}", error_kind="scope")
            return
        ctype = ((resp.headers or {}).get("content-type", "") if resp else "").lower()
        if o["status"] and o["status"] >= 400:
            o.update(error=whyfailed.happened("http_error", "", o["status"]), error_kind="http_error")
            return
        if ctype and "html" not in ctype:
            o.update(error="Unsupported document type", error_kind="not_html")
            return
        try:
            text = page.inner_text("body")
        except Exception:
            text = ""
        low = text.lower()
        # a form with several fields and a captcha is an ordinary form; a bot check shows nothing else
        fields = "() => document.querySelectorAll('input:not([type=hidden]):not([type=submit]):not([type=button]),textarea,select').length"
        words = [w for w in self.cfg1["challenge_phrases"] if w != "captcha" or ask(page, fields) < 2]
        if _challenge(low, words):
            o.update(error="Bot challenge or access-denied page instead of content", error_kind="challenge")
            return
        hdrs = {k.lower(): v for k, v in (resp.all_headers() if resp else {}).items()}
        keep = set(self.cfg1["security_headers"]) | {"content-security-policy"}
        o.update(
            ok=True,
            text=text,
            lang=(ask(page, "document.documentElement.lang") or "").lower(),
            headers={k: (v[:200] if k == "content-security-policy" else "") for k, v in hdrs.items() if k in keep},
            https=urlparse(page.url).scheme == "https",
            title=(ask(page, "document.title") or "")[:120],
        )
        forms = ask(page, FORMS_JS, self.cfg1["field_categories"])
        for f in forms:
            # Names and labels are turned into types here and dropped: only the types are kept.
            asks = f.pop("asks", [])
            f["types"] = sorted({t for x in asks if (t := self._asks_for(x))})
            f["age"] = age_question(asks, f.get("checkboxes", []), self._asks_for)
            a = urlparse(f.pop("action") or "")
            f["action_scheme"], f["action_host"] = a.scheme, (a.hostname or "").lower()
        o["forms"] = forms
        try:  # error reporting and session replay set up on the page: settings only (stage C)
            o["error_reporting"] = ask(page, ERROR_JS) or []
        except Exception:
            o["error_reporting"] = []
        o["language_variants"] = ask(page, LANG_JS, self.cfg["indian_language_names"])
        o["inline_notices"] = ask(page, INLINE_NOTICE_JS, self.cfg1["notice_heading"])
        o["links"] = ask(page, LINKS_JS)

    def _keep_notice_links(self, page):
        """Links are dropped after discovery, except those to a privacy notice: WEB-NOT-013 asks whether a form page
        has one. They are used by the rules and never stored (persistable)."""
        terms = self.cfg1["notice_link"]
        page["links"] = [
            {"text": x["text"], "href": safe_url(x["href"])}
            for x in page.get("links") or []
            if any(t in (x["text"] + " " + urlparse(x["href"]).path).lower() for t in terms)
        ][:5]

    def _asks_for(self, ask) -> str | None:
        """The data type one form field asks for, in the shared list of types (datatypes.py)."""
        found = asks_for(ask["name"], ask["auto"], ask["label"], self.names)
        group = datatypes.WEB_CATEGORY.get(ask["group"]) or []
        return found or (group[0] if len(group) == 1 else None)

    def _find_banner(self, page, start=False):
        """start: only looking. After a click, a frame that does not answer any more is no proof that the banner is gone."""
        phrases = self.cfg["consent_banner"]
        b = ask(page, BANNER_JS, [phrases, [*self.cfg1["accept_labels"], *self.cfg1["reject_labels"]]])
        if b:
            return {**b, "frame": page.main_frame, "location": "main"}
        for fr in page.frames[1:]:
            try:
                b = ask(fr, FRAME_BANNER_JS, phrases)
            except PageStuck:
                if not start:
                    raise
                continue
            except Exception:
                continue
            if b:
                return {**b, "frame": fr, "location": "iframe:" + (urlparse(fr.url).hostname or "")}
        return None

    @staticmethod
    def _pick(buttons, labels):
        """Exact label first, then a label that is a whole phrase inside the button; ambiguous returns None."""
        exact = [b for b in buttons if b in labels]
        if exact:
            return exact[0]
        part = [b for b in buttons if any(re.search(r"(?<!\w)" + re.escape(l) + r"(?!\w)", b) for l in labels)]
        return part[0] if len(set(part)) == 1 else None

    # ----- discovery
    def _rank(self, link):
        t = link.get("text", "") + " " + urlparse(link["href"]).path.lower()
        for i, k in enumerate(self.cfg["crawl_priority"]):
            if k in t:
                return i
        return len(self.cfg["crawl_priority"])

    def _sitemap(self, ctx, base):
        out, todo = [], [urljoin(base, "/sitemap.xml")]
        for _ in range(4):
            if not todo or len(out) >= self.lim["sitemap_urls"]:
                break
            nxt = todo.pop(0)
            if destination_decision(nxt, self.approved, True, self.demo, self.inside):
                self.obs["blocked"].append(
                    {"url": safe_url(nxt), "reason": "sitemap outside scope", "journey": "discovery"}
                )
                continue
            try:
                r = ctx.request.get(nxt, timeout=15000, max_redirects=0)
                if not r.ok:
                    continue
                locs = re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", r.text()[:2_000_000])
            except Exception:
                continue
            for u in locs:
                (todo if u.lower().endswith(".xml") else out).append(u)
        return out[: self.lim["sitemap_urls"]]

    @staticmethod
    def _key(url, whole=False):
        """An address to compare in memory, never stored: with what stands behind "?" and "#" only when it says which page."""
        u = urlparse(url)
        rest = f"?{u.query}#{u.fragment}" if whole else ""
        return f"{(u.hostname or '').lower()}:{u.port or ''}{u.path or '/'}{rest}"

    def _names_a_notice(self, text, href):
        said = (text + " " + unquote(urlparse(href).path + " " + urlparse(href).fragment)).lower()
        return any(k in said for k in self.cfg1["notice_link"]) and not re.search(self.cfg1["notice_not_link"], said)

    def _in_scope(self, href):
        u = urlparse(href)
        return u.scheme in ("http", "https") and (u.hostname or "").lower() in self.approved

    def _excluded(self, href):
        path = urlparse(href).path.lower()
        if any(path.startswith(p.lower()) for p in self.exclude):
            return "excluded by source settings"
        if path.endswith(SKIP_EXT):
            return "not a web page"
        return None

    # ----- pictures of public pages
    def _take(self, page, key, url, words="", selector="", mark=True, height=330):
        """One picture, once per key. A picture is an extra: any problem leaves it out and never touches the scan."""
        if not self.picture or key in self.pictured or time.monotonic() > self.deadline - self.reserve_s:
            return
        try:
            clip = None
            if words or selector:
                # the page is masked by now, so look for the longest part of the passage that has nothing to mask
                part = max(re.split(MASKED_IN_PICTURE, words), key=len).strip()
                r = ask(page, PLACE_PICTURE_JS, [part[:70], selector, mark])
                if not r:
                    return
                x = max(0, min(r["x"] - 24, r["vw"] - 480))
                y = max(0, r["y"] - 20)
                clip = {
                    "x": x,
                    "y": y,
                    "width": min(r["vw"] - x, max(640, min(r["w"] + 48, 1280))),
                    "height": max(120, min(max(height, r["h"] + 40 if selector else 0), 560, r["vh"] - y)),
                }
            jpeg = page.screenshot(
                type="jpeg", quality=68, timeout=4000, animations="disabled", **({"clip": clip} if clip else {})
            )
            if len(jpeg) <= PICTURE_MAX:
                self.pictured.add(key)
                self.picture({"key": key, "page": safe_url(url), "jpeg": jpeg})
        except Exception:
            return

    def _prepare(self, page, keep_fixed=False) -> bool:
        try:
            ask(page, PREPARE_PICTURE_JS, keep_fixed)
            return True
        except Exception:
            return False  # not masked: no picture

    def _picture_start(self, page, start, banner):
        """The page as a first-time visitor sees it, and the cookie banner."""
        if self.picture and self._prepare(page, keep_fixed=True):
            self._take(page, "home", start["url"])
            if banner and banner["location"] == "main":
                self._take(page, "banner", start["url"], selector="[data-dpdp-banner]", mark=False)
            self._picture_form(page, start)

    def _picture_page(self, page, o):
        """A notice page: the passages the checks are about. A page with a form that asks for personal data: the form."""
        if not self.picture:
            return
        words = (o.get("link_text", "") + " " + o["path"] + " " + (o.get("title") or "")).lower()
        notice = any(k in words for k in [*self.cfg1["notice_link"], *self.cfg1["notice_heading"]])
        form = any(f.get("fields") for f in o.get("forms", []))
        if not (notice and "top" not in self.pictured) and not form:
            return
        if self._prepare(page):
            if notice:
                self._take(page, "top", o["url"], selector="h1,h2,main,body", mark=False)
                try:  # a narrower window wraps the text, so a whole sentence fits in a picture and stays readable
                    page.set_viewport_size({"width": READING_WIDTH, "height": 800})
                    for key, sentence in website_rules.passages(o["text"]).items():
                        self._take(page, key, o["url"], words=sentence)
                finally:
                    page.set_viewport_size({"width": 1280, "height": 800})
            self._picture_form(page, o)

    def _picture_form(self, page, o):
        for n, f in enumerate(o.get("forms", [])):
            if f.get("fields"):
                key = "form" if "form" not in self.pictured else "form2"
                ask(page, "n => document.forms[n] && document.forms[n].setAttribute('data-dpdp-form', '1')", n)
                self._take(page, key, o["url"], selector="[data-dpdp-form]", mark=False, height=380)
                return

    # ----- run
    def run(self, browser):
        """Run the crawl and journeys in the given browser and return the observations."""
        cfg1 = self.cfg1
        host = urlparse(self.url).hostname
        self.progress(f"Opening {host}")
        ctx, rec = self._context(browser, "before_choice")
        try:
            page = ctx.new_page()
            rec["media"] = bool(self.picture)
            start = self._visit_again(page, self.url, rec, "start")
            tries = start.pop("tries")
            rec["media"] = False
            self.obs["scope"]["attempted"] = 1
            self.obs["start"] = {k: start.get(k) for k in ("url", "ok", "status", "error", "error_kind", "error_code")}
            self.obs["start"]["tries"] = tries
            self.obs["start"]["https"] = bool(start.get("https"))
            self.obs["blocked"] += rec["blocked"]
            if not start["ok"]:
                self.obs["journeys"]["before_choice"] = {"state": "error", "reason": start["error"]}
                return self.obs
            self.obs["pages"].append(start)
            banner = self._find_banner(page, start=True)
            if not banner and self._services(rec)[0]:  # optional services were loaded: "no banner" would be a finding
                until = time.monotonic() + BANNER_WAIT
                while not banner and time.monotonic() < until and self._left_ms() > 10_000:
                    page.wait_for_timeout(500)
                    banner = self._find_banner(page, start=True)
            self.obs["banner"] = {
                "found": bool(banner),
                "location": banner["location"] if banner else None,
                "buttons": banner["buttons"][:10] if banner else [],
                # a banner that comes late, or stands in a frame, is not in the text of the page
                "text": banner["text"] if banner else "",
            }
            if not banner:
                try:
                    self.obs["banner"]["tool"] = ask(page, CMP_JS)
                except Exception:
                    self.obs["banner"]["tool"] = None
            self._picture_start(page, start, banner)
            # discovery: rendered links, then bounded sitemap traversal
            seen, queue = {self._key(self.url), self._key(page.url)}, []

            beyond = {"n": 0}

            def offer(href, text, src, depth=1):
                notice = self._names_a_notice(text, href)
                # one page for each address, whatever stands behind "?". A notice is different: "/?page_id=3" (WordPress)
                # and "/#/privacy" (an app with one page) are pages of their own
                app_page = notice and re.match(r"#!?/", "#" + urlparse(href).fragment)
                h = href if app_page else urldefrag(href)[0]
                key, inside = safe_url(h), self._key(h, whole=notice)
                if inside in seen:
                    return
                if depth > self.max_depth:  # never queued: counted and explained
                    if self._in_scope(h):
                        beyond["n"] += 1
                    return
                if not self._in_scope(h):
                    if notice and urlparse(h).scheme in (
                        "http",
                        "https",
                    ):  # named, never opened: it may be another company's
                        host = (urlparse(h).hostname or "").lower()
                        if host and host not in self.obs["notice_elsewhere"]:
                            self.obs["notice_elsewhere"].append(host)
                    return
                seen.add(inside)
                why = self._excluded(h)
                if why:
                    self.obs["excluded"].append({"url": key, "reason": why})
                    return
                if urlparse(h).path.lower().endswith(UNSUPPORTED_DOC):
                    if notice:
                        self.obs["notice_docs"].append(self._pdf_notice(ctx, h))
                    else:
                        self.obs["excluded"].append({"url": key, "reason": "Document other than a privacy notice"})
                    return
                queue.append({"href": h, "text": text, "from": src, "depth": depth})

            if self.notice_url and self._in_scope(self.notice_url):
                offer(self.notice_url, "privacy notice", "settings")
            for link in start.get("links", []):
                offer(link["href"], link["text"], "link")
            self._keep_notice_links(start)
            for u in self._sitemap(ctx, page.url):
                offer(u, "", "sitemap")
            order = lambda l: (l["from"] != "settings", self._rank(l), l.get("depth", 1))
            queue.sort(key=order)
            budget = self.page_limit - 1
            tabs, at_once = [page], PAGES_AT_ONCE
            i = 0
            while i < len(queue):  # breadth-first by priority, bounded by depth, page budget and time
                if i >= budget or time.monotonic() > self.deadline - self.reserve_s:
                    left = queue[i]
                    self.obs["scope"]["omitted"].append(safe_url(left["href"]))  # skipped, not failed
                    if i < budget:  # left out by the time limit, not by the page limit
                        self.obs["scope"]["time_cut"] = self.obs["scope"].get("time_cut", 0) + 1
                        if name := _key_page(left["text"] + " " + urlparse(left["href"]).path):
                            self.obs["scope"].setdefault("time_cut_key", []).append(name)
                    i += 1
                    continue
                batch = queue[i : min(i + at_once, budget)]
                while len(tabs) < len(batch):
                    tabs.append(ctx.new_page())
                for n in range(len(batch)):
                    self.progress(f"Inspecting {i + n + 2} of {min(self.page_limit, 1 + len(queue))} allowed pages")
                wanted = [(tab, x["href"], x["from"], x["text"]) for tab, x in zip(tabs, batch, strict=False)]
                seen_pages = self._visit_all(wanted, rec)
                if any(_too_busy(o) for o in seen_pages):
                    # The site or this computer could not keep up: pause, ask again one by one, and go on more slowly.
                    page.wait_for_timeout(3000)
                    again = [
                        self._visit(w[0], w[1], rec, w[2], w[3]) if _too_busy(o) else o
                        for w, o in zip(wanted, seen_pages, strict=True)
                    ]
                    if any(new["ok"] and not old["ok"] for old, new in zip(seen_pages, again, strict=True)):
                        at_once = max(1, at_once // 2)
                    seen_pages = again
                i += len(batch)
                n_before = len(queue)
                for tab, link, o in zip(tabs, batch, seen_pages, strict=False):
                    self.obs["scope"]["attempted"] += 1
                    o["depth"] = link.get("depth", 1)
                    if o["ok"]:
                        self._picture_page(tab, o)
                        for l2 in o.get("links", []):
                            offer(l2["href"], l2["text"], "link", o["depth"] + 1)
                    self._keep_notice_links(o)
                    self.obs["pages"].append(o)
                    if (
                        not o["ok"]
                        and o["error_kind"] == "not_html"
                        and any(k in (link["text"] + link["href"]).lower() for k in cfg1["notice_link"])
                    ):
                        self.obs["notice_docs"].append(
                            {"url": o["url"], "kind": "pdf", "inspected": False, "reason": o["error"]}
                        )
                if len(queue) > n_before:
                    queue[i:] = sorted(queue[i:], key=order)
            self.obs["scope"]["discovered"] = 1 + len(queue)
            self.obs["scope"]["beyond_depth"] = beyond["n"]
            services, third = self._services(rec)
            self._live("WEB-CON-001", services, "before any choice")
            self.obs["journeys"]["before_choice"] = {
                "state": "completed",
                "pages": sum(p["ok"] for p in self.obs["pages"]),
                "requests": len(rec["requests"]),
                "services": services,
                "third_party_hosts": third[:50],
                "cookies": self._cookies(ctx, host),
            }
            self.obs["blocked"] += [b for b in rec["blocked"] if b not in self.obs["blocked"]]
        finally:
            ctx.close()
        sc = self.obs["scope"]
        sc["inspected"] = sum(p["ok"] for p in self.obs["pages"])
        sc["failed"] = sum(not p["ok"] for p in self.obs["pages"])
        self._notices()
        self._without_scripts(browser)
        if banner and not self.cookie_choices:
            for j in ("reject", "accept", "preferences"):
                self.obs["journeys"][j] = {"state": "not_run", "reason": "Left out by you before the scan"}
        elif banner:
            self._consent_journey(browser, "reject", cfg1["reject_labels"])
            if self.run_accept:
                self._consent_journey(browser, "accept", cfg1["accept_labels"])
            else:
                self.obs["journeys"]["accept"] = {
                    "state": "not_run",
                    "reason": "Accept journey not approved in the source settings",
                }
            self._withdraw(browser, cfg1)
            if self.run_prefs:
                self._preferences(browser)
            else:
                self.obs["journeys"]["preferences"] = {
                    "state": "not_run",
                    "reason": "Preferences journey disabled in the source settings",
                }
        else:
            for j in ("reject", "accept", "preferences"):
                self.obs["journeys"][j] = {"state": "not_run", "reason": "No consent interface was recognised"}
        self.progress("Comparing form fields with disclosures")
        return self.obs

    def _cookies(self, ctx, host):
        out = []
        for c in ctx.cookies():
            dom = c["domain"].lstrip(".")
            out.append(
                {
                    "name": c["name"][:60],
                    "domain": dom,
                    "category": "known_tracker"
                    if _tracker_cookie(c["name"])
                    else "third_party"
                    if _site(dom) != _site(host)
                    else "first_party",
                }
            )
        return out[:100]

    def _without_scripts(self, browser):
        """How much of each linked notice can be read with scripts turned off: a count of characters, never the text."""
        docs = [d for d in self.obs["notice_docs"] if d.get("kind") == "linked" and d.get("inspected")][:3]
        if not docs or time.monotonic() > self.deadline - JOURNEY_MIN_S:
            return
        self.progress("Reading the notice without scripts")
        ctx, _ = self._context(browser, "no_scripts", scripts=False)
        try:
            page = ctx.new_page()
            for d in docs:
                try:
                    page.goto(d["url"], wait_until="domcontentloaded", timeout=15000)
                    d["scriptless_chars"] = int(ask(page, "document.body ? document.body.innerText.trim().length : 0"))
                except Exception:
                    continue  # could not be read without scripts: the rule says so
        finally:
            ctx.close()

    def _notices(self):
        heads, links = self.cfg1["notice_heading"], self.cfg1["notice_link"]
        for p in self.obs["pages"]:
            if not p["ok"]:
                continue
            title = (p.get("title") or "").lower()
            linked = (
                any(k in (p.get("link_text", "") + " " + p["path"].lower()) for k in links)
                or p["kind"] == "settings"
                or any(h in title for h in heads)
            )
            if linked and p["kind"] != "start":
                self.progress(f"Checking the notice on {p['path']}")
                self.obs["notice_docs"].append(
                    {"url": p["url"], "kind": "linked", "inspected": True, "text": p["text"], "lang": p.get("lang", "")}
                )
            for t in [] if linked else p.get("inline_notices", []):
                self.obs["notice_docs"].append(
                    {
                        "url": p["url"],
                        "kind": "inline",
                        "inspected": True,
                        "text": t,
                        "lang": p.get("lang", ""),
                        "page": p["url"],
                    }
                )
            for f in p.get("forms", []):
                if f.get("notice"):
                    self.obs["notice_docs"].append(
                        {
                            "url": p["url"],
                            "kind": "inline",
                            "inspected": True,
                            "text": f["notice"],
                            "lang": p.get("lang", ""),
                            "page": p["url"],
                            "form": f["id"],
                        }
                    )

    def _consent_journey(self, browser, name, labels):
        """Fresh context; observe before the click; click only a verified control inside the banner; confirm;
        observe immediately, then reload in the same context."""
        self.progress(f"Testing {name.title()} on the homepage")
        j = {"state": "stopped", "reason": "", "control": None, "services": [], "requests": 0}
        self.obs["journeys"][name] = j
        if time.monotonic() > self.deadline - JOURNEY_MIN_S:
            j.update(state="not_run", reason="Time budget reached")
            return
        ctx, rec = self._context(browser, name)
        try:
            page = ctx.new_page()
            o = self._visit_again(page, self.url, rec, "start")
            if not o["ok"]:
                j.update(state="error", reason=o["error"])
                return
            b = self._find_banner(page)
            if not b:
                j.update(reason="The consent interface did not appear in a fresh session")
                return
            label = self._pick(b["buttons"], labels)
            if not label:
                j.update(reason=f"No unambiguous {name} control in the banner")
                return
            j["control"] = label
            rec["phase"] = "immediate"
            res = ask(b["frame"], CLICK_IN_BANNER_JS, label)
            if res != "clicked":
                j.update(reason="Control could not be clicked safely")
                return
            page.wait_for_timeout(self.lim["observe_ms"])
            j["steps"] = 1
            again = self._find_banner(page)
            if again and name == "reject" and self._finish_refusal(again, j):
                page.wait_for_timeout(self.lim["observe_ms"])
                again = self._find_banner(page)
            if again:
                j.update(reason="Banner still visible after the click")
                return
            rec["phase"] = "reload"
            o2 = self._visit_again(page, self.url, rec, "start")
            if not o2["ok"]:
                j.update(state="error", reason=f"Reload failed: {o2['error']}")
                return
            page.wait_for_timeout(500)
            persisted = self._find_banner(page) is None
            services, third = self._services(rec)
            self._live("WEB-CON-004", [x for x in services if x["phase"] in ("immediate", "reload")], "after Reject")
            j.update(
                state="completed",
                reason="",
                confirmed=True,
                persisted=persisted,
                requests=len(rec["requests"]),
                services=[s for s in services if s["phase"] in ("immediate", "reload")],
                third_party_hosts=third[:50],
                cookies=self._cookies(ctx, urlparse(self.url).hostname),
            )
            if name == "reject":
                self._revisit(ctx, rec, j)
        except Exception as e:
            j.update(state="error", reason=f"Journey interrupted ({type(e).__name__})")
        finally:
            self.obs["blocked"] += rec["blocked"]
            ctx.close()

    def _finish_refusal(self, panel, j) -> bool:
        """The refusal opened a second layer: switch every optional purpose off and save, inside that panel only.
        Anything unclear (no switches, one that stays on, no single save button) is left alone and reported."""
        words = self.cfg1["necessary_words"]
        if not ask(panel["frame"], PANEL_JS, [words, True]):
            return False
        if any(c["initial"] and not c["necessary"] for c in ask(panel["frame"], PANEL_JS, [words, False])):
            return False
        save = self._pick(panel["buttons"], self.cfg1["save_labels"])
        if not save or ask(panel["frame"], CLICK_IN_BANNER_JS, save) != "clicked":
            return False
        j.update(steps=2, save_control=save)
        return True

    def _revisit(self, ctx, rec, after):
        """Revisit after a saved Reject: a new tab in the same browser profile, so the saved choice should apply."""
        r = {"state": "stopped", "after": "reject", "reason": "", "services": [], "banner_reappeared": None}
        self.obs["journeys"]["revisit"] = r
        if time.monotonic() > self.deadline:
            return r.update(state="not_run", reason="Time budget reached")
        try:
            rec["phase"] = "revisit"
            n0 = len(rec["requests"])
            p2 = ctx.new_page()
            o = self._visit_again(p2, self.url, rec, "start")
            if not o["ok"]:
                return r.update(state="error", reason=f"Revisit failed: {o['error']}")
            p2.wait_for_timeout(self.lim["observe_ms"])
            services, _ = self._services(rec)
            r.update(
                state="completed",
                banner_reappeared=self._find_banner(p2) is not None,
                requests=len(rec["requests"]) - n0,
                services=[s for s in services if s["phase"] == "revisit"],
                cookies=self._cookies(ctx, urlparse(self.url).hostname),
            )
        except Exception as e:
            r.update(state="error", reason=f"Revisit interrupted ({type(e).__name__})")

    def _withdraw(self, browser, cfg1):
        """Withdrawal after an approved Accept: fresh context, Accept, then find a visible consent-settings control
        outside any form, reopen the choices and Reject. Only visible links and buttons are clicked; nothing is
        submitted. If any step cannot be verified the journey stops with the reason (Needs Review)."""
        j = {
            "state": "stopped",
            "reason": "",
            "control": None,
            "route": None,
            "steps": 0,
            "services": [],
            "requests": 0,
        }
        self.obs["journeys"]["withdraw"] = j
        if not self.run_accept:
            return j.update(state="not_run", reason="Withdrawal needs the approved Accept journey")
        if time.monotonic() > self.deadline - JOURNEY_MIN_S:
            return j.update(state="not_run", reason="Time budget reached")
        self.progress("Testing consent withdrawal on the homepage")
        ctx, rec = self._context(browser, "withdraw")
        try:
            page = ctx.new_page()
            o = self._visit_again(page, self.url, rec, "start")
            if not o["ok"]:
                return j.update(state="error", reason=o["error"])
            b = self._find_banner(page)
            accept = self._pick(b["buttons"], cfg1["accept_labels"]) if b else None
            if not accept or ask(b["frame"], CLICK_IN_BANNER_JS, accept) != "clicked":
                return j.update(reason="Accept could not be given safely, so withdrawal was not tested")
            page.wait_for_timeout(self.lim["observe_ms"])
            route = ask(page, FIND_WITHDRAW_JS, list(WITHDRAW_LABELS))
            if not route:
                return j.update(reason="No visible control to change or withdraw consent was found on the page")
            j["route"], j["steps"] = route, 1
            page.click("[data-dpdp-withdraw='1']", timeout=5000)
            page.wait_for_timeout(self.lim["observe_ms"])
            if not self._in_scope(page.url):
                return j.update(reason="The withdrawal control left the approved site")
            b2 = self._find_banner(page)
            label = self._pick(b2["buttons"], cfg1["reject_labels"]) if b2 else None
            if not label:
                return j.update(reason="The reopened choices showed no unambiguous refusal control")
            j["control"], j["steps"] = label, 2
            rec["phase"] = "immediate"
            if ask(b2["frame"], CLICK_IN_BANNER_JS, label) != "clicked":
                return j.update(reason="The refusal control could not be clicked safely")
            page.wait_for_timeout(self.lim["observe_ms"])
            rec["phase"] = "reload"
            o2 = self._visit_again(page, self.url, rec, "start")
            if not o2["ok"]:
                return j.update(state="error", reason=f"Reload failed: {o2['error']}")
            page.wait_for_timeout(500)
            services, third = self._services(rec)
            j.update(
                state="completed",
                confirmed=self._find_banner(page) is None,
                requests=len(rec["requests"]),
                services=[s for s in services if s["phase"] in ("immediate", "reload")],
                third_party_hosts=third[:50],
                cookies=self._cookies(ctx, urlparse(self.url).hostname),
            )
        except Exception as e:
            j.update(state="error", reason=f"Journey interrupted ({type(e).__name__})")
        finally:
            self.obs["blocked"] += rec["blocked"]
            ctx.close()

    def _preferences(self, browser):
        self.progress("Testing the preferences panel")
        j = {"state": "stopped", "reason": "", "control": None, "categories": [], "saved": False, "services": []}
        self.obs["journeys"]["preferences"] = j
        if time.monotonic() > self.deadline - JOURNEY_MIN_S:
            j.update(state="not_run", reason="Time budget reached")
            return
        ctx, rec = self._context(browser, "preferences")
        try:
            page = ctx.new_page()
            o = self._visit_again(page, self.url, rec, "start")
            b = self._find_banner(page) if o["ok"] else None
            if not b:
                j.update(reason="The consent interface did not appear in a fresh session")
                return
            label = self._pick(b["buttons"], self.cfg1["preference_labels"])
            if not label:
                j.update(reason="No preferences control in the banner")
                return
            j["control"] = label
            if ask(b["frame"], CLICK_IN_BANNER_JS, label) != "clicked":
                j.update(reason="Control could not be clicked safely")
                return
            page.wait_for_timeout(800)
            cats = ask(b["frame"], PANEL_JS, [self.cfg1["necessary_words"], True])
            j["categories"] = [
                {"label": c["label"][:60], "initial": c["initial"], "necessary": c["necessary"]} for c in cats
            ]
            if not cats:
                j.update(reason="No selectable purposes found after opening preferences")
                return
            save = None
            for lab in self.cfg1["save_labels"]:
                r = ask(b["frame"], CLICK_BUTTON_JS, lab)
                if r == "clicked":
                    save = lab
                    break
            if not save:
                j.update(reason="No unambiguous save control in the preferences panel")
                return
            rec["phase"] = "immediate"
            page.wait_for_timeout(self.lim["observe_ms"])
            rec["phase"] = "reload"
            o2 = self._visit_again(page, self.url, rec, "start")
            services, _ = self._services(rec)
            j.update(
                state="completed" if o2["ok"] else "error",
                reason="" if o2["ok"] else o2["error"],
                saved=True,
                save_control=save,
                services=[s for s in services if s["phase"] in ("immediate", "reload")],
                persisted=self._find_banner(page) is None,
            )
        except Exception as e:
            j.update(state="error", reason=f"Journey interrupted ({type(e).__name__})")
        finally:
            self.obs["blocked"] += rec["blocked"]
            ctx.close()


# P0 and P1 flows (spec WEB-02): if one of these was found but could not be inspected, the run is partial.
REQUIRED_FLOWS = (
    "contact",
    "grievance",
    "sign up",
    "signup",
    "register",
    "registration",
    "create account",
    "checkout",
    "account",
    "preference",
    "cookie",
    "consent",
    "rights",
)


def _key_page(text: str) -> str:
    """Which kind of key page a link leads to (the notice, contact, sign-up, cookies...), or "" for any other page."""
    low = text.lower()
    if any(w in low for w in rulepack.load()["website_v1"].get("notice_link", [])):
        return "privacy notice"
    return next((w for w in REQUIRED_FLOWS if w in low), "")


UNSTABLE_PAGES = 3  # fewer lost pages than this never take the result away
# The cookie tests an overall result rests on. The others (accept, withdraw, preferences) leave their own checks open.
COOKIE_TESTS = {"before_choice": "The test before any cookie choice", "reject": "The Reject test"}


def _page_kind(p: dict) -> str:
    return _key_page(p.get("link_text", "") + " " + p.get("path", ""))


def _did_not_answer(p: dict) -> bool:
    """The website or the network failed, as opposed to a broken link, a file or an address we do not follow."""
    return p.get("error_kind") in ("timeout", "network", "inspection") or (
        p.get("error_kind") == "http_error" and ((p.get("status") or 500) >= 500 or p.get("status") in (403, 429))
    )


def _why_not(p: dict) -> str:
    text = p.get("error") or p.get("error_kind") or "it did not open"
    return text[:1].lower() + text[1:]


def _too_busy(o: dict) -> bool:
    """A page that may open when it is asked for again: a passing fault, not a broken link."""
    return o["error_kind"] in ("timeout", "network", "inspection") or o["status"] in (403, 429, 500, 502, 503, 504)


def run_state(obs: dict) -> tuple[str, str]:
    """Completed / Partial / Failed (WS-05). Pages left out by the time limit make a run partial only when a kind of
    key page was never read: otherwise the report says how many pages were read, and gives its result."""
    st = obs.get("start") or {}
    if not st.get("ok"):
        return "Failed", st.get("error") or "The start page could not be opened"
    gaps = []
    pages = obs.get("pages", [])
    if not any(p.get("ok") for p in pages):
        return "Failed", "No inspected pages"
    if obs.get("scope", {}).get("failed") and not any(not p["ok"] for p in pages):
        gaps.append("Page coverage incomplete")
    # What takes the overall result away is only what the result rests on: a kind of key page that was never read, a
    # website that mostly did not answer, or a cookie test that could not run. One ordinary page that did not open is
    # counted, shown under "Not checked" and never closes a gap (record.py), but every other result stands.
    read = {_page_kind(p) for p in pages if p.get("ok")}
    for p in pages:
        kind = "the page you chose" if p.get("kind") == "settings" else _page_kind(p)
        if not p["ok"] and kind and kind not in read:
            read.add(kind)  # named once
            gaps.append(f"{kind[:1].upper()}{kind[1:]} page: {_why_not(p)}")
    lost = [p for p in pages if not p["ok"] and _did_not_answer(p)]
    if len(lost) >= UNSTABLE_PAGES and len(lost) * 4 >= len(pages):
        gaps.append(f"{len(lost)} of {len(pages)} pages did not open, so the website was not stable enough to judge")
    missed = [n for n in dict.fromkeys(obs.get("scope", {}).get("time_cut_key") or []) if n not in read]
    if missed:
        gaps.append(f"Time limit reached before these key pages: {', '.join(missed[:4])}")
    for name, j in obs.get("journeys", {}).items():
        label = COOKIE_TESTS.get(name)
        if j.get("state") == "error" and label:
            gaps.append(f"{label} could not be completed: {j.get('reason')}")
        elif j.get("state") == "not_run" and j.get("reason") == "Time budget reached":
            gaps.append(f"Time limit reached before the {name.replace('_', ' ')} test")
    if gaps:
        return "Partial", "; ".join(gaps)
    return "Completed", ""


def _safe_observations(source):
    """Minimise dynamic labels before building instances, legacy inventory or rule evidence."""
    obs = copy.deepcopy(source)
    cfg = rulepack.load()["website_v1"]
    labels = set(sum((cfg[k] for k in ("accept_labels", "reject_labels", "preference_labels", "save_labels")), []))
    for entry in [
        obs.get("start", {}),
        *obs.get("pages", []),
        *obs.get("notice_docs", []),
        *obs.get("blocked", []),
        *obs.get("excluded", []),
    ]:
        for k in ("url", "page"):
            if entry.get(k):
                entry[k] = safe_url(entry[k])
        if "path" in entry:
            entry["path"] = safe_path(entry["path"].split("?")[0])
        if entry.get("lang") and not re.fullmatch(r"[a-zA-Z]{2,3}(-[a-zA-Z]{2,4})?", entry["lang"]):
            entry["lang"] = ""
        if entry.get("language_variants"):
            entry["language_variants"] = [v for v in entry["language_variants"] if re.fullmatch("[a-z-]{2,10}", v)]
        for form in entry.get("forms", []):
            form["fields"] = [{"category": f["category"]} for f in form.get("fields", [])]
            form["types"] = [t for t in form.get("types", []) if re.fullmatch(r"[A-Z][A-Z0-9_]{1,40}", t)]
            form.pop("asks", None)
            for key in ("value", "values", "action"):
                form.pop(key, None)
    if obs.get("settings", {}).get("notice_url"):
        obs["settings"]["notice_url"] = safe_url(obs["settings"]["notice_url"])
    if obs.get("settings", {}).get("exclude_paths"):
        obs["settings"]["exclude_paths"] = [safe_path(v.split("?")[0]) for v in obs["settings"]["exclude_paths"]]
    if obs.get("scope", {}).get("omitted"):
        obs["scope"]["omitted"] = [safe_url(u) for u in obs["scope"]["omitted"]]
    if obs.get("banner"):
        obs["banner"]["buttons"] = [b if b in labels else "other control" for b in obs["banner"].get("buttons", [])]
    for journey in obs.get("journeys", {}).values():
        for key in ("control", "save_control"):
            if journey.get(key) and journey[key] not in labels:
                journey[key] = "other control"
        for c in journey.get("categories", []):
            c["label"] = "necessary" if c.get("necessary") else "optional"
        for svc in journey.get("services", []):
            if svc.get("page"):
                svc["page"] = safe_url(svc["page"])
        if "cookies" in journey:
            cookies = []
            for cookie in journey["cookies"]:
                name = cookie.get("name", "")
                if not re.fullmatch(r"[a-zA-Z0-9_.-]{1,60}", name) or safe_path(name) != name:
                    name = "[redacted]"
                cookies.append({k: cookie[k] for k in ("category", "domain") if k in cookie} | {"name": name})
            journey["cookies"] = cookies
    return obs


def persistable(obs: dict) -> dict:
    """Observations without page text, links or raw requests (WS-03 minimum evidence)."""
    obs = _safe_observations(obs)
    pages = [
        {
            k: v
            for k, v in p.items()
            if k not in ("text", "links", "inline_notices", "title", "link_text", "html", "body", "raw_html")
        }
        | {"forms": [{k: v for k, v in f.items() if k != "notice"} for f in p.get("forms", [])]}
        for p in obs.get("pages", [])
    ]
    for p in pages:
        for f in p["forms"]:
            f["checkboxes"] = [{"checked": c.get("checked")} for c in f.get("checkboxes", [])]
        if "headers" in p:
            p["headers"] = dict.fromkeys(p["headers"] or {}, "")
    notices = [
        {k: v for k, v in n.items() if k != "text"} | ({"length": len(n.get("text", ""))} if n.get("text") else {})
        for n in obs.get("notice_docs", [])
    ]
    out = {k: v for k, v in obs.items() if k not in ("pages", "notice_docs")}
    if out.get("banner"):
        out["banner"] = {k: v for k, v in out["banner"].items() if k != "text"}
    return {**out, "pages": pages, "notice_docs": notices}


def scan_website(url: str, progress=lambda m: None, settings: dict | None = None, picture=None) -> dict:
    """Collect observations, evaluate the website rules, and return engine signals plus the V1 website section.

    picture: optional callback that receives {key, page, jpeg} for a few public pages. They are never in the result."""
    from playwright.sync_api import sync_playwright

    col = Collector(url, settings, progress, picture)
    with _gate(col.demo, col.inside) as col.gate, sync_playwright() as p:
        browser = _launch(p, col.gate)
        try:
            obs = col.run(browser)
            seen = {urlparse(b["url"]).hostname for b in obs["blocked"]}
            obs["blocked"] += [  # what a page tried past the first look: a redirect in a frame, a WebSocket
                {"url": f"//{host}", "reason": why, "journey": "connection"}
                for host, why in col.gate.refused.items()
                if host not in seen
            ]
            version = browser.version
        finally:
            browser.close()
    progress("Preparing findings")
    return build_result(obs, browser_version=version, own=(settings or {}).get("own"))


def build_result(obs: dict, browser_version: str = "", own: dict | None = None) -> dict:
    """Evaluate observations into the website section, engine signals and legacy inventory."""
    rp = rulepack.load()
    obs = _safe_observations(obs)
    state, why = run_state(obs)
    result = website_rules.evaluate(obs)
    signals, skipped = website_rules.to_engine(result, obs) if state != "Failed" else ([], set(website_rules.WEB_RULES))
    sc = obs["scope"]
    notice = next((n for n in obs.get("notice_docs", []) if n["kind"] == "linked" and n.get("inspected")), None)
    j = obs.get("journeys", {})
    section = {
        "schema": "website-v1",
        "run_state": state,
        "run_reason": why,
        "versions": {
            "rulepack": rp["version"],
            "dictionary": rp["website_v1"]["version"],
            "browser": browser_version,
            "legal_review": rp["website_v1"].get("legal_review", "draft"),
        },
        "observations": persistable(obs),
        **result,
        "inspected_paths": sorted({p["path"] for p in obs.get("pages", []) if p.get("ok")}),
    }
    inventory = {  # kept for existing screens and integrations
        "final_url": (obs.get("start") or {}).get("url"),
        "privacy_url": notice["url"] if notice else None,
        "consent_banner": bool((obs.get("banner") or {}).get("found")),
        "banner_buttons": (obs.get("banner") or {}).get("buttons", []),
        "banner_location": (obs.get("banner") or {}).get("location"),
        "reject_flow": {
            "button": j.get("reject", {}).get("control"),
            "trackers_after_reject": sorted({s["name"] for s in j.get("reject", {}).get("services", [])}),
        }
        if j.get("reject", {}).get("state") == "completed"
        else None,
        "pages": [{"url": p["url"], "lang": p.get("lang", "")} for p in obs.get("pages", []) if p.get("ok")],
        "trackers": [
            {"name": s["name"], "host": s["host"]}
            for s in {s["name"]: s for s in j.get("before_choice", {}).get("services", [])}.values()
        ],
        "cookies": j.get("before_choice", {}).get("cookies", []),
        "forms": [
            {
                "url": p["url"],
                "index": f["id"],
                "pii": sorted({x["category"] for x in f["fields"]}),
                "types": f.get("types", []),
            }
            for p in obs.get("pages", [])
            if p.get("ok")
            for f in p.get("forms", [])
            if f.get("fields") or f.get("types")
        ],
        "headers_present": sorted((obs["pages"][0].get("headers") or {}) if obs.get("pages") else []),
        "requests": j.get("before_choice", {}).get("requests", 0),
        "indian_languages": sorted({v for p in obs.get("pages", []) for v in p.get("language_variants", [])}),
        "scope": {k: (len(v) if isinstance(v, list) else v) for k, v in sc.items()},
    }
    if own and state != "Failed":  # the contacts of the records: compared here, and not kept
        mine = website_rules._Eval(obs).notices()
        if beside := published.compare(mine, own, rp["website_v1"]):
            inventory["published"] = beside
    errors = [f"Could not open {p['url']}: {p['error']}" for p in obs.get("pages", []) if not p["ok"]]
    errors += [
        f"{n.replace('_', ' ').title()} journey: {x.get('reason')}" for n, x in j.items() if x.get("state") == "error"
    ]
    if state == "Failed":  # the start page never opened: one reason, not one for every step that needed it
        errors = [f"Website scan failed: {why}"]
    return {
        "signals": signals,
        "skipped": skipped,
        "errors": errors,
        "inventory": inventory,
        "website": section,
        "state": state,
        "reason": why,
    }
