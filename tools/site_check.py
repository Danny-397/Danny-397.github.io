"""Load every page of the 7 project sites in a real browser and report problems.

Run by .github/workflows/site-check.yml. Prints a plain report and exits 1 if
anything is wrong.

Costs no Render hours: every request to *.onrender.com is aborted before it
leaves the browser, and nothing is clicked except the chess board, whose
engine runs in the page. Tradeski serves automated browsers its saved
snapshot, so its pages never call the backend from here anyway.
"""
import sys
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

AG = "https://alphaglyph.org/"
QS = "https://quantumsafescan.com/"
PAGES = (
    ["https://danny-397.github.io/", "https://danny-397.github.io/neural-canvas/"]
    + ["https://www.tradeski.dev/", "https://www.tradeski.dev/app",
       "https://www.tradeski.dev/options", "https://www.tradeski.dev/privacy.html"]
    + [AG] + [AG + p + ".html" for p in
              "backtest options portfolio predict research screener tools".split()]
    + ["https://rl-for-crypto-and-stocks.vercel.app/", "https://rlchess.xyz/"]
    + [QS] + [QS + p + ".html" for p in
              "scan migration research login privacy terms".split()]
)
WIDTHS = [(1440, 900), (390, 844)]
SITE_HOSTS = {urlparse(u).hostname for u in PAGES}
# Third-party noise that says nothing about the sites themselves.
IGNORE = ("google-analytics", "googletagmanager", "plausible", "fonts.g",
          "favicon", "vercel-insights", "/_vercel/")
BAD_TEXT = ("undefined", "NaN", "[object Object]")

problems = []
render_calls = set()


def note(msg):
    problems.append(msg)
    print("PROBLEM:", msg)


def block_render(route):
    render_calls.add(route.request.url.split("?")[0])
    route.abort()


def check_page(ctx, url, w):
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(f"script error: {e}"))
    page.on("console", lambda m: m.type == "error" and errors.append(f"console: {m.text[:160]}"))

    def failed(req):
        u = req.url
        if "onrender.com" in u or any(s in u for s in IGNORE):
            return
        errors.append(f"request failed: {u[:160]} ({req.failure})")
    page.on("requestfailed", failed)

    try:
        resp = page.goto(url, wait_until="load", timeout=45000)
        page.wait_for_timeout(2500)
    except Exception as e:
        note(f"{url} @{w}px did not load: {str(e).splitlines()[0]}")
        page.close()
        return []
    if resp is None or resp.status >= 400:
        note(f"{url} @{w}px returned HTTP {resp.status if resp else '?'}")
    overflow = page.evaluate("document.documentElement.scrollWidth - innerWidth")
    if overflow > 1:
        note(f"{url} @{w}px is {overflow}px wider than the screen (sideways scroll)")
    text = page.evaluate("document.body ? document.body.innerText : ''")
    for bad in BAD_TEXT:
        if f" {bad} " in f" {text} ".replace("\n", " "):
            note(f"{url} @{w}px shows the text '{bad}'")
    # A blocked onrender.com call logs "net::ERR_FAILED" with no URL: expected.
    for e in errors:
        if "onrender.com" in e or "net::ERR_FAILED" in e:
            continue
        note(f"{url} @{w}px {e}")
    links = page.eval_on_selector_all("a[href]", "els => els.map(a => a.href)")
    page.close()
    return links


# Black pieces still on ranks 7-8; below 16 means the engine has moved.
BLACK_HOME = """() => [...document.querySelectorAll('[data-sq$="7"], [data-sq$="8"]')]
    .filter(el => (el.querySelector('img.piece')?.getAttribute('src') || '').includes('/b')).length"""


def check_chess(ctx):
    """Play 1. e4 and wait for the in-browser engine to answer."""
    page = ctx.new_page()
    try:
        page.goto("https://rlchess.xyz/", wait_until="load", timeout=45000)
        page.click("button[data-tab=play]")
        page.click("#newBtn")
        page.wait_for_timeout(1000)
        page.click("[data-sq=e2]")
        page.click("[data-sq=e4]")
        page.wait_for_function(f"() => ({BLACK_HOME})() < 16", timeout=20000)
    except Exception as e:
        note(f"rlchess.xyz: the engine did not answer 1. e4 ({str(e).splitlines()[0][:120]})")
    page.close()


def check_links(req, links):
    seen = set()
    for link in sorted(links):
        u = link.split("#")[0]
        host = urlparse(u).hostname
        if not u.startswith("http") or host not in SITE_HOSTS or u in seen:
            continue
        seen.add(u)
        try:
            r = req.get(u, timeout=30000, max_redirects=5)
            if r.status >= 400:
                note(f"broken link: {u} returns {r.status}")
        except Exception as e:
            note(f"broken link: {u} ({str(e).splitlines()[0]})")
    return len(seen)


def main():
    all_links = set()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for w, h in WIDTHS:
            ctx = browser.new_context(viewport={"width": w, "height": h},
                                      is_mobile=w < 500, has_touch=w < 500)
            ctx.route("**/*onrender.com*/**", block_render)
            ctx.route("**/*onrender.com*", block_render)
            for url in PAGES:
                all_links.update(check_page(ctx, url, w))
            ctx.close()
        ctx = browser.new_context()
        ctx.route("**/*onrender.com*/**", block_render)
        check_chess(ctx)
        n = check_links(ctx.request, all_links)
        ctx.close()
        browser.close()

    print(f"\nChecked {len(PAGES)} pages at {len(WIDTHS)} widths and {n} same-site links.")
    if render_calls:
        print("Blocked these backend calls made on page load (no Render hours used):")
        for u in sorted(render_calls):
            print("  ", u)
    if problems:
        print(f"\n{len(problems)} problem(s) found.")
        sys.exit(1)
    print("All 7 sites OK.")


if __name__ == "__main__":
    main()
