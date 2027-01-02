#!/usr/bin/env python3
"""Re-record the project previews in media/ from the live sites.

Run this after a project is redesigned, then look at the result before you
commit it. Every frame is the deployed app showing a real run: nothing is mocked
up and no number is changed.

USAGE
    python tools/capture_media.py alphaglyph|rltrader|rltrader-arms|tradeski|quantumsafe

alphaglyph, rltrader and tradeski each wake a Render backend, and the projects
share one monthly budget of hours, so run them only when a preview is out of date.
The first alphaglyph run saves the backend's answer in .capture-cache/ and later
runs on the same day reuse it: adjusting the framing costs no more hours.

Requires: playwright, pillow, imageio-ffmpeg.
"""

import io
import subprocess
import sys
from pathlib import Path

import imageio_ffmpeg
from PIL import Image
from playwright.sync_api import sync_playwright

SITE = Path(__file__).resolve().parent.parent
MEDIA = SITE / "media"
CACHE = SITE / ".capture-cache"
RENDER = "**/*.onrender.com/**"


class Clip:
    """Collects screenshots of one fixed rectangle and writes them as an MP4."""

    def __init__(self, page, name, fps, rect, size):
        self.page, self.name, self.rect, self.size = page, name, rect, size
        self.ff = subprocess.Popen(
            [imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-y",
             "-f", "image2pipe", "-framerate", str(fps), "-i", "-",
             # Tag the colours, or browsers guess and the video and poster differ.
             "-vf", f"scale={size[0]}:{size[1]}:flags=lanczos:out_color_matrix=bt709:out_range=tv,format=yuv420p",
             "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
             "-c:v", "libx264", "-preset", "veryslow", "-crf", "22",
             "-movflags", "+faststart", str(MEDIA / f"{name}.mp4")],
            stdin=subprocess.PIPE)
        print(f"recording {name} {size[0]}x{size[1]} at {fps} fps")

    def frame(self, repeat=1):
        png = self.page.screenshot(clip=self.rect)
        for _ in range(repeat):
            self.ff.stdin.write(png)
        return png

    def poster(self):
        save_webp(self.page.screenshot(clip=self.rect), self.name, self.size)

    def close(self):
        self.ff.stdin.close()
        if self.ff.wait():
            sys.exit("ffmpeg failed")


def save_webp(png, name, size=None):
    im = Image.open(io.BytesIO(png)).convert("RGB")
    if size and im.size != size:
        im = im.resize(size, Image.LANCZOS)
    im.save(MEDIA / f"{name}.webp", quality=88, method=6)
    print(f"wrote {name}.webp {im.size}")


def fit_width(page, selector, width):
    """Resize the window until the element is exactly `width` CSS pixels wide."""
    for _ in range(4):
        gap = width - page.locator(selector).bounding_box()["width"]
        if abs(gap) < 0.5:
            return
        v = page.viewport_size
        page.set_viewport_size({"width": round(v["width"] + gap), "height": v["height"]})
        page.wait_for_timeout(400)
    sys.exit(f"could not make {selector} {width}px wide")


def alphaglyph(browser):
    """A finished backtest: read along the equity curve, then its tests and trades."""
    fps, w, h = 15, 920, 516
    ctx = browser.new_context(viewport={"width": 960, "height": 760})
    CACHE.mkdir(exist_ok=True)
    har = CACHE / "alphaglyph.har"
    ctx.route_from_har(har, url=RENDER, update=not har.exists(), update_content="embed")
    page = ctx.new_page()
    page.goto("https://alphaglyph.org/backtest.html")
    page.click("[data-preset=dip]")
    page.wait_for_selector("#results-container:not([hidden])", timeout=120_000)
    stats = "#summary-stats"
    fit_width(page, stats, w)
    page.evaluate("s => scrollBy(0, document.querySelector(s).getBoundingClientRect().top - 90)", stats)
    # shortcut: the site draws the SPY line about 49 trading days early (by position,
    # not by date), so hide it with the chart's own legend. Delete this once fixed.
    spy = page.evaluate("""() => {
        const c = Chart.getChart('bt-chart'), i = c.legend.legendItems.findIndex(l => /SPY/.test(l.text));
        const h = c.legend.legendHitBoxes[i], r = c.canvas.getBoundingClientRect();
        return [r.x + h.left + h.width / 2, r.y + h.top + h.height / 2]; }""")
    page.mouse.click(*spy)
    page.mouse.move(2, 2)
    page.wait_for_timeout(2500)
    box = page.locator(stats).bounding_box()
    clip = Clip(page, "alphaglyph-replay", fps,
                {"x": round(box["x"]), "y": round(box["y"]) - 1, "width": w, "height": h}, (w, h))

    clip.poster()
    clip.frame(repeat=fps)
    chart = page.locator("#bt-chart").bounding_box()
    left, right = chart["x"] + 50, chart["x"] + chart["width"] - 4
    n = 10 * fps
    for i in range(n):
        page.mouse.move(left + (right - left) * i / (n - 1), chart["y"] + chart["height"] / 2)
        clip.frame()
    clip.frame(repeat=fps)
    page.mouse.move(2, 2)
    for tab in ("research-tab", "trades-tab"):
        page.click(f"[data-tab={tab}]")
        page.mouse.move(2, 2)
        page.wait_for_timeout(800)
        clip.frame(repeat=5 * fps)
    clip.close()
    ctx.close()


def rltrader(browser):
    """Agent Playground: step through a finished episode on real BTC-USD prices."""
    fps, w, h = 16, 980, 616
    ctx = browser.new_context(viewport={"width": 1400, "height": 1000}, device_scale_factor=1.5)
    page = ctx.new_page()
    page.goto("https://rl-for-crypto-and-stocks.vercel.app/#lab")
    page.click("#tab-playground", timeout=60_000)
    page.click("#pg-run")
    page.wait_for_selector("#pg-output:not([hidden])", timeout=120_000)
    page.evaluate("scrollBy(0, document.querySelector('#pg-scrub')"
                  ".getBoundingClientRect().bottom - innerHeight + 40)")
    page.wait_for_timeout(1000)
    # From the equity heading down to the step slider, the lab centred.
    panel = page.locator("#panel-playground").bounding_box()
    top = page.locator("#read-equity").bounding_box()["y"] - 16
    slider = page.locator("#pg-scrub").bounding_box()
    high = slider["y"] + slider["height"] + 16 - top
    wide = high * w / h
    rect = {"x": panel["x"] + panel["width"] / 2 - wide / 2, "y": top, "width": wide, "height": high}
    clip = Clip(page, "rltrader-lab", fps, rect, (w, h))
    last = int(page.get_attribute("#pg-scrub", "max"))
    step = """i => { const s = document.querySelector('#pg-scrub');
                     s.value = i; s.dispatchEvent(new Event('input', {bubbles: true})); }"""
    n = 13 * fps
    for i in range(n):
        page.evaluate(step, round(last * i / (n - 1)))
        clip.frame()
        if i == round(n * 0.6):
            clip.poster()
    clip.frame(repeat=round(2.5 * fps))
    clip.close()
    ctx.close()


def rltrader_arms(browser):
    """The memorised-or-generalised figure. Static, so no backend is needed."""
    ctx = browser.new_context(viewport={"width": 1400, "height": 900}, device_scale_factor=2)
    ctx.route(RENDER, lambda r: r.abort())
    page = ctx.new_page()
    page.goto("https://rl-for-crypto-and-stocks.vercel.app/")
    arms = page.locator("#rs-arms")
    arms.scroll_into_view_if_needed()
    page.wait_for_timeout(2500)
    box = arms.bounding_box()
    png = page.screenshot(clip={"x": box["x"] - 24, "y": box["y"] - 12,
                                "width": box["width"] + 48, "height": box["height"] + 24})
    im = Image.open(io.BytesIO(png))
    save_webp(png, "rltrader-arms", (1400, round(im.height * 1400 / im.width)))
    ctx.close()


def tradeski(browser):
    """The live dashboard (?live=1 opts an automated browser into the real backend)."""
    ctx = browser.new_context(viewport={"width": 1400, "height": 1050})
    page = ctx.new_page()
    page.goto("https://www.tradeski.dev/app?live=1")
    page.get_by_text("Try a sample portfolio").click(timeout=90_000)
    page.get_by_text("Indicators", exact=True).first.click()
    page.wait_for_timeout(12_000)
    if page.locator("#demo-banner, #wake-toast").count():
        sys.exit("the backend is not awake: wait a minute and run this again")
    save_webp(page.screenshot(), "tradeski-dashboard")
    ctx.close()


def quantumsafe(browser):
    """The Snippet scanner on its own sample. Runs in the browser, no backend."""
    ctx = browser.new_context(viewport={"width": 1000, "height": 900}, device_scale_factor=2)
    ctx.route(RENDER, lambda r: r.abort())
    page = ctx.new_page()
    page.goto("https://quantumsafescan.com/")
    page.click("#scan-tab-paste")
    page.click("#demo-sample")
    page.wait_for_timeout(2000)
    page.evaluate("scrollBy(0, document.querySelector('.demo-grid').getBoundingClientRect().top - 110)")
    page.wait_for_timeout(800)
    box = page.locator(".demo-grid").bounding_box()
    w = box["width"] + 40
    h = w * 961 / 1400  # the page shows the top 16:10 of this, so keep the content high
    save_webp(page.screenshot(clip={"x": box["x"] - 20, "y": box["y"] - 20,
                                    "width": w, "height": h}),
              "quantumsafe-scan", (1400, 961))
    ctx.close()


TARGETS = {"alphaglyph": alphaglyph, "rltrader": rltrader, "rltrader-arms": rltrader_arms,
           "tradeski": tradeski, "quantumsafe": quantumsafe}

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in TARGETS:
        sys.exit(__doc__)
    with sync_playwright() as p:
        b = p.chromium.launch()
        TARGETS[sys.argv[1]](b)
        b.close()
