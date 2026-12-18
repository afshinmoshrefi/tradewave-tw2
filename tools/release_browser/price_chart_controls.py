#!/usr/bin/env python3
"""Press EVERY price-chart control and prove the chart picture changes, then changes back.

Rule (docs/TRADEWAVE_ECOSYSTEM.md, price chart section): any change that touches the price chart
(LineChart.js, StockLineChart.js, PriceRangeButton.js, ProjectionButton.js, the chart plugins or
Settings > Price Chart) runs this test on the dev build before dev is called done, and every
staging release runs it as a gate.

Why: 2026-12-17 the Zoom change memoized the chart data/options. The E (earnings) toggle only
changes a ref read by a plugin, so it stopped repainting. Every gate passed because no gate pressed
E. This test presses each control and compares canvas pixels, so a control that silently stops
repainting fails here.

Controls checked (desktop 1440x1000, current price chart of the first opportunity row that has
earnings markers):
  earnings  E pill: off removes the earnings purple, on restores it
  zoom      every "Price chart zoom" choice changes the picture; the original choice restores it
  proj      every "Price chart projection" choice changes the picture; the original restores it
  timeframe D/W pill: weekly changes the picture; daily restores it
  maxproj   "Show Projection (N-Y)" pill, when shown: on changes, off restores
  charttype Settings > Price Chart > Line and OHLC change the picture; Candle (the default) restores it
  volume    Settings > Price Chart > Show Volume off changes the picture; on restores it

Needs a logged-in wave viewer at BASE (default: the private release fixture on 127.0.0.1:8768,
see the release package fixture/server.py; it serves the build under test and proxies reads).
Usage: price_chart_controls.py <out.json> <screenshot-prefix> [base-url]
Exit code 0 = passed, 1 = failed.
"""
import datetime
import json
import sys
import time

from playwright.sync_api import sync_playwright

OUT, SHOTS = sys.argv[1], sys.argv[2]
BASE = (sys.argv[3] if len(sys.argv) > 3 else "http://127.0.0.1:8768").rstrip("/")
PROJ = "button[aria-label^='Price chart projection']"
ZOOM = "button[aria-label^='Price chart zoom']"
E_XP = "xpath=//div[contains(@class,'linechart-desc')]//span[normalize-space(text())='E']"
TF_XP = "xpath=//div[contains(@class,'linechart-desc')]//span[normalize-space(text())='D' or normalize-space(text())='W']"
MAXP_XP = "xpath=//div[contains(@class,'linechart-desc')]//span[starts-with(normalize-space(.),'Proj ') and substring(normalize-space(.), string-length(normalize-space(.)) - 1) = '-Y']"
CHANGED = 0.004    # share of sampled cells that must differ for "the picture changed"
RESTORED = 0.004   # share of sampled cells allowed to differ from the start for "changed back"

# Grayscale fingerprint of the largest price-chart canvas, sampled on a 240x120 grid.
PRINT_JS = """() => {
  const c=[...document.querySelectorAll('.linechart-parent canvas')].filter(x=>x.width>300).sort((a,b)=>b.width*b.height-a.width*a.height)[0];
  if(!c) return null; const d=c.getContext('2d').getImageData(0,0,c.width,c.height).data; const W=240,H=120,o=[];
  for(let j=0;j<H;j++) for(let i=0;i<W;i++){ const x=Math.floor((i+.5)*c.width/W), y=Math.floor((j+.5)*c.height/H), k=(y*c.width+x)*4;
    o.push(Math.round((d[k]*3+d[k+1]*6+d[k+2])/10*d[k+3]/255)); }
  return o; }"""
PURPLE_JS = """() => { const c=[...document.querySelectorAll('.linechart-parent canvas')].find(x=>x.width>300); if(!c) return -1;
  const d=c.getContext('2d').getImageData(0,0,c.width,c.height).data; let n=0;
  for(let i=0;i<d.length;i+=4){ const r=d[i],g=d[i+1],b=d[i+2]; if(r>150&&r<215&&g>50&&g<110&&b>150&&b<215) n++; } return n; }"""

errs = []
res = {"at": datetime.datetime.now(datetime.timezone.utc).isoformat(), "base": BASE, "controls": {}, "checks": {}}


def diff(a, b):
    if not a or not b or len(a) != len(b):
        return 1.0
    return sum(1 for x, y in zip(a, b) if abs(x - y) > 12) / len(a)


def wait_for(pg, pred, secs):
    end = time.time() + secs
    while time.time() < end:
        try:
            if pred():
                return True
        except Exception:
            pass
        pg.wait_for_timeout(500)
    return False


def settle(pg, ms=2500):
    # Chart.js animates; wait, then wait until two fingerprints agree.
    pg.wait_for_timeout(ms)
    prev = pg.evaluate(PRINT_JS)
    for _ in range(10):
        pg.wait_for_timeout(700)
        cur = pg.evaluate(PRINT_JS)
        if diff(prev, cur) < 0.001:
            return cur
        prev = cur
    return prev


def dismiss(pg):
    try:
        pg.wait_for_selector(".tw-getting-started-video-overlay", timeout=8000)
        pg.get_by_role("button", name="Go to Wave Viewer").click(timeout=5000)
    except Exception:
        pass
    try:
        if pg.locator(".tw-whats-new__done").count() and pg.locator(".tw-whats-new__done").first.is_visible():
            pg.locator(".tw-whats-new__done").first.click(timeout=3000)
            pg.wait_for_timeout(800)
    except Exception:
        pass


def ensure_current(pg):
    if pg.locator(ZOOM).count():
        return True
    cur = pg.locator(".linechart-desc").get_by_text("Current", exact=True)
    if cur.count():
        cur.first.click()
        pg.wait_for_timeout(5000)
    return wait_for(pg, lambda: pg.locator(ZOOM).count() > 0, 30)


def open_settings(pg, category):
    if not pg.get_by_text("Opp Table", exact=True).count():
        for c in pg.locator("svg").all()[:25]:
            try:
                c.click(timeout=1500)
                pg.wait_for_timeout(600)
                if pg.get_by_text("Securities Groups", exact=True).count():
                    break
                pg.keyboard.press("Escape")
            except Exception:
                pass
    pg.get_by_text(category, exact=True).first.click()
    pg.wait_for_timeout(800)


def close_settings(pg):
    pg.mouse.click(1400, 980)
    pg.wait_for_timeout(600)


def menu_pick(pg, button, label):
    pg.locator(button).first.click()
    pg.wait_for_timeout(500)
    pg.get_by_role("menuitemradio", name=label, exact=True).click()


def menu_labels(pg, button):
    pg.locator(button).first.click()
    pg.wait_for_timeout(500)
    items = pg.get_by_role("menuitemradio").all()
    labels = [i.inner_text().strip() for i in items]
    checked = [i.inner_text().strip() for i in items if i.get_attribute("aria-checked") == "true"]
    pg.keyboard.press("Escape")
    pg.wait_for_timeout(300)
    if pg.get_by_role("menuitemradio").count():
        pg.locator(button).first.click()
        pg.wait_for_timeout(300)
    return labels, (checked[0] if checked else None)


def check_toggle(pg, name, press_off, press_on, extra=None):
    r = {}
    try:
        start = settle(pg)
        if extra:
            r["start_extra"] = extra()
        press_off()
        mid = settle(pg)
        if extra:
            r["mid_extra"] = extra()
        pg.locator(".linechart-parent").first.screenshot(path=f"{SHOTS}-{name}-changed.png")
        press_on()
        end = settle(pg)
        if extra:
            r["end_extra"] = extra()
        r["changed"] = round(diff(start, mid), 4)
        r["restored_diff"] = round(diff(start, end), 4)
        r["passed"] = r["changed"] >= CHANGED and r["restored_diff"] <= RESTORED
    except Exception as ex:
        r["error"] = str(ex)[:300]
        r["passed"] = False
    res["controls"][name] = r
    return r["passed"]


def check_menu(pg, name, button):
    r = {"choices": {}}
    try:
        labels, original = menu_labels(pg, button)
        r["labels"], r["original"] = labels, original
        start = settle(pg)
        for lab in labels:
            if lab == original:
                continue
            menu_pick(pg, button, lab)
            cur = settle(pg)
            r["choices"][lab] = round(diff(start, cur), 4)
        if original:
            menu_pick(pg, button, original)
        end = settle(pg)
        r["restored_diff"] = round(diff(start, end), 4)
        r["passed"] = (bool(original) and len(r["choices"]) == len(labels) - 1 and len(labels) >= 2
                       and all(v >= CHANGED for v in r["choices"].values()) and r["restored_diff"] <= RESTORED)
    except Exception as ex:
        r["error"] = str(ex)[:300]
        r["passed"] = False
    res["controls"][name] = r
    return r["passed"]


def chart_type(pg, label):
    open_settings(pg, "Price Chart")
    pg.get_by_role("button", name=label, exact=True).first.click()
    pg.wait_for_timeout(500)
    close_settings(pg)


def volume(pg):
    open_settings(pg, "Price Chart")
    pg.get_by_role("checkbox", name="Show Volume").first.click()
    pg.wait_for_timeout(500)
    close_settings(pg)


with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": 1440, "height": 1000}, timezone_id="America/New_York")
    ctx.add_cookies([{"name": "WindowNumber", "value": "0", "url": BASE + "/"}])
    ctx.add_init_script("""try{['showEarnings','priceChartType','showVolume','priceChartTimeframe'].forEach(k=>localStorage.removeItem(k))}catch(e){}""")
    pg = ctx.new_page()
    pg.on("pageerror", lambda e: errs.append(str(e)[:200]))
    try:
        pg.goto(BASE + "/app/", wait_until="domcontentloaded")
        pg.wait_for_selector("tbody tr td", timeout=90000)
        dismiss(pg)
        pg.wait_for_timeout(2000)
        row = None
        for i in range(0, 8):
            pg.locator("tbody tr").nth(i).locator("td").nth(1).click()
            pg.wait_for_timeout(7000)
            dismiss(pg)
            ensure_current(pg)
            pg.wait_for_timeout(2500)
            if pg.locator(E_XP).count() and pg.locator(PROJ).count():
                row = i
                break
        res["row"] = row
        res["symbol_text"] = pg.locator(".linechart-desc").first.inner_text()[:120] if pg.locator(".linechart-desc").count() else None
        if row is None:
            res["error"] = "no row in the first 8 shows both the E pill and the Proj control (earnings data missing?)"
        else:
            E = lambda: pg.locator(E_XP).first.click()
            check_toggle(pg, "earnings", E, E, extra=lambda: pg.evaluate(PURPLE_JS))
            ex = res["controls"]["earnings"]
            if ex.get("passed"):
                on, off, again = ex["start_extra"], ex["mid_extra"], ex["end_extra"]
                ex["passed"] = on > 0 and off < 0.8 * on and on - off >= 300 and again >= 0.9 * on
            check_menu(pg, "zoom", ZOOM)
            check_menu(pg, "proj", PROJ)
            TF = lambda: pg.locator(TF_XP).first.click()
            check_toggle(pg, "timeframe", TF, TF)
            if pg.locator(MAXP_XP).count():
                MP = lambda: pg.locator(MAXP_XP).first.click()
                check_toggle(pg, "maxproj", MP, MP)
            else:
                res["controls"]["maxproj"] = {"shown": False, "passed": True}
            # The default chart type is Candle (localStorage cleared above): Line and OHLC must each
            # change the picture, and Candle must restore it.
            for t in ("Line", "OHLC"):
                check_toggle(pg, "charttype-" + t.lower(), lambda t=t: chart_type(pg, t), lambda: chart_type(pg, "Candle"))
            check_toggle(pg, "volume", lambda: volume(pg), lambda: volume(pg))
        pg.screenshot(path=SHOTS + "-final.png")
    except Exception as ex:
        res["error"] = str(ex)[:300]
    b.close()

res["checks"] = {k: bool(v.get("passed")) for k, v in res["controls"].items()}
res["page_errors"] = errs[:10]
expected = {"earnings", "zoom", "proj", "timeframe", "maxproj", "charttype-line", "charttype-ohlc", "volume"}
res["passed"] = bool(res.get("row") is not None and expected <= set(res["checks"]) and all(res["checks"].values()) and not errs)
open(OUT, "w").write(json.dumps(res, indent=2))
print("price chart controls passed:", res["passed"], res["checks"], "errors:", len(errs), res.get("error", ""))
sys.exit(0 if res["passed"] else 1)
