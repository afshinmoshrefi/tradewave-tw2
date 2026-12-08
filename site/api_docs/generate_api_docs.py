#!/usr/bin/env python3
"""
TradeWave API developer-docs generator.

Reads  /home/flask/api/openapi.yaml   (the frozen REST contract)
Reads  /home/flask/api/MCP_TOOLS.md   (20 MCP tools - 8 flagship + 12 primitives)
Reads  /home/flask/apiserver/tiers.py (tier limits - imported directly)
Writes 7 static HTML files into the same directory as this script:

  quickstart.html    - get a key + first call in 5 minutes
  authentication.html - Bearer auth, key creation/rotation, BYOK for MCP
  api-reference.html  - all 13 endpoints, regenerated from openapi.yaml
  mcp-reference.html  - 20 tools (8 flagship + 12 primitives) + OAuth and BYOK connection paths
  data-dictionary.html - every field + all 15 live markets defined in plain English
  rate-limits.html    - per-tier limits, headers, error shape, upgrade stub
  changelog.html      - v1 release notes

Re-run any time openapi.yaml changes to keep the API reference in sync.
No external build step needed - pure stdlib (+ PyYAML, which is in venv-api).

Usage:
    /home/flask/venv/bin/python generate_api_docs.py
    # or from the api_docs dir:
    python3 generate_api_docs.py
"""

from __future__ import annotations

import re
import sys
import textwrap
from datetime import datetime
from pathlib import Path

import yaml

# Resolve imports from the checkout as well as from the deployed /home/flask
# layout. This keeps generation reproducible on a developer workstation.
HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "site" / "lib"))

# ---------------------------------------------------------------------------
# Env-driven URL config (resolves per-env: dev/staging/prod)
# ---------------------------------------------------------------------------
import portal_urls  # noqa: E402
import portal_seo  # noqa: E402

# Convenient aliases used throughout the generators
API_BASE    = portal_urls.API_BASE      # e.g. https://api-dev.trxstat.com/v1
MCP_URL     = portal_urls.MCP_URL      # e.g. https://mcp-dev.trxstat.com
CONSOLE_URL = portal_urls.CONSOLE_URL  # e.g. https://tw2-dev.trxstat.com/account/api
MAIN_URL    = portal_urls.MAIN_URL     # e.g. https://tw2-dev.trxstat.com

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
OPENAPI_YAML = REPO_ROOT / "api" / "openapi.yaml"
MCP_TOOLS_MD = REPO_ROOT / "api" / "MCP_TOOLS.md"
HEADER_PARTIAL = REPO_ROOT / "site" / "templates" / "_tw_header.html"
OUTPUT_DIR = HERE                       # write HTML next to this script

YEAR = datetime.now().year

# ---------------------------------------------------------------------------
# Load source data
# ---------------------------------------------------------------------------

def load_openapi() -> dict:
    with open(OPENAPI_YAML, encoding="utf-8") as f:
        return yaml.safe_load(f)

# Tier data is in tiers.py - import it directly so we stay in sync.
sys.path.insert(0, str(REPO_ROOT / "apiserver"))
from tiers import API_TIERS, API_PRICING_LIVE  # noqa: E402

# ---------------------------------------------------------------------------
# Shared layout helpers
# ---------------------------------------------------------------------------

def load_header() -> str:
    """The shared site header, slimmed to a DEVELOPER-PORTAL nav. The raw partial carries the full
    CONSUMER menu (Wave Viewer, Tickers, Scorecard, Insights, Research, News) with root-relative
    URLs that resolve to the WRONG host when served from the dev-portal domain - so for docs/learn/
    playground we both drop the consumer crowd and use ABSOLUTE dev-portal URLs (these pages live
    under /docs, /learn, /playground, so relative links would be wrong). The shared partial and the
    consumer site are untouched. Mirrors api_marketing.generate.page_shell."""
    header = HEADER_PARTIAL.read_text(encoding="utf-8")
    for old, new in (
        ('href="/"',        f'href="{portal_urls.MAIN_URL}"'),
        ('href="/login"',   f'href="{portal_urls.LOGIN_URL}"'),
    ):
        header = header.replace(old, new)
    dev_nav = (
        '<div class="tw-nav-links" id="tw-nav-links">\n'
        f'      <a href="{portal_urls.PORTAL_URL}">API</a>\n'
        f'      <a href="{portal_urls.API_QUICKSTART_URL}">Docs</a>\n'
        f'      <a href="{portal_urls.API_PRICING_URL}">Pricing</a>\n'
        f'      <a href="{portal_urls.MCP_SETUP_URL}">MCP</a>\n'
        f'      <a href="{portal_urls.PORTAL_URL}/for-ai-agents.html">For AI agents</a>\n'
        f'      <a href="{portal_urls.LEARN_HOME_URL}">Learn</a>\n'
        f'      <a href="{portal_urls.LOGIN_URL}" id="tw-auth-link">Log In</a>\n'
        f'      <a href="{portal_urls.signup_url("/account/api/keys")}" id="tw-cta-link" class="tw-btn-primary">Get API Key</a>\n'
        '    </div>'
    )
    return re.sub(
        r'<div class="tw-nav-links" id="tw-nav-links">.*?</div>',
        lambda _m: dev_nav, header, count=1, flags=re.DOTALL,
    )


# CSS shared across all doc pages - brand-consistent with the site
PAGE_CSS = """
:root {
  --bg:          #0f0a15;
  --bg-alt:      #15101e;
  --bg-card:     #0c1225;
  --bg-code:     #111827;
  --text:        #e5e7eb;
  --text-dim:    #9ca3af;
  --text-muted:  #6b7280;
  --border:      #1f2937;
  --border-light:#374151;
  --accent:      #6366f1;
  --accent2:     #8b5cf6;
  --accent3:     #a855f7;
  --accent-green:#64dc8c;
  --link:        #a78bfa;
  --link-hover:  #c4b5fd;
  --success:     #10b981;
  --danger:      #ef4444;
  --warning:     #f59e0b;
  --grad:        linear-gradient(135deg, #6366f1 0%, #8b5cf6 50%, #a855f7 100%);
  --grad-text:   linear-gradient(135deg, #ffffff 0%, #c7d2fe 100%);
}
*{margin:0;padding:0;box-sizing:border-box;}
html{scroll-behavior:smooth;}
body{
  font-family:'Inter',-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Arial,sans-serif;
  background:var(--bg);color:var(--text);line-height:1.7;font-size:16px;
}
a{color:var(--link);text-decoration:none;}
a:hover{color:var(--link-hover);text-decoration:underline;}
code,kbd,samp{
  font-family:'SFMono-Regular',Consolas,'Liberation Mono',Menlo,monospace;
  font-size:0.88em;
}

/* ---- layout ---- */
.docs-wrap{display:flex;min-height:100vh;}

.docs-sidebar{
  width:240px;flex-shrink:0;
  background:var(--bg-alt);
  border-right:1px solid var(--border);
  padding:24px 0;
  position:sticky;top:0;height:100vh;overflow-y:auto;
}
.docs-sidebar h2{
  font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:0.8px;
  color:var(--text-muted);padding:0 20px;margin:20px 0 8px;
}
.docs-sidebar h2:first-child{margin-top:0;}
.docs-sidebar a{
  display:block;padding:7px 20px;font-size:14px;font-weight:500;
  color:var(--text-dim);text-decoration:none;transition:all 0.15s;
}
.docs-sidebar a:hover,.docs-sidebar a.active{
  color:#fff;background:rgba(99,102,241,0.12);
}
.docs-sidebar .sidebar-divider{
  border:none;border-top:1px solid var(--border);margin:12px 0;
}

.docs-main{flex:1;min-width:0;padding:48px 56px 80px;max-width:900px;}
@media(max-width:960px){.docs-main{padding:32px 24px 60px;}}
@media(max-width:720px){
  .docs-sidebar{display:none;}
  .docs-main{padding:24px 16px 48px;}
}

/* ---- hero ---- */
.docs-hero{
  background:linear-gradient(135deg,rgba(99,102,241,0.15) 0%,rgba(168,85,247,0.10) 100%);
  border-bottom:1px solid var(--border);
  padding:64px 24px 48px;text-align:center;
}
.docs-hero h1{
  font-size:44px;font-weight:800;margin:0 0 14px;
  background:var(--grad);-webkit-background-clip:text;
  -webkit-text-fill-color:transparent;background-clip:text;
}
.docs-hero p{margin:0 auto;max-width:640px;color:var(--text-dim);font-size:18px;}
@media(max-width:640px){.docs-hero h1{font-size:30px;}.docs-hero p{font-size:16px;}}

/* ---- typography ---- */
h1{font-size:36px;font-weight:800;margin:0 0 20px;
   background:var(--grad-text);-webkit-background-clip:text;
   -webkit-text-fill-color:transparent;background-clip:text;}
h2{font-size:26px;font-weight:700;color:#fff;margin:48px 0 16px;padding-top:8px;}
h3{font-size:20px;font-weight:700;color:#f3f4f6;margin:32px 0 12px;}
h4{font-size:16px;font-weight:600;color:#e5e7eb;margin:24px 0 8px;}
p{color:var(--text);margin-bottom:16px;line-height:1.75;}
ul,ol{padding-left:22px;margin-bottom:16px;}
li{margin-bottom:8px;color:var(--text);}
strong{color:#fff;}
hr{border:none;border-top:1px solid var(--border);margin:40px 0;}

/* ---- callout boxes ---- */
.callout{
  border-radius:12px;padding:18px 22px;margin:24px 0;
  border-left:4px solid var(--accent);
  background:rgba(99,102,241,0.08);
}
.callout.green{border-color:var(--success);background:rgba(16,185,129,0.08);}
.callout.yellow{border-color:var(--warning);background:rgba(245,158,11,0.08);}
.callout p{margin:0;font-size:15px;}
.callout strong{color:inherit;}

/* ---- code ---- */
pre{
  background:var(--bg-code);border:1px solid var(--border);
  border-radius:10px;padding:20px;overflow-x:auto;margin:16px 0 24px;
  font-size:13.5px;line-height:1.65;
}
pre code{font-size:inherit;color:#e2e8f0;}
.inline-code{
  background:rgba(99,102,241,0.12);border:1px solid rgba(99,102,241,0.2);
  border-radius:5px;padding:2px 7px;font-size:0.88em;color:#c7d2fe;
}

/* ---- code tabs ---- */
.code-tabs{margin:16px 0 24px;}
.code-tab-bar{display:flex;gap:0;border-bottom:1px solid var(--border);margin-bottom:0;}
.code-tab-btn{
  padding:8px 18px;font-size:13px;font-weight:600;
  color:var(--text-muted);background:none;border:none;
  border-bottom:2px solid transparent;cursor:pointer;
  font-family:inherit;transition:all 0.15s;
}
.code-tab-btn.active{color:var(--accent);border-bottom-color:var(--accent);}
.code-tab-btn:hover{color:var(--text-dim);}
.code-tab-pane{display:none;}
.code-tab-pane.active{display:block;}

/* ---- endpoint cards ---- */
.endpoint{
  background:var(--bg-card);border:1px solid var(--border);
  border-radius:14px;margin:28px 0;overflow:hidden;
}
.endpoint-header{
  display:flex;align-items:center;gap:14px;
  padding:16px 22px;background:rgba(15,10,21,0.6);
  border-bottom:1px solid var(--border);flex-wrap:wrap;
}
.method-badge{
  display:inline-block;padding:3px 10px;border-radius:6px;
  font-size:12px;font-weight:700;font-family:monospace;
  text-transform:uppercase;letter-spacing:0.5px;
}
.method-get{background:rgba(16,185,129,0.15);color:#10b981;border:1px solid rgba(16,185,129,0.3);}
.method-post{background:rgba(99,102,241,0.15);color:#818cf8;border:1px solid rgba(99,102,241,0.3);}
.endpoint-path{font-family:monospace;font-size:16px;font-weight:700;color:#e2e8f0;}
.endpoint-summary{font-size:14px;color:var(--text-dim);flex:1;}
.tier-badge{
  display:inline-block;padding:2px 10px;border-radius:100px;
  font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:0.5px;
}
.tier-all{background:rgba(16,185,129,0.12);color:var(--success);}
.tier-pro{background:rgba(99,102,241,0.12);color:#818cf8;}
.endpoint-body{padding:22px;}
.endpoint-body p{font-size:15px;color:var(--text-dim);margin-bottom:14px;}
.endpoint-body h4{margin-top:20px;margin-bottom:10px;font-size:14px;
  text-transform:uppercase;letter-spacing:0.5px;color:var(--text-muted);font-weight:600;}

/* ---- param / field tables ---- */
table{width:100%;border-collapse:collapse;font-size:14px;margin:8px 0 20px;}
thead th{
  background:rgba(15,10,21,0.7);padding:10px 14px;text-align:left;
  font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:0.5px;
  color:var(--text-muted);border-bottom:1px solid var(--border);
}
tbody td{padding:10px 14px;border-bottom:1px solid var(--border);vertical-align:top;}
tbody tr:last-child td{border-bottom:none;}
.field-name{font-family:monospace;color:#c7d2fe;font-size:13.5px;}
.field-type{font-family:monospace;color:var(--text-muted);font-size:12px;}
.required-badge{
  display:inline-block;font-size:10px;font-weight:700;
  text-transform:uppercase;letter-spacing:0.5px;
  color:#ef4444;background:rgba(239,68,68,0.1);
  border:1px solid rgba(239,68,68,0.2);border-radius:4px;
  padding:1px 5px;margin-left:4px;
}

/* ---- response example ---- */
.response-ex{
  background:var(--bg-code);border:1px solid var(--border-light);
  border-radius:8px;padding:16px 20px;font-size:13px;
  line-height:1.6;overflow-x:auto;margin:12px 0 0;
}

/* ---- tool cards ---- */
.tool-card{
  background:var(--bg-card);border:1px solid var(--border);
  border-radius:14px;margin:20px 0;overflow:hidden;
}
.tool-card-header{
  display:flex;align-items:center;gap:14px;
  padding:14px 20px;background:rgba(15,10,21,0.5);
  border-bottom:1px solid var(--border);
}
.tool-name{font-family:monospace;font-size:15px;font-weight:700;color:#c7d2fe;}
.tool-card-body{padding:18px 20px;font-size:14px;color:var(--text-dim);}
.tool-card-body p{margin-bottom:10px;font-size:14px;}
.tool-card-body ul{margin-bottom:0;}

/* ---- tier table ---- */
.tier-table-wrap{overflow-x:auto;margin:16px 0 24px;}
.tier-table{width:100%;border-collapse:collapse;font-size:14px;}
.tier-table th{
  background:rgba(15,10,21,0.7);padding:12px 16px;text-align:left;
  font-size:12px;font-weight:700;text-transform:uppercase;letter-spacing:0.5px;
  color:var(--text-muted);border-bottom:1px solid var(--border);
}
.tier-table td{padding:12px 16px;border-bottom:1px solid var(--border);}
.tier-table tbody tr:last-child td{border-bottom:none;}
.tier-name{font-weight:700;color:#fff;}
.price-col{color:var(--accent-green);font-weight:700;}
.check{color:var(--success);font-weight:700;}
.cross{color:var(--danger);}

/* ---- changelog ---- */
.changelog-entry{
  background:var(--bg-card);border:1px solid var(--border);
  border-radius:12px;padding:24px 28px;margin:20px 0;
}
.changelog-version{
  display:flex;align-items:center;gap:14px;margin-bottom:14px;flex-wrap:wrap;
}
.version-badge{
  background:var(--grad);color:#fff;padding:4px 14px;
  border-radius:100px;font-size:13px;font-weight:700;
}
.version-date{font-size:14px;color:var(--text-muted);}
.version-status{
  font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:0.5px;
  padding:2px 10px;border-radius:100px;
  background:rgba(16,185,129,0.12);color:var(--success);
}

/* ---- footer ---- */
.docs-footer{
  border-top:1px solid var(--border);background:var(--bg-alt);
  padding:32px 24px;text-align:center;color:var(--text-muted);font-size:13px;
}
.docs-footer nav{margin-bottom:14px;}
.docs-footer nav a{color:var(--text-dim);margin:0 10px;font-size:14px;}
.docs-footer nav a:hover{color:#fff;}
.docs-footer .disclaimer{
  max-width:800px;margin:14px auto 0;font-size:11px;line-height:1.7;opacity:0.65;
}
"""

LEGAL_DISCLAIMER = (
    "TradeWave is a research platform. It is not a brokerage and does not "
    "execute trades. All data is based on historical analysis and is provided "
    "for informational and educational purposes only. Past performance does "
    "not guarantee future results."
)

NAV_LINKS = [
    ("Quickstart",       "quickstart.html"),
    ("Authentication",   "authentication.html"),
    ("API Reference",    "api-reference.html"),
    ("MCP Reference",    "mcp-reference.html"),
    ("Data Dictionary",  "data-dictionary.html"),
    ("Rate Limits",      "rate-limits.html"),
    ("Changelog",        "changelog.html"),
]

# One-line description per doc section, keyed by the same href as NAV_LINKS so the
# landing/hub index stays in sync with the nav (add a doc page to NAV_LINKS and give
# it a line here; the index picks it up automatically). Brand rule: no em-dashes.
NAV_DESCRIPTIONS = {
    "quickstart.html":      "Get a key and make your first call in under 5 minutes.",
    "authentication.html":  "Bearer API keys for REST, plus MCP sign-in or BYOK.",
    "api-reference.html":   "Every REST endpoint, with full parameters and response schemas.",
    "mcp-reference.html":   "All 17 MCP tools and how to connect ChatGPT, Claude, or Cursor.",
    "data-dictionary.html": "Plain-English definitions of every field and all live markets.",
    "rate-limits.html":     "Per-tier limits, rate-limit headers, and the error response shape.",
    "changelog.html":       "Version history and the API stability contract.",
}


def sidebar_html(active: str) -> str:
    links = "\n".join(
        f'<a href="{href}" {"class=\"active\"" if href == active else ""}>{label}</a>'
        for label, href in NAV_LINKS
    )
    api_host_label = API_BASE.replace("https://", "").replace("http://", "")
    return f"""
<nav class="docs-sidebar" aria-label="Docs navigation">
  <h2>Developer Docs</h2>
  {links}
  <hr class="sidebar-divider">
  <h2>Try &amp; build</h2>
  <a href="{portal_urls.PLAYGROUND_URL}">API Playground</a>
  <a href="{portal_urls.LEARN_HOME_URL}">Learning track</a>
  <a href="{portal_urls.MCP_SETUP_URL}">MCP setup</a>
  <hr class="sidebar-divider">
  <h2>API</h2>
  <a href="{API_BASE}">{api_host_label}</a>
  <a href="openapi.yaml">OpenAPI spec (YAML)</a>
  <a href="tradewave.postman_collection.json">Postman collection</a>
</nav>"""


def footer_html() -> str:
    developer_links = "\n".join(
        f'    <a href="{url}">{label}</a>'
        for label, url in portal_urls.DEVELOPER_FOOTER_LINKS
    )
    return f"""
<footer class="docs-footer">
  <nav>
{developer_links}
    <a href="{portal_urls.API_PRICING_URL}">API Pricing</a>
    <a href="{portal_urls.nav('/')}">Home</a>
    <a href="{portal_urls.nav('/app/')}">Wave Viewer</a>
    <a href="{portal_urls.nav('/contact.html')}">Contact</a>
    <a href="{portal_urls.nav('/privacy.html')}">Privacy</a>
    <a href="{portal_urls.dev('api-terms.html')}">API Terms</a>
    <a href="{portal_urls.nav('/disclaimer.html')}">Disclaimer</a>
  </nav>
      <p>&copy; {YEAR} <a href="https://taradataresearch.com/" target="_blank" rel="noopener noreferrer" style="color:inherit;text-decoration:underline;text-underline-offset:2px">Tara Data Research LLC</a>. All rights reserved.</p>
  <p class="disclaimer">{LEGAL_DISCLAIMER}</p>
</footer>"""


def page(title: str, description: str, active_href: str, hero_title: str,
         hero_sub: str, body: str, extra_head: str = "") -> str:
    header = load_header()
    sb = sidebar_html(active_href)
    ft = footer_html()
    # Canonical URL: real doc pages use their own filename; the landing index canonicalises
    # to the docs/ directory root (its served URL), and anything else falls back to quickstart.
    if active_href == "index.html":
        canonical = portal_urls.DOCS_HOME_URL
    elif active_href.endswith(".html"):
        canonical = portal_urls.DOCS_URL + "/" + active_href
    else:
        canonical = portal_urls.DOCS_URL + "/quickstart.html"
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{title} - TradeWave Developer Docs</title>
  <meta name="description" content="{description}">
  <meta name="robots" content="index, follow">
  {portal_seo.head_tags(canonical, title, description)}
  <link rel="icon" type="image/png" href="/favicon.png">
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap">
  <style>{PAGE_CSS}</style>
  {extra_head}
</head>
<body>
{header}
<div class="docs-hero">
  <h1>{hero_title}</h1>
  <p>{hero_sub}</p>
</div>
<div class="docs-wrap">
  {sb}
  <main class="docs-main" id="main-content">
{body}
  </main>
</div>
{ft}
<script>
// Simple code-tab switcher
document.addEventListener('DOMContentLoaded', function() {{
  document.querySelectorAll('.code-tabs').forEach(function(tabs) {{
    var btns = tabs.querySelectorAll('.code-tab-btn');
    var panes = tabs.querySelectorAll('.code-tab-pane');
    btns.forEach(function(btn, i) {{
      btn.addEventListener('click', function() {{
        btns.forEach(function(b) {{ b.classList.remove('active'); }});
        panes.forEach(function(p) {{ p.classList.remove('active'); }});
        btn.classList.add('active');
        panes[i].classList.add('active');
      }});
    }});
  }});
}});
</script>
</body>
</html>"""


# ---------------------------------------------------------------------------
# 1. Quickstart
# ---------------------------------------------------------------------------

def build_quickstart() -> str:
    # The public demo token is a CONSTANT, identical on every environment, and is NOT a
    # secret - it is the whole point of "try before signup". It is scoped server-side to
    # the S&P 500 (market=2) and the 5 tickers AAPL, MSFT, NVDA, AMZN and TSLA; any other
    # symbol or market returns 403, and symbol enumeration is blocked. UNIQUELY, the demo
    # token (and only the demo token) is also accepted in the query string as
    # ?api_key=tw_demo_explore, which lets these docs ship CLICKABLE browser links. Real
    # tw_live_ keys must always travel in the Authorization header. The api_key= query link
    # uses the templated public host so it renders the right host per environment.
    DEMO = "tw_demo_explore"
    demo_scan_link = f"{API_BASE}/scan?markets=2&amp;limit=5&amp;api_key={DEMO}"
    demo_analyze_link = f"{API_BASE}/analyze/AAPL?market=2&amp;api_key={DEMO}"

    body = f"""
<h1>Quickstart</h1>
<p>Make a real, authenticated call to the TradeWave API in the next 30 seconds - no signup, no key, no credit card. A public demo token is built into the examples below. Run one, see live detected seasonal patterns come back, then grab a free key to unlock every symbol and market.</p>

<div class="callout">
  <p><strong>Public demo token: <code class="inline-code">{DEMO}</code></strong> - paste it as-is. It is a constant, not a secret. It is limited to the S&amp;P 500 (<code class="inline-code">market=2</code>) and the 5 tickers <strong>AAPL, MSFT, NVDA, AMZN, TSLA</strong>. A free key (below) unlocks any symbol and any market.</p>
</div>

<h2>1. Try it now - no signup</h2>

<p>The base URL for every call is <code class="inline-code">{API_BASE}</code>. Pass the token in the
<code class="inline-code">Authorization</code> header. Check what the demo token can see with
<code class="inline-code">/me</code>:</p>

<div class="code-tabs">
  <div class="code-tab-bar">
    <button class="code-tab-btn active">curl</button>
    <button class="code-tab-btn">Python</button>
  </div>
  <div class="code-tab-pane active">
<pre><code>curl {API_BASE}/me \\
  -H "Authorization: Bearer {DEMO}"</code></pre>
  </div>
  <div class="code-tab-pane">
<pre><code>import urllib.request, json

req = urllib.request.Request(
    "{API_BASE}/me",
    headers={{
        "Authorization": "Bearer {DEMO}",
        "Accept": "application/json",
        "User-Agent": "TradeWave-Python-Quickstart/1.0",
    }},
)
with urllib.request.urlopen(req) as r:
    me = json.loads(r.read())

print(me["tier_name"], "- markets:",
      [m["name"] for m in me["markets_in_scope"]])</code></pre>
  </div>
</div>

<p>Real response:</p>
<pre class="response-ex"><code>{{
  "tier": "demo",
  "tier_name": "Demo",
  "markets_in_scope": [
    {{ "id": "2", "name": "S&P 500 STOCKS", "ml_eligible": true }}
  ],
  "opp_limit": 5,
  "rate": {{ "per_minute": 30, "per_day": 1000 }},
  "upgrade_url": "{portal_urls.nav('account/api')}"
}}</code></pre>

<div class="callout green">
  <p><strong>Or just click this link.</strong> The demo token is the only token accepted in the
  URL (real <code class="inline-code">tw_live_</code> keys stay in the header), so you can open a live
  call right in your browser:</p>
  <p style="margin-top:10px;"><a href="{demo_scan_link}" target="_blank" rel="noopener">{API_BASE}/scan?markets=2&amp;limit=5&amp;api_key={DEMO}</a></p>
</div>

<h2>2. Scan the top seasonal patterns</h2>

<p><code class="inline-code">/scan</code> ranks the strongest current setups for a market.
With the demo token, <code class="inline-code">/scan</code> is scoped to the 5 demo tickers
(<strong>AAPL, MSFT, NVDA, AMZN, TSLA</strong>) - a free key scans the full market:</p>

<div class="code-tabs">
  <div class="code-tab-bar">
    <button class="code-tab-btn active">curl</button>
    <button class="code-tab-btn">Python</button>
    <button class="code-tab-btn">JavaScript</button>
  </div>
  <div class="code-tab-pane active">
<pre><code>curl "{API_BASE}/scan?markets=2&amp;limit=5" \\
  -H "Authorization: Bearer {DEMO}"</code></pre>
  </div>
  <div class="code-tab-pane">
<pre><code>import urllib.request, json

req = urllib.request.Request(
    "{API_BASE}/scan?markets=2&limit=5",
    headers={{
        "Authorization": "Bearer {DEMO}",
        "Accept": "application/json",
        "User-Agent": "TradeWave-Python-Quickstart/1.0",
    }},
)
with urllib.request.urlopen(req) as r:
    data = json.loads(r.read())

for o in data["opportunities"]:
    print(o["rank"], o["symbol"], o["direction"],
          "edge", o["edge_score"], "-", o["headline"])</code></pre>
  </div>
  <div class="code-tab-pane">
<pre><code>const res = await fetch(
  "{API_BASE}/scan?markets=2&limit=5",
  {{ headers: {{ Authorization: "Bearer {DEMO}" }} }}
);
const {{ opportunities }} = await res.json();
opportunities.forEach(o =>
  console.log(o.rank, o.symbol, o.direction, "edge", o.edge_score)
);</code></pre>
  </div>
</div>

<p>Real response (top setup shown; arrays trimmed for the docs):</p>
<pre class="response-ex"><code>{{
  "count": 3,
  "evaluated_count": 3,
  "rank_by": "sharpe",
  "markets_scanned": ["2"],
  "opportunities": [
    {{
      "rank": 1,
      "symbol": "NVDA",
      "market": {{ "id": "2", "name": "S&P 500 STOCKS" }},
      "direction": "long",
      "bias": "bullish",
      "edge_score": 70,
      "edge_basis": "win_rate 0.90 x sharpe 1.0 x 10y history",
      "headline": "NVDA long - enter ~Jul 17, hold 213d. Won 9/10 years, avg +40.8%, Sharpe 1.0.",
      "setup": {{
        "entry_date": "2026-07-17",
        "entry_window": "2026-07-14 to 2026-07-20",
        "exit_date": "2027-02-15",
        "hold_days": 213
      }},
      "stats": {{
        "historical_win_rate": 0.9, "avg_return_pct": 40.84,
        "median_return_pct": 45.89, "sharpe_ratio": 0.98, "years": "10"
      }},
      "ml": null,
      "next_step": {{
        "order_ticket": {{ "side": "BUY", "symbol": "NVDA", "type": "MARKET",
                           "time_in_force": "DAY", "suggested_exit_date": "2027-02-15" }}
      }},
      "receipts": {{ "...": "per-year wins/losses, best/worst year, seasonal curve summary" }}
    }}
  ]
}}</code></pre>

<div class="callout yellow">
  <p>The demo token's <code class="inline-code">/scan</code> is scoped to the 5 demo tickers
  (AAPL, MSFT, NVDA, AMZN, TSLA), so <code class="inline-code">evaluated_count</code> above is
  small on purpose. <strong>A free key unlocks the full market scan</strong> - every symbol in
  every market your plan covers, not just the 5 demo tickers.</p>
</div>

<h2>3. Deep-dive one symbol</h2>

<p><code class="inline-code">/analyze/&lt;symbol&gt;</code> returns the full Pattern Card for one ticker -
the best current setup plus its full per-year history and a few alternative windows. With the
demo token, use one of the 5 allowlisted tickers:</p>

<div class="code-tabs">
  <div class="code-tab-bar">
    <button class="code-tab-btn active">curl</button>
    <button class="code-tab-btn">Python</button>
  </div>
  <div class="code-tab-pane active">
<pre><code>curl "{API_BASE}/analyze/AAPL?market=2" \\
  -H "Authorization: Bearer {DEMO}"</code></pre>
  </div>
  <div class="code-tab-pane">
<pre><code>import urllib.request, json

req = urllib.request.Request(
    "{API_BASE}/analyze/AAPL?market=2",
    headers={{
        "Authorization": "Bearer {DEMO}",
        "Accept": "application/json",
        "User-Agent": "TradeWave-Python-Quickstart/1.0",
    }},
)
with urllib.request.urlopen(req) as r:
    data = json.loads(r.read())

card = data["card"]
print(card["headline"])
print("edge", card["edge_score"], "win rate",
      card["stats"]["historical_win_rate"])</code></pre>
  </div>
</div>

<p>Or open it in the browser: <a href="{demo_analyze_link}" target="_blank" rel="noopener">{API_BASE}/analyze/AAPL?market=2&amp;api_key={DEMO}</a></p>

<p>Real response (the card, trimmed):</p>
<pre class="response-ex"><code>{{
  "as_of": "2026-06-19",
  "card": {{
    "symbol": "AAPL",
    "market": {{ "id": "2", "name": "S&P 500 STOCKS" }},
    "direction": "long",
    "bias": "bullish",
    "edge_score": 97,
    "headline": "AAPL long - enter ~Jun 25, hold 24d. Won 10/10 years, avg +6.0%, Sharpe 3.4.",
    "setup": {{
      "entry_date": "2026-06-25",
      "entry_window": "2026-06-22 to 2026-06-28",
      "exit_date": "2026-07-19",
      "hold_days": 24
    }},
    "stats": {{
      "historical_win_rate": 1.0, "avg_return_pct": 6.05,
      "median_return_pct": 6.01, "sharpe_ratio": 3.42, "years": "10"
    }},
    "ml": null,
    "verdict": "Strong, consistent seasonal long.",
    "receipts": {{ "wins": 10, "losses": 0, "per_year": [ "...10 years..." ] }}
  }},
  "other_setups": [
    {{ "entry_date": "2026-06-24", "hold_days": 28, "avg_return_pct": 6.5, "sharpe_ratio": 2.95 }}
  ]
}}</code></pre>

<h2>4. Get your own key (free)</h2>

<div class="callout green">
  <p><strong>The free tier is real.</strong> Create an account and get one API key instantly -
  no credit card. It returns the same live detected seasonal patterns as the demo, but across <strong>any
  symbol and any supported market</strong>, not just the 5 demo tickers.</p>
</div>

<ol>
  <li>Open the API console at <a href="{portal_urls.signup_url('/account/api/keys')}">{portal_urls.MAIN_HOST}/account/api</a> and sign in (or create a free account).</li>
  <li>Click <strong>Create Key</strong>. Copy it immediately - the secret is shown only once.</li>
  <li>Keys look like <code class="inline-code">tw_live_abc123...</code>. Keep them secret and send them in the <code class="inline-code">Authorization</code> header, never in the URL.</li>
</ol>

<h2>5. Use your key</h2>

<p>Same calls, now with your own key and any symbol or market you like:</p>

<div class="code-tabs">
  <div class="code-tab-bar">
    <button class="code-tab-btn active">curl</button>
    <button class="code-tab-btn">Python</button>
    <button class="code-tab-btn">JavaScript</button>
  </div>
  <div class="code-tab-pane active">
<pre><code># your key, your symbol, any market
curl "{API_BASE}/analyze/AAPL?market=2" \\
  -H "Authorization: Bearer &lt;your-api-key&gt;"</code></pre>
  </div>
  <div class="code-tab-pane">
<pre><code>import urllib.request, json

KEY = "&lt;your-api-key&gt;"  # tw_live_...
req = urllib.request.Request(
    "{API_BASE}/scan?markets=2&limit=5",
    headers={{
        "Authorization": f"Bearer {{KEY}}",
        "Accept": "application/json",
        "User-Agent": "TradeWave-Python-Quickstart/1.0",
    }},
)
with urllib.request.urlopen(req) as r:
    data = json.loads(r.read())

for o in data["opportunities"]:
    print(o["rank"], o["symbol"], o["edge_score"])</code></pre>
  </div>
  <div class="code-tab-pane">
<pre><code>const KEY = "&lt;your-api-key&gt;";  // tw_live_...

const res = await fetch(
  "{API_BASE}/scan?markets=2&limit=5",
  {{ headers: {{ Authorization: `Bearer ${{KEY}}` }} }}
);
const {{ opportunities }} = await res.json();
opportunities.forEach(o => console.log(o.rank, o.symbol, o.edge_score));</code></pre>
  </div>
</div>

<h2>Next steps</h2>
<ul>
  <li><a href="api-reference.html">API Reference</a> - every endpoint with full parameters and response schemas.</li>
  <li><a href="{portal_urls.PLAYGROUND_URL}">Playground</a> - run live calls against your key right in the browser.</li>
  <li><a href="{portal_urls.MCP_SETUP_URL}">MCP setup</a> - connect TradeWave to ChatGPT, Claude, or Cursor.</li>
  <li><a href="authentication.html">Authentication</a> - key creation, rotation, and MCP sign-in or BYOK.</li>
  <li><a href="data-dictionary.html">Data Dictionary</a> - plain-English definitions of every field.</li>
</ul>
"""
    return page(
        title="Quickstart",
        description="Make a real TradeWave API call in 30 seconds with the public demo token - no signup - then get a free key.",
        active_href="quickstart.html",
        hero_title="Quickstart",
        hero_sub="Make a real API call in 30 seconds - no signup. A public demo token is built in.",
        body=body,
    )


# ---------------------------------------------------------------------------
# 2. Authentication
# ---------------------------------------------------------------------------

def build_authentication() -> str:
    # Key limits by tier - read directly from tiers.py (same pattern as build_rate_limits)
    # so this table can never drift from the real max_keys entitlements.
    key_limit_rows = "\n".join(
        f"<tr><td class='tier-name'>{t['name']}</td><td>{t['max_keys']}</td></tr>"
        for t in API_TIERS.values()
    )

    body = f"""
<h1>Authentication</h1>
<p>All requests to the TradeWave API must be authenticated with an API key.</p>

<h2>Bearer token scheme</h2>
<p>Pass your key in the <code class="inline-code">Authorization</code> header on every request:</p>
<pre><code>Authorization: Bearer &lt;your-api-key&gt;</code></pre>

<p>There is no session, no cookie, and no OAuth flow for the REST API. Every request is independently authenticated against the key's HMAC hash stored in the database. The key itself is never stored in plaintext.</p>

<div class="callout yellow">
  <p><strong>Keep keys secret.</strong> Do not embed them in client-side JavaScript, commit them to source control, or pass them in URL query parameters. Use environment variables or a secrets manager.</p>
</div>

<h2>Key management in the console</h2>
<ol>
  <li>Go to <a href="{portal_urls.signup_url('/account/api/keys')}">Account &rarr; API Keys</a> in the dashboard.</li>
  <li><strong>Create</strong> - generates a new key. Copy it immediately; it is displayed only at creation time.</li>
  <li><strong>Rotate</strong> - revokes the old key and issues a new key and id in its place. Useful when you suspect a key has been exposed.</li>
  <li><strong>Revoke</strong> - permanently deletes a key. Requests using it will get <code class="inline-code">401</code>.</li>
</ol>

<h3>Key limits by tier</h3>
<div class="tier-table-wrap">
<table class="tier-table">
  <thead>
    <tr>
      <th>Tier</th>
      <th>Max keys</th>
    </tr>
  </thead>
  <tbody>
    {key_limit_rows}
  </tbody>
</table>
</div>
<p>More keys do not multiply your quota - limits are enforced per account, and every key under an account shares the same limits.</p>

<h2>MCP authentication: sign in or bring your own key</h2>
<p>TradeWave's MCP is a hosted HTTP server at <code class="inline-code">{MCP_URL}</code>. It accepts two credentials:</p>
<ul>
  <li><strong>Consumer connections (ChatGPT, Claude.ai, Claude Desktop) - OAuth.</strong> Paste the server URL into the app's connector settings, click Connect, and sign in with your TradeWave account. No API key is involved; your plan follows the account you sign in with.</li>
  <li><strong>Bring-your-own-key clients - BYOK.</strong> The MCP server accepts the same API keys as the REST API; there is no separate credential system. A client that needs a local stdio bridge can use the <code class="inline-code">mcp-remote</code> npx shim and pass the key in the <code class="inline-code">Authorization</code> header.</li>
</ul>

<pre><code># Dev tool (Claude Desktop / Cursor): bridge with the mcp-remote shim
npx -y mcp-remote {MCP_URL} \\
  --header "Authorization: Bearer tw_live_abc123..."</code></pre>

<p>Tier and entitlements (market scope, ML access, rate limits) are read directly from the signed-in account or the key - no additional configuration is needed. See <a href="mcp-reference.html">MCP Reference</a> for full connection instructions.</p>

<h2>Error responses</h2>
<p>Authentication errors return standard HTTP status codes:</p>

<div class="tier-table-wrap">
<table class="tier-table">
  <thead>
    <tr><th>Status</th><th>Code</th><th>Meaning</th></tr>
  </thead>
  <tbody>
    <tr><td>401</td><td><code class="inline-code">unauthorized</code></td><td>Missing or invalid key</td></tr>
    <tr><td>403</td><td><code class="inline-code">forbidden</code></td><td>Key is valid but the resource requires a higher tier</td></tr>
  </tbody>
</table>
</div>

<p>Error body shape:</p>
<pre><code>{{
  "error": {{
    "code":    "unauthorized",
    "message": "invalid or missing API key"
  }}
}}</code></pre>
"""
    return page(
        title="Authentication",
        description="How TradeWave authentication works - Bearer API keys for REST, and MCP via TradeWave-account sign-in (ChatGPT, Claude.ai) or BYOK (dev tools).",
        active_href="authentication.html",
        hero_title="Authentication",
        hero_sub="Bearer tokens, key management, and MCP sign-in or BYOK.",
        body=body,
    )


# ---------------------------------------------------------------------------
# 3. API Reference (generated from openapi.yaml)
# ---------------------------------------------------------------------------

def _param_rows(params: list, spec: dict) -> str:
    """Render a parameter list as table rows, resolving $ref if needed."""
    rows = []
    for p in params:
        if "$ref" in p:
            # $ref like "#/components/parameters/MarketId" - walk from spec root
            ref_path = p["$ref"].lstrip("#/").split("/")
            obj = spec
            for seg in ref_path:
                obj = obj[seg]
            p = obj
        name = p.get("name", "")
        location = p.get("in", "")
        required = p.get("required", False)
        schema = p.get("schema", {})
        ptype = schema.get("type", "string")
        if "enum" in schema:
            ptype += " (" + " | ".join(f'"{v}"' for v in schema["enum"]) + ")"
        if "default" in schema:
            ptype += f", default {schema['default']}"
        description = p.get("description", "")
        req_badge = '<span class="required-badge">required</span>' if required else ""
        rows.append(
            f"<tr>"
            f"<td><span class='field-name'>{name}</span>{req_badge}</td>"
            f"<td><span class='field-type'>{location}</span></td>"
            f"<td><span class='field-type'>{ptype}</span></td>"
            f"<td>{description}</td>"
            f"</tr>"
        )
    return "\n".join(rows)


def _schema_rows(schema_ref: str, spec: dict, depth: int = 0) -> str:
    """Render schema properties as table rows (1 level deep)."""
    if not schema_ref:
        return ""
    components = spec.get("components", {}).get("schemas", {})
    # Resolve $ref
    if isinstance(schema_ref, str) and schema_ref.startswith("#/components/schemas/"):
        name = schema_ref.split("/")[-1]
        schema = components.get(name, {})
    elif isinstance(schema_ref, dict):
        schema = schema_ref
    else:
        return ""

    props = schema.get("properties", {})
    if not props:
        return ""

    rows = []
    for field, fdef in props.items():
        ftype = fdef.get("type", "")
        if "$ref" in fdef:
            ref_name = fdef["$ref"].split("/")[-1]
            ftype = f"object ({ref_name})"
        if "enum" in fdef:
            ftype += " (" + " | ".join(f'"{v}"' for v in fdef["enum"]) + ")"
        desc = fdef.get("description", "")
        rows.append(
            f"<tr>"
            f"<td><span class='field-name'>{field}</span></td>"
            f"<td><span class='field-type'>{ftype}</span></td>"
            f"<td>{desc}</td>"
            f"</tr>"
        )
    return "\n".join(rows)


METHOD_COLORS = {"get": "method-get", "post": "method-post"}


EXAMPLE_RESPONSES: dict[str, str] = {
    "GET /markets": """{
  "markets": [
    {"id": "0",  "name": "DOW 30 STOCKS",      "ml_eligible": true,  "in_scope": true},
    {"id": "2",  "name": "S&P 500 STOCKS",     "ml_eligible": true,  "in_scope": true},
    {"id": "16", "name": "CRYPTO CURRENCIES",   "ml_eligible": false, "in_scope": true}
  ]
}""",
    "GET /markets/{market_id}/symbols": """{
  "symbols": [
    {"symbol": "AAPL", "name": "Apple Inc"},
    {"symbol": "MSFT", "name": "Microsoft Corp"}
  ]
}""",
    "GET /opportunities": """{
  "entry_date": "2026-05-31",
  "window_supported": false,
  "evaluated_count": 50,
  "enrichment_capped": true,
  "opportunities": [
    {
      "symbol": "DOV",    "market": "2",
      "direction": "long","entry_date": "2026-06-01",
      "days_out": 246,    "sharpe_ratio": 3.31,
      "avg_profit_pct": 18.49, "median_profit_pct": 18.4,
      "win_rate": 1.0,    "years": "10",
      "ml": null
    },
    {
      "symbol": "NDSN",   "market": "2",
      "direction": "long","entry_date": "2026-05-31",
      "days_out": 82,     "sharpe_ratio": 2.66,
      "avg_profit_pct": 5.68, "median_profit_pct": 6.04,
      "win_rate": 1.0,    "years": "10",
      "ml": {"ml_score": 29.0, "win_prob": 0.6665,
             "pred_return": 2.2999, "pred_mfe": 8.5967}
    }
  ]
}""",
    "GET /opportunities/{symbol}": """{
  "opportunities": [
    {
      "symbol": "AAPL",  "market": "2",
      "direction": "long","entry_date": "2026-06-01",
      "days_out": 22,     "sharpe_ratio": 1.84,
      "avg_profit_pct":  3.12, "median_profit_pct": 2.88,
      "win_rate": 0.78,  "years": "10",
      "ml": null
    }
  ]
}""",
    "GET /patterns/{market_id}/{symbol}": """{
  "disclaimer": "Educational seasonal pattern + ML research, not personalized investment advice and not a recommendation to buy or sell. Past performance is not indicative of future results.",
  "market": "2",
  "symbol": "AAPL",
  "win_rate": 0.8,
  "stats": {
    "trade_direction": "long",
    "percent_profitable": "80%",
    "num_winners": "8", "num_losers": "2",
    "avg_profit": "10.66%", "avg_loss": "-4.99%",
    "median_profit": "9.05%",
    "sharpe_ratio": "0.85", "sharpe_ratio_mfe": "1.56",
    "annualized_return": "7.22%", "cumulative_return": "100%",
    "std_dev": "8.5%", "return_1m": "10.49%", "avg_profit_all": "8%",
    "trend_long": 79, "trend_long_prev": 65,
    "trend_short": 0, "trend_short_prev": 5
  }
}""",
    "GET /seasonal-chart": """{
  "symbol": "AAPL",  "market": "2",
  "direction": "long","entry_date": "2026-06-01",
  "days_out": 22,    "years": "10",
  "seasonal_curve": [
    {"date": "2026-06-01", "index": 41.2},
    {"date": "2026-06-02", "index": 42.8},
    {"date": "2026-06-23", "index": 58.6}
  ],
  "stats": {"avg_profit_pct": 3.12, "win_rate": 0.78},
  "win_rate": 0.78, "years": "10"
}""",
    "POST /score": """{
  "granted": 1,
  "ml_remaining_today": null,
  "scores": [
    {
      "symbol": "AAPL",
      "date": "2026-06-01",
      "direction": "long",
      "days_out": 20,
      "ml_score": 95.1,
      "win_prob": 0.8452,
      "pred_return": 4.0913,
      "pred_mfe": 7.4427
    }
  ]
}""",
    "GET /scan": """{
  "generated_at": "2026-05-31T18:30:13",
  "window": "now",
  "rank_by": "sharpe",
  "count": 3,
  "evaluated_count": 334,
  "enrichment_capped": true,
  "ml_remaining_today": null,
  "opportunities": [
    {
      "rank": 1,
      "symbol": "DOV",
      "market": {"id": "2", "name": "S&P 500 STOCKS"},
      "direction": "long",
      "bias": "bullish",
      "setup": {"entry_date": "2026-06-01",
                "entry_window": "2026-05-29 to 2026-06-04",
                "hold_days": 246, "exit_date": "2027-02-02"},
      "edge_score": 97,
      "edge_basis": "win_rate 1.00 x sharpe 3.3 x 10y history",
      "stats": {"historical_win_rate": 1.0, "sharpe_ratio": 3.31,
                "avg_return_pct": 18.49, "median_return_pct": 18.4, "years": "10"},
      "ml": null,
      "receipts": {
        "years_tested": 10, "wins": 10, "losses": 0,
        "historical_win_rate": 1.0, "avg_return_pct": 18.49, "median_return_pct": 18.4,
        "best_year": {"year": "2019", "return_pct": 25.8},
        "worst_year": {"year": "2024", "return_pct": 12.17},
        "per_year": [{"year": "2025", "return_pct": 18.41, "result": "win"}],
        "curve_summary": {"shape": "strengthens through the hold; seasonal index rising",
                          "trend": "rising", "change_pts": 8.4,
                          "peak_day": 240, "trough_day": 0},
        "source": "TradeWave seasonal model, 10y lookback", "as_of": "2026-05-31"
      },
      "next_step": {
        "headline": "To act on this, here is a ready-to-place ticket:",
        "order_ticket": {"side": "BUY", "symbol": "DOV", "type": "MARKET",
                         "time_in_force": "DAY", "suggested_entry_date": "2026-06-01",
                         "suggested_exit_date": "2027-02-02",
                         "note": "Seasonal hold ~246 calendar days. Size to your own risk."},
        "copy_text": "BUY DOV market, day order; plan exit ~2027-02-02 (246d seasonal hold).",
        "set_reminder": {"type": "seasonal_entry", "fire_on": "2026-05-31",
                         "message": "DOV seasonal window opens tomorrow."},
        "framing": "TradeWave gives the edge and the timing; you place the trade at your own broker."
      },
      "headline": "DOV long - enter ~Jun 1, hold 246d. Won 10/10 years, avg +18.5%, Sharpe 3.3.",
      "verdict": "Strong, consistent seasonal long.",
      "disclaimer": "Educational seasonal pattern + ML research, not personalized investment advice and not a recommendation to buy or sell. Past performance is not indicative of future results.",
      "tier_notes": "ML score shown."
    }
  ]
}""",
    "GET /analyze/{symbol}": """{
  "card": {
    "rank": 1,
    "symbol": "AAPL",
    "market": {"id": "2", "name": "S&P 500 STOCKS"},
    "direction": "long",
    "bias": "bullish",
    "setup": {"entry_date": "2026-06-25", "entry_window": "2026-06-22 to 2026-06-28",
              "hold_days": 24, "exit_date": "2026-07-19"},
    "edge_score": 91,
    "edge_basis": "win_rate 1.00 x sharpe 3.4 x ml_win_prob 0.71 x 10y history",
    "stats": {"historical_win_rate": 1.0, "sharpe_ratio": 3.42,
              "avg_return_pct": 6.05, "median_return_pct": 6.01, "years": "10"},
    "ml": {"ml_score": 59.5, "ml_win_prob": 0.7087,
           "pred_return_pct": 1.3736, "pred_mfe_pct": 5.8771},
    "receipts": {
      "years_tested": 10, "wins": 10, "losses": 0,
      "historical_win_rate": 1.0, "avg_return_pct": 6.05, "median_return_pct": 6.01,
      "best_year": {"year": "2016", "return_pct": 8.51},
      "worst_year": {"year": "2017", "return_pct": 3.57},
      "per_year": [{"year": "2025", "return_pct": 5.42, "result": "win"}],
      "curve_summary": {"shape": "strengthens into the exit; seasonal index rising +13 pts over the hold",
                        "trend": "rising", "change_pts": 13.1,
                        "peak_day": 20, "trough_day": 0},
      "source": "TradeWave seasonal model, 10y lookback", "as_of": "2026-05-31"
    },
    "next_step": {
      "headline": "To act on this, here is a ready-to-place ticket:",
      "order_ticket": {"side": "BUY", "symbol": "AAPL", "type": "MARKET",
                       "time_in_force": "DAY", "suggested_entry_date": "2026-06-25",
                       "suggested_exit_date": "2026-07-19",
                       "note": "Seasonal hold ~24 calendar days. Size to your own risk."},
      "copy_text": "BUY AAPL market, day order; plan exit ~2026-07-19 (24d seasonal hold).",
      "set_reminder": {"type": "seasonal_entry", "fire_on": "2026-06-24",
                       "message": "AAPL seasonal window opens tomorrow."},
      "framing": "TradeWave gives the edge and the timing; you place the trade at your own broker."
    },
    "headline": "AAPL long - enter ~Jun 25, hold 24d. Won 10/10 years, avg +6.0%, Sharpe 3.4.",
    "verdict": "Strong, consistent seasonal long. Seasonal shape: builds through the window (peak ~day 363), rises overall.",
    "disclaimer": "Educational seasonal pattern + ML research, not personalized investment advice and not a recommendation to buy or sell. Past performance is not indicative of future results.",
    "tier_notes": "ML score shown."
  },
  "other_setups": [
    {"symbol": "AAPL", "direction": "long", "entry_date": "2026-06-24",
     "hold_days": 28, "historical_win_rate": 1.0, "sharpe_ratio": 2.95,
     "avg_return_pct": 6.5, "median_return_pct": 6.34, "years": "10"}
  ],
  "as_of": "2026-05-31"
}""",
    "GET /daily-pick": """{
  "card": {
    "rank": 1,
    "symbol": "NVDA",
    "market": {"id": "2", "name": "S&P 500 STOCKS"},
    "direction": "long",
    "bias": "bullish",
    "setup": {"entry_date": "2026-05-08", "entry_window": "2026-05-05 to 2026-05-11",
              "hold_days": 30, "exit_date": "2026-06-07"},
    "edge_score": 85,
    "edge_basis": "win_rate 0.82 x sharpe 2.8 x ml_win_prob 0.85 x 11y history",
    "stats": {"historical_win_rate": 0.82, "sharpe_ratio": 2.84,
              "avg_return_pct": 23.79, "median_return_pct": 23.51, "years": "10"},
    "ml": {"ml_score": 95.6, "ml_win_prob": 0.8452,
           "pred_return_pct": 6.8239, "pred_mfe_pct": 14.4871},
    "receipts": {
      "years_tested": 11, "wins": 9, "losses": 2,
      "historical_win_rate": 0.82, "avg_return_pct": 23.79, "median_return_pct": 23.51,
      "best_year": {"year": "2017", "return_pct": 45.25},
      "worst_year": {"year": "2019", "return_pct": -16.24},
      "per_year": [{"year": "2019", "return_pct": -16.24, "result": "loss"}],
      "curve_summary": {"shape": "builds through the window (peak ~day 364), rises overall",
                        "peak_day": 364, "trough_day": 0},
      "source": "TradeWave seasonal model, 10y lookback", "as_of": "2026-05-31",
      "live_track_record": {"count": 10, "win_count": 7, "win_rate": 0.7,
                            "avg_return_pct": 6.69,
                            "note": "Live forward-tested record of past daily picks (made in advance, scored later)."}
    },
    "next_step": {
      "headline": "To act on this, here is a ready-to-place ticket:",
      "order_ticket": {"side": "BUY", "symbol": "NVDA", "type": "MARKET",
                       "time_in_force": "DAY", "suggested_entry_date": "2026-05-08",
                       "suggested_exit_date": "2026-06-07",
                       "note": "Seasonal hold ~30 calendar days. Size to your own risk."},
      "copy_text": "BUY NVDA market, day order; plan exit ~2026-06-07 (30d seasonal hold).",
      "set_reminder": {"type": "seasonal_entry", "fire_on": "2026-05-07",
                       "message": "NVDA seasonal window opens tomorrow."},
      "framing": "TradeWave gives the edge and the timing; you place the trade at your own broker."
    },
    "headline": "NVDA long - enter ~May 8, hold 30d. Won 9/11 years, avg +23.8%, Sharpe 2.8.",
    "verdict": "Strong, consistent seasonal long. Seasonal shape: builds through the window (peak ~day 364), rises overall.",
    "disclaimer": "Educational seasonal pattern + ML research, not personalized investment advice and not a recommendation to buy or sell. Past performance is not indicative of future results.",
    "tier_notes": "ML score shown."
  },
  "featured_date": "2026-05-08",
  "track_record": {"count": 10, "win_count": 7, "win_rate": 0.7,
                   "avg_return_pct": 6.69,
                   "note": "Live forward-tested record of past daily picks (made in advance, scored later)."},
  "as_of": "2026-05-31"
}""",
    "GET /daily-pick/track-record": """{
  "summary": {
    "count": 312, "win_count": 249,
    "win_rate": 0.798, "avg_return_pct": 3.1
  },
  "picks": [
    {"symbol": "NVDA", "featured_date": "2026-05-27",
     "return_pct": null, "result": "open"},
    {"symbol": "AAPL", "featured_date": "2026-05-06",
     "return_pct": 4.5,  "result": "win"}
  ]
}""",
}


def build_api_reference() -> str:
    spec = load_openapi()
    paths = spec.get("paths", {})
    components = spec.get("components", {})

    endpoint_html = []

    for path, path_item in paths.items():
        for method, operation in path_item.items():
            if method not in ("get", "post", "put", "delete", "patch"):
                continue

            summary = operation.get("summary", "")
            description = operation.get("description", "")
            params = operation.get("parameters", [])
            tags = operation.get("tags", [])
            key = f"{method.upper()} {path}"
            example = EXAMPLE_RESPONSES.get(key, "")
            # Every v1 endpoint is available on EVERY tier - ML (incl. /score) is offered on
            # all tiers, metered per day (free 5/day, unlimited on Pro/Business), never gated
            # to a tier. So no endpoint carries a "Pro" badge.
            is_pro = False

            # Determine request body schema ref
            req_body = operation.get("requestBody", {})
            req_schema_ref = ""
            if req_body:
                content = req_body.get("content", {})
                for ct, ct_val in content.items():
                    s = ct_val.get("schema", {})
                    if "$ref" in s:
                        req_schema_ref = s["$ref"].split("/")[-1]
                    break

            # Determine response schema ref
            resp_schema_ref = ""
            responses = operation.get("responses", {})
            ok = responses.get("200", {})
            ok_content = ok.get("content", {})
            for ct, ct_val in ok_content.items():
                s = ct_val.get("schema", {})
                if "$ref" in s:
                    resp_schema_ref = s["$ref"].split("/")[-1]
                elif "properties" in s:
                    for prop, pdef in s.get("properties", {}).items():
                        if "items" in pdef and "$ref" in pdef["items"]:
                            resp_schema_ref = pdef["items"]["$ref"].split("/")[-1]
                            break
                break

            tier_badge = (
                '<span class="tier-badge tier-pro">Pro</span>'
                if is_pro else
                '<span class="tier-badge tier-all">All tiers</span>'
            )

            params_section = ""
            if params:
                param_rows = _param_rows(params, spec)
                params_section = f"""
<h4>Parameters</h4>
<table>
  <thead><tr><th>Name</th><th>In</th><th>Type</th><th>Description</th></tr></thead>
  <tbody>
    {param_rows}
  </tbody>
</table>"""

            req_body_section = ""
            if req_schema_ref:
                schema_obj = components.get("schemas", {}).get(req_schema_ref, {})
                props = schema_obj.get("properties", {})
                items_schema = None
                if "opportunities" in props:
                    arr_items = props["opportunities"].get("items", {})
                    items_schema = arr_items
                if items_schema:
                    item_props = items_schema.get("properties", {})
                    item_required = items_schema.get("required", [])
                    rows = []
                    for fn, fd in item_props.items():
                        ftype = fd.get("type", "")
                        if "enum" in fd:
                            ftype += " (" + " | ".join(f'"{v}"' for v in fd["enum"]) + ")"
                        req = '<span class="required-badge">required</span>' if fn in item_required else ""
                        rows.append(
                            f"<tr><td><span class='field-name'>{fn}</span>{req}</td>"
                            f"<td><span class='field-type'>{ftype}</span></td>"
                            f"<td></td></tr>"
                        )
                    req_body_section = f"""
<h4>Request body - array of opportunity identifiers</h4>
<table>
  <thead><tr><th>Field</th><th>Type</th><th>Description</th></tr></thead>
  <tbody>{''.join(rows)}</tbody>
</table>"""

            resp_section = ""
            if resp_schema_ref:
                schema_rows = _schema_rows(f"#/components/schemas/{resp_schema_ref}", spec)
                if schema_rows:
                    resp_section = f"""
<h4>Response fields ({resp_schema_ref})</h4>
<table>
  <thead><tr><th>Field</th><th>Type</th><th>Description</th></tr></thead>
  <tbody>
    {schema_rows}
  </tbody>
</table>"""

            example_section = ""
            if example:
                example_section = f"""
<h4>Example response</h4>
<pre class="response-ex"><code>{example}</code></pre>"""

            desc_p = f"<p>{description.strip()}</p>" if description.strip() else ""

            endpoint_html.append(f"""
<div class="endpoint" id="{method}-{path.strip('/').replace('/', '-').replace('{', '').replace('}', '')}">
  <div class="endpoint-header">
    <span class="method-badge {METHOD_COLORS.get(method, '')}">{method.upper()}</span>
    <span class="endpoint-path">/v1{path}</span>
    <span class="endpoint-summary">{summary}</span>
    {tier_badge}
  </div>
  <div class="endpoint-body">
    {desc_p}
    {params_section}
    {req_body_section}
    {resp_section}
    {example_section}
  </div>
</div>""")

    endpoints_block = "\n".join(endpoint_html)

    body = f"""
<h1>API Reference</h1>
<p>All endpoints are under <code class="inline-code">{API_BASE}</code>. Authenticate with <code class="inline-code">Authorization: Bearer &lt;key&gt;</code> or <code class="inline-code">X-API-Key: &lt;key&gt;</code>. Allowed browser origins can read the rate-limit and Retry-After headers.</p>

<div class="callout">
  <p><strong>Seasonal patterns only.</strong> All returns are expressed as percentages. Raw OHLCV data and price levels are never returned. ML is available on every tier, metered per day (free 5/day, unlimited on Pro/Business).</p>
</div>

<div class="callout green">
  <p><strong>This page is generated from <code>/api/openapi.yaml</code>.</strong> Re-run <code>generate_api_docs.py</code> after any contract change to keep it in sync.</p>
</div>

<h2>Base URL</h2>
<pre><code>{API_BASE}</code></pre>

<h2>Authentication</h2>
<pre><code>Authorization: Bearer &lt;your-api-key&gt;</code></pre>

<h2>Endpoints</h2>
{endpoints_block}

<hr>

<h2 id="openapi">OpenAPI spec</h2>
<p>The machine-readable contract lives at <code class="inline-code">/api/openapi.yaml</code> in the repository. You can point any OpenAPI-compatible tool (Redoc, Swagger UI, Insomnia, Postman) at it.</p>

<h2>Error shape</h2>
<p>All errors follow the same envelope:</p>
<pre><code>{{
  "error": {{
    "code":    "rate_limited",
    "message": "You have exceeded 10 requests per minute."
  }}
}}</code></pre>

<p>See <a href="rate-limits.html">Rate Limits &amp; Errors</a> for the full list of codes.</p>
<p>Temporary database, cache, or upstream unavailability returns a safe <strong>503</strong> response.
Infrastructure failures include <code class="inline-code">Retry-After</code>. Authenticated
failures retain rate-limit headers. Retries and parallel market work share one upstream
time budget; a retry does not restart that budget.</p>
"""
    return page(
        title="API Reference",
        description="Complete reference for all 13 TradeWave API v1 endpoints - parameters, schemas, and example responses.",
        active_href="api-reference.html",
        hero_title="API Reference",
        hero_sub="All 13 endpoints, generated from the OpenAPI contract.",
        body=body,
    )


# ---------------------------------------------------------------------------
# 4. MCP Reference
# ---------------------------------------------------------------------------

def build_mcp_reference() -> str:
    # Preview gate: when consumer MCP connect (ChatGPT/Claude sign-in) has not launched
    # in this environment, say so up front instead of implying the connector is live.
    # The rest of the page (stable URLs, nav, the tool reference itself) still renders -
    # the reference is accurate today; only the launch state changes.
    preview_banner = "" if portal_urls.MCP_LIVE else """
<div class="callout yellow">
  <p><strong>Preview - consumer connect not yet live here.</strong> Signing in from ChatGPT or Claude.ai has not launched in this environment yet. The tool reference below is accurate, and the connector URL will activate at launch. REST API access with your own key is available today - see the <a href="quickstart.html">Quickstart</a>.</p>
</div>
"""
    body = f"""
<h1>MCP Reference</h1>
<p>The TradeWave MCP server exposes 20 tools (8 flagship + 12 primitives) for detected seasonal patterns, ML scoring, chart data, and the published daily-pick record. ChatGPT and Claude authorize a TradeWave account. Other developer clients can use OAuth when compatible or the developer bearer-authentication path. Access follows the account or developer credential used for the connection.</p>
{preview_banner}
<div class="callout">
  <p><strong>A research partner, not a black box.</strong> TradeWave supplies seasonal and machine-learning evidence about timing. It is blind to fundamentals, valuation, news, catalysts, macro/rates, analyst views, earnings dates, and the live price. It is designed to pair with the assistant's own web, news, and reasoning tools: TradeWave gives the seasonal/ML edge, the assistant extends it with fundamentals/news/macro, and the two synthesize one view. Every card carries a research hand-off, and the <code class="inline-code">describe_tradewave</code> tool self-documents the method. Tools use progressive disclosure - a one-line decision by default, full receipts / the Trend Chart data on request.</p>
</div>

<div class="callout">
  <p><strong>Seasonal patterns only.</strong> The same contract as the REST API applies. No raw prices or OHLCV data is ever returned. Seasonal tools are available to every connected plan. ML access follows the credential used to connect: TradeWave-account connections use web-plan entitlements, while developer-key connections use API-plan quotas. If ML is unavailable or its daily allowance is spent, the tool returns a graceful stub instead of failing.</p>
</div>

<h2>Flagship tools</h2>
<p>Start here. These six do the synthesis for you - rank, explain, brief, and compare seasonal setups in one call.</p>

<div class="tool-card">
  <div class="tool-card-header">
    <span class="tool-name">find_best_opportunities</span>
    <span class="tier-badge tier-all">All tiers</span>
  </div>
  <div class="tool-card-body">
    <p>The workhorse. Scans one or more markets and returns the strongest seasonal setups right now as ranked decision cards - headline, direction, edge score, entry window, and a research hand-off. Use when the user asks what to trade or when to enter.</p>
    <p><strong>Inputs:</strong> <code class="inline-code">markets</code> (plural - a list or CSV of market ids/names), <code class="inline-code">window</code> (e.g. "now"), <code class="inline-code">direction</code> (long | short), <code class="inline-code">min_win_rate</code>, <code class="inline-code">min_years</code>, <code class="inline-code">min_days</code>, <code class="inline-code">max_days</code>, <code class="inline-code">min_avg_return</code>, <code class="inline-code">min_median_return</code>, <code class="inline-code">min_sharpe</code>, <code class="inline-code">pe_cycle</code>, <code class="inline-code">years</code>, <code class="inline-code">min_winning_years</code>, <code class="inline-code">rank_by</code>, <code class="inline-code">limit</code>, <code class="inline-code">view</code></p>
    <p><strong>Maps to:</strong> <code class="inline-code">GET /v1/scan</code></p>
  </div>
</div>

<div class="tool-card">
  <div class="tool-card-header">
    <span class="tool-name">analyze_symbol</span>
    <span class="tier-badge tier-all">All tiers</span>
  </div>
  <div class="tool-card-body">
    <p>Deep-dives one named ticker - the best current seasonal setup plus alternative setups, full receipts, and a ready-to-place ticket. Use when the user asks about a specific symbol.</p>
    <p><strong>Inputs:</strong> <code class="inline-code">symbol</code> (required), <code class="inline-code">market</code>, <code class="inline-code">direction</code>, <code class="inline-code">days_out</code>, <code class="inline-code">entry_date</code>, <code class="inline-code">pe_cycle</code>, <code class="inline-code">years</code>, <code class="inline-code">period</code>, <code class="inline-code">reverse</code>, <code class="inline-code">view</code>, <code class="inline-code">include_chart</code></p>
    <p><strong>Maps to:</strong> <code class="inline-code">GET /v1/analyze/{{symbol}}</code></p>
  </div>
</div>

<div class="tool-card">
  <div class="tool-card-header">
    <span class="tool-name">explain_pick</span>
    <span class="tier-badge tier-all">All tiers</span>
  </div>
  <div class="tool-card-body">
    <p>Returns today's AI daily pick as a full Pattern Card WITH its live, forward-tested track record - the strongest proof TradeWave can offer (the pick is made in advance, then scored later). Use when the user asks for "today's pick", "the trade of the day", or wants to see proof the seasonal patterns work before trusting them.</p>
    <p><strong>Inputs:</strong> none</p>
    <p><strong>Maps to:</strong> <code class="inline-code">GET /v1/daily-pick</code></p>
  </div>
</div>

<div class="tool-card">
  <div class="tool-card-header">
    <span class="tool-name">morning_briefing</span>
    <span class="tier-badge tier-all">All tiers</span>
  </div>
  <div class="tool-card-body">
    <p>The one-call morning briefing: the latest published pick (decision view), its featured date and any staleness note, the live forward-tested track-record summary with the last five outcomes, and the top setups entering their seasonal window now. Scan context preserves incomplete-market and candidate-limit notes. Use on "good morning", "my briefing", or any open-ended start-of-day prompt.</p>
    <p><strong>Inputs:</strong> none</p>
    <p><strong>Maps to:</strong> <code class="inline-code">GET /v1/daily-pick</code> + <code class="inline-code">GET /v1/daily-pick/track-record</code> + <code class="inline-code">GET /v1/scan</code> (composed, fetched in parallel)</p>
  </div>
</div>

<div class="tool-card">
  <div class="tool-card-header">
    <span class="tool-name">whats_seasonal_now</span>
    <span class="tier-badge tier-all">All tiers</span>
  </div>
  <div class="tool-card-body">
    <p>The zero-input starting point. Returns what is seasonally in play right now across the caller's in-scope markets - a fast "what should I be looking at today" overview.</p>
    <p><strong>Inputs:</strong> none required (optional <code class="inline-code">markets</code> (plural), <code class="inline-code">min_win_rate</code>, <code class="inline-code">view</code>)</p>
    <p><strong>Maps to:</strong> <code class="inline-code">GET /v1/scan</code> with <code class="inline-code">window=now</code></p>
  </div>
</div>

<div class="tool-card">
  <div class="tool-card-header">
    <span class="tool-name">compare_opportunities</span>
    <span class="tier-badge tier-all">All tiers</span>
  </div>
  <div class="tool-card-body">
    <p>Compares 2-10 symbols by edge score, win rate, Sharpe, avg/median return and ML basis. Invalid list sizes are rejected before analysis. Individual unavailable symbols retain an explicit error row. With a shared window, every symbol is measured on one setup and the same completed years: average, typical, profitable years, best/worst year, average MFE/MAE, deepest drop, Sharpe, cumulative, a same-years buy-and-hold benchmark, and plain findings.</p>
    <p><strong>Inputs:</strong> <code class="inline-code">symbols</code> (required, a list of ticker symbols, e.g. <code class="inline-code">["GLD", "SLV", "GDX"]</code>), <code class="inline-code">market</code> (optional, applied to every symbol), <code class="inline-code">view</code>; shared window: <code class="inline-code">entry_date</code> + <code class="inline-code">days_out</code> or <code class="inline-code">period</code>, <code class="inline-code">years</code>, <code class="inline-code">pe_cycle</code>, <code class="inline-code">direction</code></p>
    <p><strong>Maps to:</strong> <code class="inline-code">GET /v1/analyze/{{symbol}}</code> (per symbol), or <code class="inline-code">GET /v1/compare</code> with a shared window</p>
  </div>
</div>

<div class="tool-card">
  <div class="tool-card-header">
    <span class="tool-name">basket_scenarios</span>
    <span class="tier-badge tier-all">All tiers</span>
  </div>
  <div class="tool-card-body">
    <p>Studies a hypothetical basket of 1-15 symbols with percentage weights against history: every symbol from one start date over each horizon and the same completed years. Returns the average and middle result, best and worst year, every year's result with each symbol's contribution, and an optional benchmark on the same years. Educational only: it accepts symbols and weights, never holdings, share counts, dollar amounts or cost basis.</p>
    <p><strong>Inputs:</strong> <code class="inline-code">basket</code> (required, e.g. <code class="inline-code">[{{"symbol": "PG", "weight_pct": 60}}, {{"symbol": "NVDA", "weight_pct": 40}}]</code>), <code class="inline-code">end_date</code> or <code class="inline-code">custom_days</code>, <code class="inline-code">horizons</code>, <code class="inline-code">start_date</code>, <code class="inline-code">years</code>, <code class="inline-code">pe_cycle</code>, <code class="inline-code">benchmark</code></p>
    <p><strong>Maps to:</strong> <code class="inline-code">POST /v1/basket-scenarios</code></p>
  </div>
</div>

<div class="tool-card">
  <div class="tool-card-header">
    <span class="tool-name">timing_check</span>
    <span class="tier-badge tier-all">All tiers</span>
  </div>
  <div class="tool-card-body">
    <p>For a buy or sell the user already plans within 4, 8, 13 or 26 weeks: for every coming week, in how many completed years waiting beat acting today, with the middle (median) year, the worst year, older and newer half counts, and a Steady flag. A positive effect always means waiting helped the user. Steady = waiting helped in at least 2 of 3 years, in both halves of history, and the median year helped. With no Steady week the verdict is that timing has not mattered much. It never names one best week and never says whether to buy or sell.</p>
    <p><strong>Inputs:</strong> <code class="inline-code">symbol</code> (required), <code class="inline-code">action</code> (required, <code class="inline-code">buy</code> or <code class="inline-code">sell</code>), <code class="inline-code">weeks</code> (4, 8, 13 or 26), <code class="inline-code">years</code> (10, 15, 20, 30, 40, 50 or all), <code class="inline-code">cycle</code> (all, pe0, pe1, pe2 or pe3: one US presidential cycle year), <code class="inline-code">market</code></p>
    <p><strong>Maps to:</strong> <code class="inline-code">GET /v1/timing-check</code></p>
  </div>
</div>

<p>Gateway failures use MCP <code class="inline-code">isError=true</code>. Incomplete scans include their limitations in ordinary text and structured content. A partial empty result is not proof that no patterns match. Remote requests never inherit a local stdio key.</p>

<h2>Primitive tools</h2>
<p>Lower-level building blocks for clients that want to compose their own flow.</p>

<div class="tool-card">
  <div class="tool-card-header">
    <span class="tool-name">list_markets</span>
    <span class="tier-badge tier-all">All tiers</span>
  </div>
  <div class="tool-card-body">
    <p>Returns the 15 active TradeWave markets and which are within the caller's tier scope. Use this to discover what markets are available before fetching opportunities.</p>
    <p><strong>Inputs:</strong> none</p>
    <p><strong>Maps to:</strong> <code class="inline-code">GET /v1/markets</code></p>
  </div>
</div>

<div class="tool-card">
  <div class="tool-card-header">
    <span class="tool-name">whoami</span>
    <span class="tier-badge tier-all">All tiers</span>
  </div>
  <div class="tool-card-body">
    <p>Reports the caller's identity and entitlements as resolved from the authenticated TradeWave account or developer key - plan, in-scope markets, ML allowance, and remaining quota. Use it after connecting to confirm what the current connection can access.</p>
    <p><strong>Inputs:</strong> none</p>
    <p><strong>Maps to:</strong> <code class="inline-code">GET /v1/me</code></p>
  </div>
</div>

<div class="tool-card">
  <div class="tool-card-header">
    <span class="tool-name">describe_tradewave</span>
    <span class="tier-badge tier-all">All tiers</span>
  </div>
  <div class="tool-card-body">
    <p>Self-documents the method: what TradeWave measures (seasonal patterns and the configured ML model), what it is blind to (fundamentals, news, macro, live price), and how the assistant should pair it with its own research tools. Call this once so the model frames TradeWave correctly as a research partner.</p>
    <p><strong>Inputs:</strong> none</p>
    <p><strong>Maps to:</strong> static method description</p>
  </div>
</div>

<div class="tool-card">
  <div class="tool-card-header">
    <span class="tool-name">list_symbols</span>
    <span class="tier-badge tier-all">All tiers</span>
  </div>
  <div class="tool-card-body">
    <p>Lists the tradeable symbols in a market.</p>
    <p><strong>Inputs:</strong> <code class="inline-code">market</code> (market id, e.g. "2")</p>
    <p><strong>Maps to:</strong> <code class="inline-code">GET /v1/markets/{{market_id}}/symbols</code></p>
  </div>
</div>

<div class="tool-card">
  <div class="tool-card-header">
    <span class="tool-name">get_seasonal_opportunities</span>
    <span class="tier-badge tier-all">All tiers</span>
  </div>
  <div class="tool-card-body">
    <p>Find seasonal setups for one market and entry date, ranked by completed historical Sharpe. This primitive does not widen across a date window; use find_best_opportunities for windows. The first 50 duration-matching candidates receive verified evidence before statistical filtering and final ordering.</p>
    <p><strong>Inputs:</strong> <code class="inline-code">market</code> (required), <code class="inline-code">from</code>, <code class="inline-code">to</code>, <code class="inline-code">direction</code> (long | short), <code class="inline-code">min_win_rate</code> (0-1), <code class="inline-code">limit</code></p>
    <p><strong>Returns:</strong> ranked list - symbol, direction, entry date, holding period, Sharpe ratio, avg/median return %, win rate. ML fields are included only when the connected TradeWave account or developer key has ML access and the market is ML-eligible (ids 0-4, 11); otherwise they are null.</p>
    <p>Historical statistics share the same completed cohort and election-cycle phase. <code class="inline-code">evidence_status</code> distinguishes verified, no_data, unavailable and not_evaluated rows; unverified historical fields are null.</p>
    <p><strong>Maps to:</strong> <code class="inline-code">GET /v1/opportunities</code></p>
  </div>
</div>

<div class="tool-card">
  <div class="tool-card-header">
    <span class="tool-name">get_symbol_patterns</span>
    <span class="tier-badge tier-all">All tiers</span>
  </div>
  <div class="tool-card-body">
    <p>A security's top seasonal patterns throughout the year, ranked by Sharpe ratio - the list the wave viewer shows in its pattern dropdown. Coverage: per-symbol patterns exist for market ids 0, 1, 2, 7, and 9 only (DOW 30, NASDAQ 100, S&amp;P 500, Futures &amp; Commodities, FOREX Liquid); any other market returns a clear error - use <code class="inline-code">find_best_opportunities</code> to scan those instead.</p>
    <p><strong>Inputs:</strong> <code class="inline-code">symbol</code> (required), <code class="inline-code">market</code> (required), <code class="inline-code">pe_cycle</code>, <code class="inline-code">years</code>, <code class="inline-code">min_winning_years</code>, <code class="inline-code">min_days</code>, <code class="inline-code">max_days</code>, <code class="inline-code">min_avg_return</code>, <code class="inline-code">min_sharpe</code></p>
    <p><strong>Maps to:</strong> <code class="inline-code">GET /v1/securities/{{symbol}}/patterns</code></p>
  </div>
</div>

<div class="tool-card">
  <div class="tool-card-header">
    <span class="tool-name">get_seasonal_pattern</span>
    <span class="tier-badge tier-all">All tiers</span>
  </div>
  <div class="tool-card-body">
    <p>Returns aggregate seasonal pattern statistics for a symbol - win rate, average/median profit, Sharpe ratio, and related percentages. No price series is returned.</p>
    <p><strong>Inputs:</strong> <code class="inline-code">market</code> (required), <code class="inline-code">symbol</code> (required), <code class="inline-code">pe_cycle</code>, <code class="inline-code">years</code>, <code class="inline-code">period</code>, <code class="inline-code">reverse</code></p>
    <p><strong>Maps to:</strong> <code class="inline-code">GET /v1/patterns/{{market_id}}/{{symbol}}</code></p>
  </div>
</div>

<div class="tool-card">
  <div class="tool-card-header">
    <span class="tool-name">get_opportunity_chart</span>
    <span class="tier-badge tier-all">All tiers</span>
  </div>
  <div class="tool-card-body">
    <p>Returns The Trend Chart DATA (not an image) for a seasonal setup - a single year-averaged, normalized 0-100 seasonal index curve (<code class="inline-code">seasonal_curve</code>, one <code class="inline-code">{{date, index}}</code> point per day). It is the typical within-year shape (where it rises, peaks, fades), NOT per-year cumulative price paths, and the index is never a price. Agents can reason over the shape. Raw prices are intentionally not exposed.</p>
    <p><strong>Inputs:</strong> <code class="inline-code">market</code> (required), <code class="inline-code">symbol</code> (required), <code class="inline-code">entry_date</code>, <code class="inline-code">days_out</code>, <code class="inline-code">direction</code>, <code class="inline-code">years</code>, <code class="inline-code">pe_cycle</code>, <code class="inline-code">period</code>, <code class="inline-code">reverse</code></p>
    <p><strong>Maps to:</strong> <code class="inline-code">GET /v1/seasonal-chart</code></p>
  </div>
</div>

<div class="tool-card">
  <div class="tool-card-header">
    <span class="tool-name">score_opportunities</span>
    <span class="tier-badge tier-all">All tiers</span>
  </div>
  <div class="tool-card-body">
    <p>Runs the ML model on a list of opportunities and returns <code class="inline-code">ml_score</code>, <code class="inline-code">win_prob</code>, <code class="inline-code">pred_return</code>, and <code class="inline-code">pred_mfe</code> for each. Availability and daily allowance follow the connected TradeWave account's web plan or the developer key's API plan. If ML is unavailable or the daily allowance is spent, the response returns a graceful upgrade stub instead of failing.</p>
    <p><strong>Inputs:</strong> list of <code class="inline-code">{{symbol, date, days_out, direction}}</code>, plus optional <code class="inline-code">market</code> for the whole batch (default S&amp;P 500, id 2). Split different markets into separate calls. Invalid dates, symbols, directions, or non-integer durations return a validation error before ML quota is reserved.</p>
    <p><strong>Maps to:</strong> <code class="inline-code">POST /v1/score</code></p>
  </div>
</div>

<div class="tool-card">
  <div class="tool-card-header">
    <span class="tool-name">get_daily_pick</span>
    <span class="tier-badge tier-all">All tiers</span>
  </div>
  <div class="tool-card-body">
    <p>Returns today's ML-selected featured opportunity. The daily pick is the top ML-scored setup published each morning before market open.</p>
    <p><strong>Inputs:</strong> none</p>
    <p><strong>Maps to:</strong> <code class="inline-code">GET /v1/daily-pick</code></p>
  </div>
</div>

<div class="tool-card">
  <div class="tool-card-header">
    <span class="tool-name">get_pick_track_record</span>
    <span class="tier-badge tier-all">All tiers</span>
  </div>
  <div class="tool-card-body">
    <p>Returns the verifiable, time-stamped win/loss record of all past daily picks - this is the live, forward-tested <code class="inline-code">track_record.win_rate</code>, distinct from the seasonal <code class="inline-code">historical_win_rate</code> and the per-instance <code class="inline-code">ml_win_prob</code>. Use this to show the AI's historical performance to the user.</p>
    <p><strong>Inputs:</strong> none</p>
    <p><strong>Maps to:</strong> <code class="inline-code">GET /v1/daily-pick/track-record</code></p>
  </div>
</div>

<div class="tool-card">
  <div class="tool-card-header">
    <span class="tool-name">my_affiliate_program</span>
    <span class="tier-badge tier-all">Affiliates</span>
  </div>
  <div class="tool-card-body">
    <p>For TradeWave affiliates: returns the signed-in partner's own referral code and links, commission terms, anonymized funnel counts (link visits, signups, in trial, paying), payout statements and totals, tax-form status, and ready-made promo copy with the required disclosure. Read-only; never shows customer identities.</p>
    <p><strong>Inputs:</strong> none</p>
    <p><strong>Maps to:</strong> <code class="inline-code">GET /v1/affiliate/me</code></p>
  </div>
</div>

<h2>Connecting to MCP clients</h2>

<p>Client setup screens change independently of the MCP protocol. Use the <a href="{portal_urls.MCP_CONNECT_GUIDE_URL}">TradeWave MCP setup guide</a> for the current, numbered ChatGPT and Claude instructions and a connection test.</p>

<ul>
  <li><strong>ChatGPT, Claude.ai, and Claude Desktop:</strong> add <code class="inline-code">{MCP_URL}</code>, complete the TradeWave sign-in flow, and enable TradeWave in the conversation.</li>
  <li><strong>Other clients:</strong> use the remote Streamable HTTP connection with OAuth when the client supports it. If the client cannot complete OAuth, use the developer-key fallback below.</li>
</ul>

<h3 id="developer-authentication">Developer-key fallback for other clients</h3>
<p>This fallback is only for developer clients that cannot complete TradeWave sign-in. ChatGPT and Claude users should follow the setup guide above.</p>
<ol>
  <li><a href="{portal_urls.signup_url('/account/api/keys')}">Create a TradeWave developer API key</a>.</li>
  <li>Configure the MCP server as <code class="inline-code">{MCP_URL}</code> and send <code class="inline-code">Authorization: Bearer &lt;your-key&gt;</code> if the client supports headers.</li>
  <li>If the client only supports local stdio servers, run <code class="inline-code">mcp-remote</code> as the bridge:</li>
</ol>
<pre><code>npx -y mcp-remote {MCP_URL} \\
  --header "Authorization: Bearer &lt;your-key&gt;"</code></pre>
<p>Keep the key in the client's secure configuration. Do not paste it into a chat message.</p>


<h2>Tier behavior in MCP</h2>
<p>OAuth consumer connections mirror the TradeWave web subscription:</p>
<ul>
  <li>Explorer: Dow 30, 10 results per call, no permanent ML scores. An active signup trial receives Strategist scope until the same seven-day cutoff.</li>
  <li>Navigator: Dow 30, NASDAQ 100, and S&amp;P 500, 25 results per call, no permanent ML scores. The first MCP connection receives one seven-day Analyst-scope teaser.</li>
  <li>Analyst: all U.S. stock groups plus ETFs, 100 results per call, 100 ML scores/day.</li>
  <li>Strategist: all 15 markets, 500 results per call, unlimited ML scores on eligible U.S. stock and ETF markets.</li>
</ul>
<p>BYOK connections follow the standalone REST API ladder:</p>
<ul>
  <li>Free: S&amp;P 500 stocks only, 3 results per call, 5 ML scores/day.</li>
  <li>Dev: 6 U.S. stock and ETF markets, 100 ML scores/day.</li>
  <li>Pro/Business: all 15 markets, unlimited ML scores on eligible markets.</li>
  <li><code class="inline-code">score_opportunities</code> scores up to the daily allowance and returns <code class="inline-code">ml_remaining_today</code>. When the daily limit is already spent it returns a graceful <code class="inline-code">{{"requires":"upgrade","reason":"ml_daily_limit"}}</code> stub - the agent can surface this to the user without crashing.</li>
</ul>
"""
    return page(
        title="MCP Reference",
        description="TradeWave MCP server - 20 tools (8 flagship + 12 primitives) for AI assistants, plus connection instructions for ChatGPT, Claude.ai, Claude Desktop, and Cursor.",
        active_href="mcp-reference.html",
        hero_title="MCP Reference",
        hero_sub="20 tools for AI assistants (8 flagship + 12 primitives) - sign in from ChatGPT or Claude, or connect with your own API key.",
        body=body,
    )


# ---------------------------------------------------------------------------
# 5. Data Dictionary
# ---------------------------------------------------------------------------

def build_data_dictionary() -> str:
    body = """
<h1>Data Dictionary</h1>
<p>Plain-English definitions of every field returned by the TradeWave API. All monetary returns are expressed as <strong>percentages</strong>. Raw prices and OHLCV data are never returned.</p>

<h2>Core opportunity fields</h2>
<p>Win rate, average/median return and Sharpe use the same completed, direction-aware history. Historical numbers are null when evidence is unavailable or was not evaluated within the bulk endpoint's 50-candidate cap.</p>
<p>Discovery entry dates use the current US market year, with tomorrow also supported at the New Year boundary. Use exact-window analysis for other years. A scan's <code class="inline-code">evidence_failures</code> counts unavailable candidate records even if filters remove them; an incomplete empty scan is not proof that no patterns exist.</p>
<table>
  <thead>
    <tr><th>Field</th><th>Type</th><th>Definition</th></tr>
  </thead>
  <tbody>
    <tr>
      <td class="field-name">symbol</td>
      <td class="field-type">string</td>
      <td>Ticker symbol (e.g. "AAPL"). Exactly as used by the market data provider.</td>
    </tr>
    <tr>
      <td class="field-name">market</td>
      <td class="field-type">string</td>
      <td>Permanent market id ("0".."16"). See the Markets table below. Never renumbered.</td>
    </tr>
    <tr>
      <td class="field-name">direction</td>
      <td class="field-type">string</td>
      <td><strong>long</strong> - the seasonal pattern historically rises over the holding period. <strong>short</strong> - it historically falls. This is a historically derived seasonal pattern, not a recommendation.</td>
    </tr>
    <tr>
      <td class="field-name">entry_date</td>
      <td class="field-type">date</td>
      <td>The calendar date the seasonal pattern entry window begins (ISO 8601, e.g. "2026-06-01").</td>
    </tr>
    <tr>
      <td class="field-name">days_out</td>
      <td class="field-type">integer</td>
      <td>The inclusive holding period in calendar days, counting the entry date as day 1. The end date is <code class="inline-code">entry_date + (days_out - 1)</code>; for example, 22 days means the exit is 21 calendar days after entry.</td>
    </tr>
    <tr>
      <td class="field-name">years</td>
      <td class="field-type">string</td>
      <td>The requested lookback label, always a string (e.g. "10" or "pe2-5"). Consecutive N includes N prior entry years plus a completed current year when available; election-cycle N selects completed matching occurrences. The actual observation count is years_tested.</td>
    </tr>
    <tr>
      <td class="field-name">years_tested</td>
      <td class="field-type">integer or null</td>
      <td>Completed observations used by the statistical summary. Null when the record could not be verified; zero means a valid empty cohort.</td>
    </tr>
    <tr>
      <td class="field-name">evidence_status</td>
      <td class="field-type">string</td>
      <td>verified: completed evidence loaded; no_data: valid empty cohort; unavailable: evidence fetch failed; not_evaluated: beyond the bulk evidence cap. The latter two have null historical statistics.</td>
    </tr>
    <tr>
      <td class="field-name">sharpe_ratio</td>
      <td class="field-type">number</td>
      <td>The Sharpe ratio of the seasonal pattern over the lookback window. Higher is better. Measures return per unit of volatility across the historical instances. Not annualized - it is specific to the holding period defined by <strong>days_out</strong>.</td>
    </tr>
    <tr>
      <td class="field-name">avg_profit_pct</td>
      <td class="field-type">number</td>
      <td>Mean return (in percent) across all historical instances of this pattern. Positive = historically profitable on average. Example: 3.12 means the average instance returned +3.12%.</td>
    </tr>
    <tr>
      <td class="field-name">median_profit_pct</td>
      <td class="field-type">number</td>
      <td>Median return (in percent) across historical instances. Less sensitive to outlier years than the mean. Useful when a single large year skews <strong>avg_profit_pct</strong>.</td>
    </tr>
    <tr>
      <td class="field-name">win_rate</td>
      <td class="field-type">number (0..1)</td>
      <td>Fraction of historical instances that closed in the profitable direction at <strong>days_out</strong>. Example: 0.78 means 78% of past instances were winners. Does not account for position sizing or slippage.</td>
    </tr>
  </tbody>
</table>

<h2>ML fields (all tiers, metered per day)</h2>
<p>Exact-window ML supports 10-90 calendar days. Unsupported windows do not reserve daily allowance and remain unscored with a duration note, preserving their original positions in batch responses.</p>
<p>New current-condition scores are available from five calendar days before entry through the entry date, using the New York date. Outside that interval, batch rows receive a date note and do not reserve allowance; historical seasonal analysis remains available without ML.</p>
<p>ML fields are available on every tier, metered per day: free 5/day, Dev 100/day, Pro/Business unlimited. ML fields are <code class="inline-code">null</code> when the daily limit is exhausted or the market is not ML-eligible. ML-eligible markets are ids 0, 1, 2, 3, 4, and 11; all other markets (ids 5, 6, 7, 8, 9, 10, 12, 13, and 16) are not ML-eligible.</p>
<table>
  <thead>
    <tr><th>Field</th><th>Type</th><th>Definition</th></tr>
  </thead>
  <tbody>
    <tr>
      <td class="field-name">ml_score</td>
      <td class="field-type">number</td>
      <td>AI Return Rank: the model-provided predicted-return percentile, from 0 to 100. It is separate from the probability of profit - use <strong>win_prob</strong> for that.</td>
    </tr>
    <tr>
      <td class="field-name">win_prob</td>
      <td class="field-type">number (0..1)</td>
      <td>ML-estimated probability that this opportunity will be a winner at the exit date. Calibrated to historical out-of-sample results. Example: 0.81 = 81% predicted win probability.</td>
    </tr>
    <tr>
      <td class="field-name">pred_return</td>
      <td class="field-type">number</td>
      <td>ML-predicted return in percent at the exit date. This is the model's point estimate of the expected percentage gain (long) or drop (short).</td>
    </tr>
    <tr>
      <td class="field-name">pred_mfe</td>
      <td class="field-type">number</td>
      <td>Predicted Maximum Favorable Excursion in percent - the ML model's estimate of the best-case intra-period move in the favorable direction. Useful for sizing and stop placement, not a guarantee.</td>
    </tr>
  </tbody>
</table>

<h2>Daily pick fields</h2>
<table>
  <thead>
    <tr><th>Field</th><th>Type</th><th>Definition</th></tr>
  </thead>
  <tbody>
    <tr>
      <td class="field-name">featured_date</td>
      <td class="field-type">date</td>
      <td>The date this pick was published (ISO 8601). One pick is published each trading morning.</td>
    </tr>
    <tr>
      <td class="field-name">pattern_summary</td>
      <td class="field-type">string</td>
      <td>A plain-English description of why this symbol was selected - the key stats and seasonal context.</td>
    </tr>
    <tr>
      <td class="field-name">return_pct</td>
      <td class="field-type">number | null</td>
      <td>Daily-pick result under the published target-exit rule: the predicted gain when its target was reached, otherwise the actual closing return. Null while unjudged. The separate <code class="inline-code">held_to_close_return_pct</code> and <code class="inline-code">current_return_pct</code> fields preserve closing and open-window transparency.</td>
    </tr>
    <tr>
      <td class="field-name">result</td>
      <td class="field-type">string</td>
      <td>"win", "loss", or "open". A target hit wins permanently; otherwise a profitable close wins. "open" means the pick is not yet judged. Win rate divides by <code class="inline-code">judged_count</code>, excluding <code class="inline-code">pending_count</code>.</td>
    </tr>
  </tbody>
</table>

<h2>Seasonal chart fields</h2>
<table>
  <thead>
    <tr><th>Field</th><th>Type</th><th>Definition</th></tr>
  </thead>
  <tbody>
    <tr>
      <td class="field-name">seasonal_curve</td>
      <td class="field-type">array</td>
      <td>The single year-averaged, normalized 0-100 seasonal index curve - one <code class="inline-code">{date, index}</code> point per calendar day. <code class="inline-code">index</code> is a relative shape (0-100), NEVER a price, and the series cannot be used to reconstruct prices. This is the typical within-year shape, not per-year paths.</td>
    </tr>
    <tr>
      <td class="field-name">per_year</td>
      <td class="field-type">array</td>
      <td>On a Pattern Card's <code class="inline-code">receipts</code>: one row per lookback year as <code class="inline-code">{year, return_pct, result}</code> - the % return that year and whether it was a win or loss. No price series.</td>
    </tr>
  </tbody>
</table>

<h2>Markets (ids 0 - 16)</h2>
<p>Market ids are permanent resource keys. They are never renumbered. Ids 14 and 15 (Korea) were removed; the gap is intentional.</p>
<div class="tier-table-wrap">
<table class="tier-table">
  <thead>
    <tr><th>ID</th><th>Market</th><th>ML eligible</th><th>Notes</th></tr>
  </thead>
  <tbody>
    <tr><td>0</td><td>DOW 30 STOCKS</td><td class="check">Yes</td><td></td></tr>
    <tr><td>1</td><td>NASDAQ 100 STOCKS</td><td class="check">Yes</td><td></td></tr>
    <tr><td>2</td><td>S&amp;P 500 STOCKS</td><td class="check">Yes</td><td>Free tier access</td></tr>
    <tr><td>3</td><td>RUSSELL 1000 STOCKS</td><td class="check">Yes</td><td></td></tr>
    <tr><td>4</td><td>WILSHIRE 5000</td><td class="check">Yes</td><td></td></tr>
    <tr><td>5</td><td>INDICES COMMON</td><td class="cross">No</td><td></td></tr>
    <tr><td>6</td><td>INDICES ALL</td><td class="cross">No</td><td></td></tr>
    <tr><td>7</td><td>FUTURES &amp; COMMODITIES</td><td class="cross">No</td><td></td></tr>
    <tr><td>8</td><td>FOREX ALL</td><td class="cross">No</td><td></td></tr>
    <tr><td>9</td><td>FOREX LIQUID</td><td class="cross">No</td><td></td></tr>
    <tr><td>10</td><td>GOVERNMENT BONDS</td><td class="cross">No</td><td></td></tr>
    <tr><td>11</td><td>ETFs</td><td class="check">Yes</td><td></td></tr>
    <tr><td>12</td><td>LONDON EXCHANGE</td><td class="cross">No</td><td></td></tr>
    <tr><td>13</td><td>TORONTO STOCKS</td><td class="cross">No</td><td></td></tr>
    <tr><td>14</td><td colspan="3"><em>Removed (Korea) - id reserved, never reused</em></td></tr>
    <tr><td>15</td><td colspan="3"><em>Removed (Korea) - id reserved, never reused</em></td></tr>
    <tr><td>16</td><td>CRYPTO CURRENCIES</td><td class="cross">No</td><td></td></tr>
  </tbody>
</table>
</div>

<div class="callout">
  <p><strong>No raw prices ever.</strong> The API never returns OHLCV data, last price, or price-by-date. All numeric return fields are percentages, measured from entry to exit over the holding window. This is by design and is an invariant of the API contract.</p>
</div>
"""
    return page(
        title="Data Dictionary",
        description="Plain-English definitions of every TradeWave API field - direction, days_out, Sharpe ratio, win rate, ML scores, markets, and more.",
        active_href="data-dictionary.html",
        hero_title="Data Dictionary",
        hero_sub="Plain-English definitions of every field and all 15 active markets.",
        body=body,
    )


# ---------------------------------------------------------------------------
# 6. Rate Limits & Errors
# ---------------------------------------------------------------------------

def build_rate_limits() -> str:
    tiers = API_TIERS

    # Build tier table rows from live tiers.py
    tier_rows = []
    for tier_key, t in tiers.items():
        pm = t["rate"]["per_minute"]
        pd = t["rate"]["per_day"]
        opp = t["opp_limit"]
        if not t["price_monthly"]:
            price = "Free"
        elif API_PRICING_LIVE:
            price = f"${t['price_monthly']}/mo"
        else:
            price = "See pricing page"
        ml = '<span class="check">Yes</span>' if t["ml_access"] else '<span class="cross">No</span>'
        tier_rows.append(
            f"<tr><td class='tier-name'>{t['name']}</td>"
            f"<td class='price-col'>{price}</td>"
            f"<td>{pm:,}/min</td><td>{pd:,}/day</td>"
            f"<td>{opp:,}</td><td>{ml}</td></tr>"
        )
    tier_rows_html = "\n".join(tier_rows)

    body = f"""
<h1>Rate Limits &amp; Errors</h1>
<p>Limits are enforced per account, not per API key. Multiple keys under one account share the same limits - keys are for attribution and rotation, not for multiplying quota. Exceeding the limit returns a <code class="inline-code">429 Too Many Requests</code> response with retry headers.</p>

<h2>Per-tier limits</h2>
<div class="tier-table-wrap">
<table class="tier-table">
  <thead>
    <tr>
      <th>Tier</th>
      <th>Price</th>
      <th>Rate (per min)</th>
      <th>Rate (per day)</th>
      <th>Max results (/opportunities)</th>
      <th>ML access</th>
    </tr>
  </thead>
  <tbody>
    {tier_rows_html}
  </tbody>
</table>
</div>
<p>The <strong>max results</strong> column is the tier cap for the <code class="inline-code">limit</code> parameter on <code class="inline-code">GET /v1/opportunities</code>. Requesting more than the cap returns up to the cap without error.</p>

<h2>Rate limit headers</h2>
<p>Every response includes these headers:</p>
<table>
  <thead>
    <tr><th>Header</th><th>Value</th></tr>
  </thead>
  <tbody>
    <tr>
      <td class="field-name">X-RateLimit-Limit</td>
      <td>Your tier's per-minute request limit</td>
    </tr>
    <tr>
      <td class="field-name">X-RateLimit-Remaining</td>
      <td>Requests remaining in the current minute window</td>
    </tr>
    <tr>
      <td class="field-name">X-RateLimit-Reset</td>
      <td>Unix timestamp (UTC) when the current window resets</td>
    </tr>
  </tbody>
</table>

<p>Example headers on a 429 response:</p>
<pre><code>HTTP/1.1 429 Too Many Requests
X-RateLimit-Limit:     10
X-RateLimit-Remaining: 0
X-RateLimit-Reset:     1748384460
Content-Type:          application/json

{{
  "error": {{
    "code":    "rate_limited",
    "message": "You have exceeded 10 requests per minute. Retry after 2026-05-27T14:01:00Z."
  }}
}}</code></pre>

<h2>Error codes</h2>
<table>
  <thead>
    <tr><th>HTTP status</th><th>code</th><th>Meaning</th></tr>
  </thead>
  <tbody>
    <tr><td>400</td><td><code class="inline-code">invalid_request</code></td><td>Missing or invalid parameter, including an unknown <strong>market</strong> id/name (see message for details)</td></tr>
    <tr><td>401</td><td><code class="inline-code">unauthorized</code></td><td>Missing or invalid API key</td></tr>
    <tr><td>403</td><td><code class="inline-code">forbidden</code></td><td>Valid key, but the market is outside your plan's scope (upgrade) or not ML-eligible for /score</td></tr>
    <tr><td>403</td><td><code class="inline-code">demo_restricted</code></td><td>The public demo token was used outside its allowlist (a symbol other than the 5 demo tickers, or a bulk/enumeration endpoint) - create a free key for full access</td></tr>
    <tr><td>404</td><td><code class="inline-code">not_found</code></td><td>Unknown <strong>symbol</strong> (no seasonal data), or an unknown endpoint. An unknown market is a 400, not a 404.</td></tr>
    <tr><td>429</td><td><code class="inline-code">rate_limited</code></td><td>Too many requests - check X-RateLimit-Reset and the scope (minute|day)</td></tr>
    <tr><td>503</td><td><code class="inline-code">scan_busy</code></td><td>The scan cache is warming up fresh data - retry shortly (a <code class="inline-code">Retry-After</code> header is included)</td></tr>
    <tr><td>503</td><td><code class="inline-code">upstream_unavailable</code></td><td>Chart/seasonal data temporarily unavailable (upstream rate limit/outage) - retry shortly</td></tr>
    <tr><td>503</td><td><code class="inline-code">service_misconfigured</code></td><td>Server-side auth backend misconfiguration - the API fails closed rather than authenticate incorrectly; try again shortly or contact support</td></tr>
    <tr><td>500</td><td><code class="inline-code">internal</code></td><td>Unexpected server error - try again; report if persistent</td></tr>
  </tbody>
</table>

<h2>ML daily limit stub</h2>
<p>When the daily ML allowance is already fully spent, <code class="inline-code">POST /v1/score</code> returns <strong>HTTP 200</strong> with a limit stub rather than an error. This lets MCP agents degrade gracefully. The stub includes <code class="inline-code">ml_remaining_today: 0</code> so callers can check it without parsing the message.</p>
<pre><code>{{
  "requires":          "upgrade",
  "reason":            "ml_daily_limit",
  "message":           "Daily ML limit reached (5/day on your plan). Upgrade for unlimited ML scoring.",
  "upgrade_url":       "{CONSOLE_URL}",
  "ml_remaining_today": 0
}}</code></pre>
<p>For MCP/agents, check for <code class="inline-code">"reason": "ml_daily_limit"</code> to distinguish a spent daily allowance from other upgrade prompts.</p>

<h2>Error envelope</h2>
<p>All error responses (4xx, 5xx) follow this shape:</p>
<pre><code>{{
  "error": {{
    "code":    "string",
    "message": "string"
  }}
}}</code></pre>

<h2>Best practices</h2>
<ul>
  <li>Check <code class="inline-code">X-RateLimit-Remaining</code> proactively and back off before hitting zero.</li>
  <li>On 429, wait until <code class="inline-code">X-RateLimit-Reset</code> before retrying.</li>
  <li>For MCP/agents, check for <code class="inline-code">"reason": "ml_daily_limit"</code> in the response to handle a spent daily ML allowance gracefully.</li>
  <li>On 500, retry with exponential backoff. If the error persists, contact <a href="{portal_urls.nav('/contact.html')}">support</a>.</li>
</ul>
"""
    return page(
        title="Rate Limits & Errors",
        description="TradeWave API rate limits by tier, X-RateLimit headers, error codes, and the ML daily-limit upgrade stub.",
        active_href="rate-limits.html",
        hero_title="Rate Limits &amp; Errors",
        hero_sub="Per-tier limits, retry headers, error codes, and the upgrade stub.",
        body=body,
    )


# ---------------------------------------------------------------------------
# 7. Changelog
# ---------------------------------------------------------------------------

def build_changelog() -> str:
    api_tiers_line = (
        "4 API tiers: Free, Dev ($39/mo), Pro ($199/mo), Business ($599/mo)."
        if API_PRICING_LIVE else
        "4 API tiers: Free, Dev, Pro, Business - see the pricing page."
    )
    body = """
<h1>Changelog</h1>
<p>Version history for the TradeWave Data API and MCP server. Breaking changes are always version-bumped.</p>

<div class="changelog-entry">
  <div class="changelog-version">
    <span class="version-badge">v1.3.0</span>
    <span class="version-date">2026-07-17</span>
    <span class="version-status">Current</span>
  </div>
  <p><strong>Documentation-accuracy corrections.</strong></p>
  <ul>
    <li>Example responses across the Quickstart and API Reference were regenerated from live gateway calls rather than hand-written, so every field name, type, and value shown is real.</li>
    <li>The MCP tool reference (inputs and mapped endpoint for every tool) was re-synced against the MCP server source, fixing several drifted tool cards.</li>
    <li>The rate-limits error catalog was completed with the remaining reachable error codes.</li>
    <li>Rate limits and API key limits are enforced per account, not per key - clarified throughout the Authentication and Rate Limits pages; the key-limits table now reads live from the tier configuration.</li>
    <li>Current request quotas are Free 10/min and 100/day, Dev 60/min and 1,000/day, Pro 120/min and 5,000/day, and Business 300/min and 20,000/day.</li>
  </ul>
</div>

<div class="changelog-entry">
  <div class="changelog-version">
    <span class="version-badge">v1.2.0</span>
    <span class="version-date">2026-07-04</span>
  </div>
  <p><strong>Production launch and entitlement reconciliation.</strong></p>
  <ul>
    <li>The REST API and hosted MCP server launched on production.</li>
    <li>Consumer OAuth MCP now mirrors the web subscription, including the Explorer reverse trial and the one-time Navigator-to-Analyst teaser. BYOK MCP continues to use the standalone API ladder.</li>
    <li>Dev market scope is the 6 U.S. stock and ETF markets. Pro and Business retain all 15 markets.</li>
    <li>At launch, rate limits were Pro 120/min and 50k/day; Business 300/min and 250k/day.</li>
  </ul>
</div>

<div class="changelog-entry">
  <div class="changelog-version">
    <span class="version-badge">v1.1.0</span>
    <span class="version-date">2026-06-12</span>
  </div>
  <p><strong>OAuth sign-in for consumer MCP apps + the morning briefing.</strong></p>
  <ul>
    <li>ChatGPT and Claude.ai now connect via OAuth: paste the server URL, click Connect, and sign in with your TradeWave account - no API key needed. Dev tools (Claude Desktop, Cursor) keep BYOK Bearer-key auth.</li>
    <li>New flagship MCP tool <code class="inline-code">morning_briefing</code> - today's pick, the live track-record summary, and the top setups entering their window, in one call. The tool surface is now 17 tools (6 flagship + 11 primitives).</li>
    <li>The canonical MCP connector URL is the bare host (the legacy <code class="inline-code">/mcp</code> path is still served as an alias).</li>
  </ul>
</div>

<div class="changelog-entry">
  <div class="changelog-version">
    <span class="version-badge">v1.0.0</span>
    <span class="version-date">2026-05-27</span>
  </div>
  <p><strong>Initial public release.</strong></p>
  <ul>
    <li>9 REST endpoints: markets, symbols, opportunities (list + by-symbol), patterns, seasonal-chart, score, daily-pick, track-record.</li>
    <li>16 MCP tools (5 flagship + 11 primitives) wrapping the REST API - connect via Claude Desktop, ChatGPT, or Cursor.</li>
    <li>{api_tiers_line}</li>
    <li>Bearer token auth via <code class="inline-code">Authorization: Bearer &lt;key&gt;</code>. Keys issued in the dashboard.</li>
    <li>ML fields (<code class="inline-code">ml_score</code>, <code class="inline-code">win_prob</code>, <code class="inline-code">pred_return</code>, <code class="inline-code">pred_mfe</code>) available on every tier, metered per day (free 5/day, Dev 100/day, Pro/Business unlimited), on ML-eligible markets (ids 0-4, 11).</li>
    <li>Graceful upgrade stub when the daily ML allowance is spent - HTTP 200 with <code class="inline-code">{"requires":"upgrade","reason":"ml_daily_limit"}</code>.</li>
    <li>15 active markets (ids 0-13, 16). Ids 14/15 reserved (Korea, removed).</li>
    <li>All returns are percentages. No raw OHLCV or price-level data is ever returned.</li>
    <li><code class="inline-code">years</code> field remains a string throughout the API (stable label, not an integer).</li>
    <li>Rate limits: Free 10/min 100/day, Dev 60/min 5k/day, Pro 300/min 50k/day, Business 1.2k/min 250k/day.</li>
    <li>Standard <code class="inline-code">X-RateLimit-Limit</code> / <code class="inline-code">X-RateLimit-Remaining</code> / <code class="inline-code">X-RateLimit-Reset</code> headers on all responses.</li>
  </ul>
</div>

<div class="callout">
  <p><strong>API stability contract.</strong> v1 endpoints, field names, and the market id mapping are stable. Breaking changes (renamed or removed fields, behavior changes) will be released as v2 with a deprecation notice. Additive changes (new fields, new endpoints) may be made to v1 without notice.</p>
</div>
"""
    body = body.replace("{api_tiers_line}", api_tiers_line)
    return page(
        title="Changelog",
        description="TradeWave API v1 release history and stability contract.",
        active_href="changelog.html",
        hero_title="Changelog",
        hero_sub="Version history and API stability contract.",
        body=body,
    )


# ---------------------------------------------------------------------------
# 0. Docs landing / hub (index.html) - driven off NAV_LINKS + NAV_DESCRIPTIONS
# ---------------------------------------------------------------------------

def build_index() -> str:
    # Quickstart is the prominent primary call-to-action (natural entry point).
    primary_label, primary_href = NAV_LINKS[0]
    primary_desc = NAV_DESCRIPTIONS.get(primary_href, "")

    # The remaining doc sections as a card grid, in NAV_LINKS order (skip Quickstart,
    # already featured above). Stays in sync automatically with the nav list.
    cards = []
    for label, href in NAV_LINKS[1:]:
        desc = NAV_DESCRIPTIONS.get(href, "")
        cards.append(
            f'''  <a class="hub-card" href="{href}">
    <span class="hub-card-title">{label}</span>
    <span class="hub-card-desc">{desc}</span>
    <span class="hub-card-arrow">Read &rarr;</span>
  </a>'''
        )
    cards_html = "\n".join(cards)

    extra_head = """<style>
.hub-cta{display:flex;flex-wrap:wrap;align-items:center;gap:16px 20px;
  border-radius:14px;padding:24px 26px;margin:8px 0 36px;
  border:1px solid rgba(99,102,241,0.35);
  background:linear-gradient(135deg,rgba(99,102,241,0.16) 0%,rgba(168,85,247,0.10) 100%);}
.hub-cta-text{flex:1;min-width:240px;}
.hub-cta-text strong{display:block;font-size:19px;color:#fff;margin-bottom:4px;}
.hub-cta-text span{color:var(--text-dim);font-size:15px;}
.hub-cta a.tw-btn-primary,.hub-cta .hub-cta-btn{
  display:inline-block;padding:11px 22px;border-radius:10px;font-weight:700;
  font-size:15px;color:#fff;background:var(--grad);white-space:nowrap;text-decoration:none;}
.hub-cta .hub-cta-btn:hover{filter:brightness(1.08);text-decoration:none;}
.hub-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));
  gap:18px;margin:16px 0 8px;}
.hub-card{display:flex;flex-direction:column;gap:6px;
  background:var(--bg-card);border:1px solid var(--border);
  border-radius:14px;padding:20px 22px;text-decoration:none;transition:all 0.15s;}
.hub-card:hover{border-color:var(--accent);background:rgba(99,102,241,0.06);
  text-decoration:none;transform:translateY(-2px);}
.hub-card-title{font-size:17px;font-weight:700;color:#fff;}
.hub-card-desc{font-size:14px;color:var(--text-dim);line-height:1.55;flex:1;}
.hub-card-arrow{font-size:13px;font-weight:600;color:var(--link);margin-top:6px;}
.hub-card:hover .hub-card-arrow{color:var(--link-hover);}
</style>"""

    body = f"""
<h1>Developer Docs</h1>
<p>Everything you need to build on the TradeWave Data API and MCP server - the same
seasonal edge and ML scores that power the app, delivered as clean JSON and as
agent-ready MCP tools.</p>

<div class="hub-cta">
  <div class="hub-cta-text">
    <strong>New here? Start with the {primary_label}.</strong>
    <span>{primary_desc}</span>
  </div>
  <a class="hub-cta-btn" href="{primary_href}">Start the {primary_label} &rarr;</a>
</div>

<h2>Browse the docs</h2>
<div class="hub-grid">
{cards_html}
</div>

<h2>Try &amp; build</h2>
<ul>
  <li><a href="{portal_urls.PLAYGROUND_URL}">API Playground</a> - run live calls against your key in the browser.</li>
  <li><a href="{portal_urls.LEARN_HOME_URL}">Learning track</a> - guided lessons from first call to a working integration.</li>
  <li><a href="{portal_urls.MCP_SETUP_URL}">MCP setup</a> - connect TradeWave to ChatGPT, Claude, or Cursor.</li>
  <li><a href="openapi.yaml">OpenAPI spec (YAML)</a> and <a href="tradewave.postman_collection.json">Postman collection</a> - import the full contract.</li>
</ul>

<div class="callout">
  <p><strong>Free tier included.</strong> Create an account and get a free API key instantly - no credit card required. <a href="{portal_urls.signup_url('/account/api/keys')}">Get an API key</a> and follow the <a href="{primary_href}">{primary_label}</a>.</p>
</div>
"""
    return page(
        title="Developer Docs",
        description="TradeWave Data API and MCP developer documentation - quickstart, "
                    "authentication, REST API reference, MCP tools, data dictionary, "
                    "rate limits, and changelog.",
        active_href="index.html",
        hero_title="Developer Docs",
        hero_sub="Build on the TradeWave Data API and MCP server. Start with the Quickstart.",
        body=body,
        extra_head=extra_head,
    )


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

PAGES = [
    ("index.html",            build_index),
    ("quickstart.html",       build_quickstart),
    ("authentication.html",   build_authentication),
    ("api-reference.html",    build_api_reference),
    ("mcp-reference.html",    build_mcp_reference),
    ("data-dictionary.html",  build_data_dictionary),
    ("rate-limits.html",      build_rate_limits),
    ("changelog.html",        build_changelog),
]


def main() -> int:
    print("TradeWave API docs generator")
    print(f"  openapi.yaml: {OPENAPI_YAML}")
    print(f"  output:       {OUTPUT_DIR}")
    print()

    if not OPENAPI_YAML.exists():
        print(f"ERROR: {OPENAPI_YAML} not found", file=sys.stderr)
        return 2
    if not HEADER_PARTIAL.exists():
        print(f"ERROR: {HEADER_PARTIAL} not found", file=sys.stderr)
        return 2

    for fname, builder in PAGES:
        print(f"  building {fname} ...", end=" ", flush=True)
        html = builder()
        out = OUTPUT_DIR / fname
        out.write_text(html, encoding="utf-8")
        print(f"{len(html):,} bytes -> {out}")

    # Doc-CI: execute every published quickstart snippet against the live gateway so a
    # documented call that would crash for a customer FAILS the generation (review
    # requirement, 2026-06-12 - the old quickstart shipped pick["symbol"] for a response
    # whose card lives under "card"). The checker resolves an API key from the env
    # (TW_DOCCHECK_KEY / TRADEWAVE_API_KEY / TW_DOCCHECK_KEYS_FILE); exit 2 means "no key
    # configured" and only warns, so a box without a test key can still regenerate.
    import subprocess
    print()
    print("Doc-CI: running the published quickstart snippets ...", flush=True)
    proc = subprocess.run([sys.executable, str(HERE / "check_quickstart_snippets.py")])
    if proc.returncode == 2:
        print("WARNING: doc-CI SKIPPED - no API key in env (set TW_DOCCHECK_KEY to enable). "
              "The quickstart snippets were NOT executed against the gateway.")
    elif proc.returncode == 3:
        print("WARNING: doc-CI INCONCLUSIVE - the test key's day quota is exhausted. "
              "The quickstart snippets were NOT verified against the gateway today.")
    elif proc.returncode != 0:
        print("ERROR: a published quickstart snippet FAILED against the live gateway - "
              "fix the snippet (or the API) before publishing.", file=sys.stderr)
        return 1

    print()
    print("Done. Regenerate any time with:")
    print("  /home/flask/venv/bin/python /home/flask/site/api_docs/generate_api_docs.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
