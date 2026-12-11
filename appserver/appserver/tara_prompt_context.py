"""Small, testable prompt-context router for Tara.

Tara's behavioral contract is a stable system-prompt prefix.  Product knowledge and live
screen data are variable suffixes: only the knowledge sections needed for the current question
are selected, and large row-level datasets are included only for questions that need them.

This module has no Flask or provider imports so prompt selection can be regression tested without
starting the application.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Dict, Iterable, Mapping, Sequence, Tuple


MAX_TOPIC_SECTIONS = 3
MAX_TOPIC_KNOWLEDGE_CHARS = 16_000


@dataclass(frozen=True)
class KnowledgeSelection:
    headings: Tuple[str, ...]
    text: str


def parse_knowledge_sections(knowledge_text: str) -> Dict[str, str]:
    """Split the markdown KB into complete ``##`` sections, preserving source order."""

    sections: Dict[str, str] = {}
    heading = ""
    lines = []
    for raw_line in str(knowledge_text or "").splitlines():
        if raw_line.startswith("## "):
            if heading:
                sections[heading] = "\n".join(lines).strip()
            heading = raw_line[3:].strip()
            lines = [raw_line]
        elif heading:
            lines.append(raw_line)
    if heading:
        sections[heading] = "\n".join(lines).strip()
    return sections


# Routes are ordered from narrow/specific to broad.  A question may select more than one section,
# but the hard section/character caps prevent the old full-KB prompt from returning by accident.
_TOPIC_ROUTES: Sequence[Tuple[re.Pattern[str], Tuple[str, ...]]] = (
    # Owner 2026-12-11: "is there an app?" must reach the no-app phone answer first.
    (
        re.compile(
            r"\b(?:(?:mobile|phone|iphone|android|ios|native|smartphone)\s+app|app\s+store|play\s+store|"
            r"iphone|ipad|android|smartphone|cell\s*phone|on my phone|"
            r"(?:download|install|get)\s+(?:the\s+|an\s+|your\s+|a\s+)?(?:tradewave\s+)?app|"
            r"(?:is|are)\s+there\s+(?:an?\s+)?(?:tradewave\s+)?apps?|do you have an? app)\b",
            re.I,
        ),
        ("Mobile vs Desktop Layout",),
    ),
    (re.compile(r"\b100[- ]year pattern\b", re.I), ("The 100-Year Pattern",)),

    # Research workflows precede broad product definitions so bounded topic selection
    # keeps the requested universe/date/ranking and unsupported-action boundaries.
    (re.compile(r"\b(?:fomc|black friday)\b", re.I),
     ("Research Requests: Event-Relative Studies",)),
    (re.compile(r"\b(?:reminders?|calendar events?)\b|\badd\b.{0,150}\bcalendar\b|"
                r"\bscan\b.{0,80}\bwatchlist\b|\bearnings\s+(?:release|exclusion)\b|"
                r"\b(?:exclude|filter out|avoid)\b.{0,100}\bearnings\b", re.I),
     ("Research Requests: Watchlists, Earnings and Calendar Actions",)),
    (re.compile(r"\bdetrended\b|\bworst historical drawdown\b|"
                r"\b(?:exact|which) years\b.{0,100}\b(?:failed|lost|loss|lose)\b|"
                r"\bai win probability\b.{0,100}\b(?:historical|win rate)\b", re.I),
     ("Research Requests: Historical and AI Evidence",)),
    (re.compile(r"\bmidterm(?: election)? years?\b|"
                r"\b(?:compare|versus)\b.{0,120}\bpre[- ]election\b|"
                r"\bseasonal trend\b.{0,100}\b(?:crude|starting)\b|"
                r"\b(?:first (?:two|2) weeks|historical return from)\b|"
                r"\bcompare\b.{0,130}\b(?:etfs?|sector|factor)\b.{0,100}\b(?:quarter|q[1-4])\b", re.I),
     ("Research Requests: Dates and Election Cycles",)),
    (re.compile(r"\bhighest seasonal win rate\b|\bstrongest bullish\b|"
                r"\bentering\b.{0,80}\bbearish seasonal\b|"
                r"\brank\b.{0,80}\bseasonal opportunities\b|"
                r"\bstrongest\b.{0,80}\bbullish seasonal window\b", re.I),
     ("Research Requests: Screening and Ranking",)),
    # Account actions and common "what just happened" questions had no route, so the
    # model answered them from general knowledge instead of the documented playbooks.
    (re.compile(r"\b(?:cancel(?:l?ing|l?ation)?|unsubscribe|refunds?|invoices?|receipts?|"
                r"billing|payment (?:method|card)|credit card|renew(?:al|s)?)\b", re.I),
     ("Account & Profile",)),
    (re.compile(r"\b(?:why|what|how come)\b.{0,50}\b(?:chart|view|screen|panel|pattern|bottom)\b"
                r".{0,25}\bchang(?:e|ed|ing)\b|"
                r"\bmy\s+(?:chart|view|screen)\b.{0,25}\bchang(?:e|ed|ing)\b|"
                r"\b(?:chart|view|screen)\s+(?:just\s+|suddenly\s+)?changed\b", re.I),
     ("Common Navigation Playbooks", "UI Accuracy Rules (Cause and Effect)")),
    (re.compile(r"\bwatch[-\s]lists?\b", re.I), ("Watchlist",)),
    (re.compile(r"\bmedian\b", re.I),
     ("Lower Panel Views (below the Gain-Loss Bar Chart)",)),
    (
        re.compile(r"\b(?:toolbar (?:titles?|headings?)|show toolbar titles|headings? above (?:the )?(?:bar chart )?controls|labels? above (?:the )?(?:bar chart )?controls)\b", re.I),
        ("Bar Chart Toolbar Titles",),
    ),
    (
        re.compile(r"\b(?:avg gain|average gain|wave info)\b", re.I),
        ("Lower Panel Views (below the Gain-Loss Bar Chart)",),
    ),
    (
        re.compile(
            r"\b(?:guidance tooltips?|tooltip (?:switch|toggle)|all (?:these|the) tooltips|"
            r"tooltips everywhere|turn .{0,20} tooltips? (?:on|off))\b",
            re.I,
        ),
        ("Guidance Tooltips",),
    ),
    (
        re.compile(
            r"\b(?:mcp|model context protocol|ai connector)\b|"
            r"^(?!.*\b(?:is tara using|does tara use|is tara powered by)\b)"
            r"(?=.*\b(?:chatgpt|claude(?:\.ai| desktop)?|external ai(?: assistant)?)\b)"
            r"(?=.*\b(?:tradewave|tara|seasonality|seasonal|connect|connector)\b)",
            re.I,
        ),
        ("TradeWave in ChatGPT and Claude (MCP)",),
    ),
    (
        re.compile(r"\b(?:pricing|price plan|subscription|tier|explorer|navigator|strategist|free|cost)\b", re.I),
        ("Subscription Tiers",),
    ),
    (
        re.compile(r"\b(?:projection|gold(?:en)? dashed|purple dashed|proj(?:ection)?\s*n[- ]?y|forecast line)\b", re.I),
        ("Seasonal Projection on Price Chart", "Chart Range (Current Price Chart)"),
    ),
    (
        re.compile(
            r"\b(?:fourth|4th)\s+(?:lower[- ]viewer\s+)?(?:window|panel|dot)\b|"
            r"\b(?:window|panel|dot)\s+(?:number\s+)?(?:four|4|fourth|4th)\b",
            re.I,
        ),
        (
            "AI Scores (AIS, Win%, PredR, PMFE)",
            "Lower Panel Views (below the Gain-Loss Bar Chart)",
        ),
    ),
    (
        re.compile(
            r"\b(?:ai scores?|ai)\s+(?:window|panel|dot)\b|"
            r"\b(?:ai score|ai columns?|\bais\b|predr|pmfe|win probability|machine learning scor)\w*\b|"
            r"\b(?:score|scoring)\b.{0,40}\b(?:u\.?s\.? stocks?|etfs?|indices?|futures?|commodit\w*|"
            r"forex|currenc\w*|crypto\w*|government bonds?|international stocks?)\b|"
            r"\b(?:u\.?s\.? stocks?|etfs?|indices?|futures?|commodit\w*|forex|currenc\w*|crypto\w*|"
            r"government bonds?|international stocks?)\b.{0,40}\b(?:score|scoring)\b",
            re.I,
        ),
        ("AI Scores (AIS, Win%, PredR, PMFE)",),
    ),
    (
        re.compile(
            r"\b(?:collapse|collapsing|hide|hiding|show|reopen|restore|open|opening|unhide|bring\s+back)\b.{0,35}"
            r"\b(?:left side|left panel|side panel|sidebar|opportunity panel|opportunity table and tara|opportunity table)\b|"
            r"\b(?:left side|left panel|side panel|sidebar|opportunity panel|opportunity table and tara|opportunity table)\b.{0,35}"
            r"\b(?:collapse|collapsing|hide|hiding|show|reopen|restore|open|opening|unhide|bring\s+back|gone)\b|"
            r"\bwhere (?:did|is|has)\b.{0,35}\b(?:left side|left panel|side panel|sidebar|opportunity panel|opportunity table)\b",
            re.I,
        ),
        ("Desktop Left Panel Collapse",),
    ),
    (
        re.compile(
            r"\b(?:sort by|sort(?:ing)? (?:by|on|with|a|an|the|hidden)|hidden column|"
            r"opportunity table|opp table|filter syntax|required winning years|\bavgp\b|\btwa\b|"
            r"expand(?:ed)? (?:table|view))\b",
            re.I,
        ),
        ("The Opportunity Table (Left Panel)",),
    ),
    (
        re.compile(r"\b(?:sharpe|risk[- ]adjusted|what makes (?:a )?strong pattern|pattern quality)\b", re.I),
        ("What Makes a Strong Pattern", "Key Concepts and Definitions"),
    ),
    (
        re.compile(r"\b(?:seasonality|seasonal patterns?|seasonal trading|what is a wave|what is an opportunity)\b", re.I),
        ("What is TradeWave", "Key Concepts and Definitions"),
    ),
    (
        re.compile(r"\b(?:trend chart|seasonal trend line)\b", re.I),
        ("Trend Chart Details (Slide 1, Lower Panel)",),
    ),
    (
        re.compile(r"\b(?:trend long|trend short|trend score|\btl\b|\bts\b|trend alignment)\b", re.I),
        ("Trend Long / Trend Short Scores (TL / TS columns in Opportunity Table)", "Trend Alignment (Pattern Details Table)"),
    ),
    (
        re.compile(r"\b(?:gain[- ]loss|bar chart|year[- ]by[- ]year|green bars?|red bars?|bar colors?)\b", re.I),
        ("Gain-Loss Bar Chart (Top Right, Wave Viewer)", "Current Year Bar: Three Possible States"),
    ),
    (
        re.compile(r"\b(?:wave stats|wave info|wave detail|wave profit loss|pattern stats|pattern details|stats (?:view|slide|panel)|lower panel|cumulative return chart)\b", re.I),
        ("Lower Panel Views (below the Gain-Loss Bar Chart)",),
    ),
    (
        re.compile(r"\b(?:weekly price chart|weekly chart)\b", re.I),
        ("Weekly Price Chart",),
    ),
    (
        re.compile(r"\b(?:earnings date|earnings marker|earnings on (?:the )?chart)\b", re.I),
        ("Earnings Dates on Price Chart",),
    ),
    (
        re.compile(r"\b(?:price levels?|support|resistance)\b", re.I),
        ("Price Levels on Price Chart",),
    ),
    (
        re.compile(r"\b(?:price chart|current price chart|historical price chart)\b", re.I),
        ("Chart Range (Current Price Chart)", "Lower Panel Views (below the Gain-Loss Bar Chart)"),
    ),
    (
        re.compile(r"\b(?:mfe|mae|maximum favorable|maximum adverse|drawdown|excursion)\b", re.I),
        ("Key Concepts and Definitions", "Lower Panel Views (below the Gain-Loss Bar Chart)"),
    ),
    (
        re.compile(
            r"(?:\b(?:max(?:imum)?|high(?:s|est)?|best)\b.{0,40}"
            r"\b(?:min(?:imum)?|low(?:s|est)?|worst)\b|"
            r"\b(?:min(?:imum)?|low(?:s|est)?|worst)\b.{0,40}"
            r"\b(?:max(?:imum)?|high(?:s|est)?|best)\b).{0,40}"
            r"\b(?:each|every|per[- ]|year[- ]by[- ]year)",
            re.I,
        ),
        ("Key Concepts and Definitions", "Lower Panel Views (below the Gain-Loss Bar Chart)"),
    ),
    (
        re.compile(r"\b(?:twr|tradewave ratio)\b", re.I),
        ("Key Concepts and Definitions",),
    ),
    (
        re.compile(r"\b(?:pe cycle|presidential election cycle|midterm years?|pre[- ]election|post[- ]election|pe\+?[0-3])\b", re.I),
        ("Key Concepts and Definitions", "Understanding Years: A Common Point of Confusion"),
    ),
    (
        re.compile(r"\b(?:lookback|data depth|years setting|how many years|partial years|consecutive years)\b", re.I),
        ("Understanding Years: A Common Point of Confusion",),
    ),
    (
        re.compile(r"\b(?:calendar days?|holding days?|pattern length|start date|end date|date range|entry date|exit date)\b", re.I),
        ("Key Concepts and Definitions", "Wave Viewer Header Banner (above the Gain-Loss Bar Chart)"),
    ),
    (
        re.compile(r"\b(?:securities group|market group|dow 30|nasdaq 100|s&p 500|russell|wilshire|etfs?|indices|futures|commodit|forex|currenc|crypto|government bonds?)\w*\b", re.I),
        ("Securities Groups (Markets) Explained",),
    ),
    (re.compile(r"\bwatchlist\b", re.I), ("Watchlist",)),
    (re.compile(r"\bportfolio(?: manager)?\b|\breport(?:s|ing)?\b", re.I), ("Portfolio Manager (Popup Window)",)),
    (re.compile(r"\bportfolios?\b|\bmy\s+(?:\w+\s+)?lists?\b|\bsaved\s+(?:patterns?|setups?|waves?)\b"
                r"|\bsave\s+(?:this|it|that)\b", re.I),
     ("Tara and the User's Saved Lists (Portfolios)",)),
    (re.compile(r"\bsettings?\b", re.I), ("Settings Window",)),
    (re.compile(r"\bbest waves?\b", re.I), ("Best Waves Selector (Desktop Only)",)),
    (re.compile(r"\bmonths?\b.*\bquarters?\b|\bmonths?\s*&\s*qtrs?\b|\bseason grouping\b", re.I), ("Months & Qtrs (Time Grouping)",)),
    # The Analysis menu's own actions had NO route, so "what does Compare Symbols do?"
    # loaded nothing and "what is Buy and Hold?" fell through to the weak lexical
    # fallback, which picked the unrelated MCP section and then blocked every other
    # section. Route each menu label to the section that actually documents it.
    (re.compile(r"\bcompare\s+symbols?\b|\bcompare\s+date\s+ranges?\b"
                r"|\banalysis\s+(?:menu|report|reports)\b"
                r"|\bcomparison\s+report\b", re.I), ("Interactive Analysis Reports",)),
    (re.compile(r"\bbuy\s*(?:&|and)\s*hold\b|\bbuy[- ]and[- ]hold\b", re.I),
     ("Interactive Analysis Reports", "How Trade Direction is Auto-Detected")),
    (re.compile(r"\byear\s+to\s+date\b|\bytd\b|\btoday\s+to\s+year\s+end\b"
                r"|\byear[- ]end\s+window\b", re.I), ("Months & Qtrs (Time Grouping)",)),
    # "Exclude Current Range" is the USER-FACING menu label; "Reverse Date Range" is the
    # legacy internal name kept as the ViewSpec value (Common.js:559) and the KB heading.
    # Users type what the menu says, so both must select the section.
    (re.compile(r"\breverse\s+date\s+range\b"
                r"|\bexclude\s+(?:the\s+)?current\s+range\b"
                r"|\bexclusion\s+(?:report|model)\b"
                r"|\bexclude\s+(?:this|the|that)\s+(?:date\s+)?range\b"
                r"|\bdates?\s+outside\b", re.I), ("Reverse Date Range",)),
    (re.compile(r"\bdrag(?:ging)?\b.*\b(?:window|trend chart)\b", re.I), ("Interactive Window Dragging on Trend Chart",)),
    (re.compile(r"\bdark mode\b|\blight mode\b|\btheme\b", re.I), ("Dark Mode / Light Mode",)),
    (re.compile(r"\b(?:green|red) square\b|\bdirection indicator\b", re.I), ("The Green or Red Square (Direction Indicator)", "How Trade Direction is Auto-Detected")),
    (re.compile(r"\b(?:how is|how does).*\b(?:trade )?direction\b|\bauto[- ]detect(?:ed|ion)?\b.*\bdirection\b", re.I), ("How Trade Direction is Auto-Detected",)),
    (re.compile(r"\bactive indicator\b|\bactive trade\b", re.I), ("ACTIVE Indicator (Top Banner)", "Current Year Bar: Three Possible States")),
    (re.compile(r"\breal[- ]time price column\b|\bprice column\b", re.I), ("Real-Time Price Column in Opportunity Table",)),
    (re.compile(r"\bstart date (?:nudge )?arrows?\b", re.I), ("Start Date Nudge Arrows (Desktop Only)",)),
    (re.compile(r"\bdownload\b|\bexport\b", re.I), ("Download Controls (Wave Viewer)",)),
    (re.compile(r"\bmobile\b|\bdesktop layout\b|\bphone\b|\btablet\b", re.I), ("Mobile vs Desktop Layout",)),
    (re.compile(r"\blumber\b|\blbr\b|\blb contract\b", re.I), ("Lumber Futures: LB to LBR Transition",)),
    (re.compile(r"\bdata source\b|\bdata provider\b|\bhow often.*update|\bintraday\b|\beod\b", re.I), ("Data Source and Frequency",)),
    (re.compile(r"\bnews room\b|\bseasonalmarketnews\b", re.I), ("TradeWave News Room (seasonalmarketnews.com)",)),
    (re.compile(r"\bwho uses\b|\bendorsement\b|\bnotable users?\b", re.I), ("Notable Users and Endorsements",)),
    (re.compile(r"\baccount\b|\bprofile\b|\bpassword\b", re.I), ("Account & Profile",)),
    (
        re.compile(r"\b(?:getting started|new here|teach me|tour|how (?:do|can) i use tradewave|help me use)\b", re.I),
        ("Getting Started (First-Time User)", "Teach Me How to Use TradeWave (New User Learning Path)"),
    ),
    (
        re.compile(r"\b(?:what is tradewave|what does tradewave do|how can tradewave help|why (?:use|should i use) tradewave|what can (?:tara|you) do)\b", re.I),
        ("What is TradeWave", "How Can TradeWave Help Me Trade"),
    ),
)


_STOPWORDS = {
    "about", "after", "also", "does", "from", "have", "help", "into", "just",
    "looking", "more", "show", "that", "their", "there", "these", "this", "those",
    "trade", "tradewave", "what", "when", "where", "which", "with", "would", "your",
}


def _fallback_heading(message: str, sections: Mapping[str, str]) -> str:
    """Return one likely section for an unclassified knowledge question, or ``""``."""

    if not re.search(r"\b(?:what|how|why|where|explain|define|help|can|does|is)\b", message, re.I):
        return ""
    tokens = {
        token for token in re.findall(r"[a-z0-9+]+", message.lower())
        if len(token) >= 3 and token not in _STOPWORDS
    }
    if not tokens:
        return ""

    best_heading = ""
    best_score = 0
    for heading, section in sections.items():
        heading_words = set(re.findall(r"[a-z0-9+]+", heading.lower()))
        lead_words = set(re.findall(r"[a-z0-9+]+", section[:1200].lower()))
        score = 5 * len(tokens & heading_words) + len(tokens & lead_words)
        if score > best_score:
            best_heading, best_score = heading, score
    return best_heading if best_score >= 5 else ""


def select_topic_knowledge(message: Any, sections: Mapping[str, str]) -> KnowledgeSelection:
    """Select only the complete KB sections relevant to this user turn."""

    text = str(message or "").strip()
    selected = []
    for pattern, headings in _TOPIC_ROUTES:
        if pattern.search(text):
            for heading in headings:
                if heading in sections and heading not in selected:
                    selected.append(heading)
            # The MCP section is intentionally self-contained. General TradeWave and pricing
            # routes would repeat its facts and waste tokens on connected-AI questions.
            if "TradeWave in ChatGPT and Claude (MCP)" in selected:
                break
            if len(selected) >= MAX_TOPIC_SECTIONS:
                break

    # A specific-year request is answered from live row data, not generic product documentation.
    # Avoid adding a weak lexical KB match merely because that row question contains "pattern".
    is_specific_year_question = bool(
        re.search(r"\b(?:19|20)\d{2}\b", text)
        and re.search(r"\b(?:this|it|pattern|setup|window|year|perform|return)\b", text, re.I)
    )
    is_tara_provider_identity_question = bool(
        re.search(
            r"\b(?:is\s+tara\s+(?:using|running on|running with|powered by)|"
            r"does\s+tara\s+use)\s+(?:chatgpt|claude)\b",
            text,
            re.I,
        )
    )
    if not selected and not is_specific_year_question and not is_tara_provider_identity_question:
        fallback = _fallback_heading(text, sections)
        if fallback:
            selected.append(fallback)

    accepted = []
    chunks = []
    total = 0
    for heading in selected:
        section = str(sections.get(heading) or "").strip()
        if not section:
            continue
        if chunks and total + len(section) > MAX_TOPIC_KNOWLEDGE_CHARS:
            continue
        chunks.append(section)
        accepted.append(heading)
        total += len(section)
        if len(chunks) >= MAX_TOPIC_SECTIONS:
            break

    if not chunks:
        return KnowledgeSelection((), "")
    selected_text = (
        "=== SELECTED TRADEWAVE KNOWLEDGE FOR THIS QUESTION ===\n"
        "Use these product facts for the current topic. Do not infer omitted product details.\n"
        + "\n\n".join(chunks)
    )
    return KnowledgeSelection(tuple(accepted), selected_text)


_OPPORTUNITY_ROWS_RE = re.compile(
    r"\b(?:opportunity table|opp table|table rows?|top (?:opportunities|setups|rows)|"
    r"best (?:opportunities|setups)|strongest setups|rank(?:ed|ing)?|where does .* rank|"
    r"which (?:stocks?|setups?|opportunities)|scan|screen(?:ing)?|what(?:'s| is) available|"
    r"(?:load|open|select|pull up|show(?: me)?) (?:the )?"
    r"(?:top|first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|"
    r"#?\d{1,2}(?:st|nd|rd|th)?) (?:one|row|item|setup|opportunity|pick))\b",
    re.I,
)


def research_capability_reply(message: Any) -> str:
    """Keep unsupported operations from being rewritten into an unrelated scan/load.

    These are capability facts, not market answers. Run before investment guidance
    and view shortcuts, including when a report or a pattern is already loaded.
    """
    text = str(message or "")
    if re.search(r"\bdetrend(?:ed|ing)?\b", text, re.I):
        return (
            "I can't create a detrended year-by-year chart with Tara's current tools. "
            "I can show the supported Trend Chart or yearly return bars instead, "
            "but those are not a detrended chart."
        )
    if (re.search(r"\b(?:filter out|exclude|avoid|remove)\b", text, re.I)
            and re.search(r"\bearnings\b", text, re.I)):
        return (
            "I can't apply an earnings-exclusion filter with Tara's current tools. "
            "I can help inspect supplied earnings dates for named candidates, but "
            "an estimated or missing date does not establish that a setup is earnings-free. "
            "Nearest thing I can do: ask for the scan itself (for example \"best S&amp;P 500 "
            "setups for the next month\") and I will list the candidates; then open the Price "
            "Chart for any of them, where the E markers show its past earnings dates and the "
            "estimated next one."
        )
    if (re.search(r"\b(?:add|create|save|schedule|set|put)\b", text, re.I)
            and re.search(r"\b(?:calendar(?!\s+days?\b)|reminders?)\b", text, re.I)):
        return (
            "I can't create calendar events or entry/exit reminders directly. "
            "With the pattern loaded, click Remind me in the Gain-Loss Bar Chart toolbar: "
            "it saves the pattern and adds Google Calendar reminders for its start and end "
            "dates. I can help research the setup and verify its dates first: ask me to find "
            "or load the setup and I will put it on the chart with its exact entry and exit dates."
        )
    return ""


def needs_yearly_results(message: Any) -> bool:
    """Whether row-level yearly results can materially answer this turn."""

    text = str(message or "")
    per_year_scope = re.search(
        r"\b(?:each|every)\s+(?:completed\s+|historical\s+)?year\b|"
        r"\bper[- ]year\b|\byear[- ]by[- ]year\b|"
        r"\bfor\s+(?:all|the)\s+(?:completed\s+|historical\s+)?years\b",
        text,
        re.I,
    )
    path_extremes = re.search(
        r"\b(?:mfe|mae|maximum favorable|maximum adverse|drawdown|excursion)\b|"
        r"(?:\b(?:max(?:imum)?|high(?:s|est)?|best)\b.{0,40}"
        r"\b(?:min(?:imum)?|low(?:s|est)?|worst)\b)|"
        r"(?:\b(?:min(?:imum)?|low(?:s|est)?|worst)\b.{0,40}"
        r"\b(?:max(?:imum)?|high(?:s|est)?|best)\b)",
        text,
        re.I,
    )
    # Failed-year questions need actual annual receipts, even without a numeric year.
    if re.search(r"\b(?:exact|which) years\b.{0,100}\b(?:failed|lost|loss|lose)\b", text, re.I):
        return True
    if per_year_scope and path_extremes:
        return True
    if re.search(
        r"\b(?:19|20)\d{2}\b|\byear[- ]by[- ]year\b|\b(?:best|worst) year\b|"
        r"\boutliers?\b|\b(?:green|red) bars?\b|\bbar chart\b",
        text,
        re.I,
    ):
        return True
    metric = re.search(
        r"\b(?:median|standard deviation|std\.? dev|mfe|mae|drawdown|excursion)\b",
        text,
        re.I,
    )
    if not metric:
        return False
    definition = re.search(r"\b(?:what is|what does|define|explain|how does .* work)\b", text, re.I)
    loaded_reference = re.search(
        r"\b(?:this|it|its|pattern|setup|window|year|what was|how did|which year)\b",
        text,
        re.I,
    )
    return bool(loaded_reference and not definition)


# A request to see the LOADED pattern from the other side. Direction is DETERMINED by the
# appserver from the win/loss split (ecosystem invariant 0C), so this needs a structured
# what-if answer rather than a two-sentence view-command reply (defect TW-R14-01).
#
# People phrase this many ways ("what if I shorted this", "bet against it", "the other
# way", "make it bearish"), so match on INTENT, not on one sentence shape. Coverage is
# measured by test_direction_flip_detector_covers_natural_phrasings.

# "long to short" / "short to long".
_DIR_SWAP_RE = re.compile(
    r"\b(?:long|short|bullish|bearish)\b[^.?!]{0,25}?\b(?:to|into|for)\b"
    r"[^.?!]{0,25}?\b(?:short|long|bearish|bullish)\b",
    re.I,
)

# An explicit flip verb aimed at the direction or at the loaded thing.
_DIR_VERB_RE = re.compile(
    r"\b(?:switch|flip|invert|convert|change|swap|reverse)\b[^.?!]{0,40}?"
    r"\b(?:direction|trade|side|it|this|that|pattern|setup)\b",
    re.I,
)

# "the other way", "opposite direction", "short side".
_DIR_OTHER_RE = re.compile(
    r"\b(?:the\s+)?(?:other|opposite|reverse|inverse)\s+(?:the\s+)?"
    r"(?:way|direction|side|version|trade)\b"
    r"|\b(?:short|long|bearish|bullish)\s+(?:side|version)\b",
    re.I,
)

# A direction word applied to the LOADED thing: "short this", "this but short",
# "shorted it", "go short here", "bet against it", "sold it short".
_DIR_APPLY_RE = re.compile(
    r"\b(?:short|shorts|shorted|shorting|long|bearish|bullish)\b[^.?!]{0,20}?"
    r"\b(?:it|this|that|here|instead|the\s+pattern|the\s+setup|the\s+trade)\b"
    r"|\b(?:it|this|that|the\s+pattern|the\s+setup|the\s+trade)\b[^.?!]{0,20}?"
    r"\b(?:short|shorted|shorting|long|bearish|bullish)\b"
    r"|\bbet(?:ting)?\s+against\b"
    r"|\bsell(?:ing)?\s+(?:it\s+)?short\b|\bsold\s+(?:it\s+)?short\b"
    r"|\bgo(?:ing)?\s+(?:the\s+other\s+way|short|long)\b"
    r"|\bmake\s+it\s+(?:short|long|bearish|bullish)\b"
    # "... as a short", with no this/it pronoun (e.g. an explicit-date request)
    r"|\bas\s+(?:a\s+|the\s+)?(?:short|long|bearish|bullish)\b"
    r"|\b(?:shorted|shorting)\s+[A-Z]{1,6}\b"
    r"|\b(?:long|short)\s+or\s+(?:short|long)\b"
    # plain buy/sell wording, with no "short" anywhere in the sentence
    r"|\b(?:sell|selling|sold)\b[^.?!]{0,30}?\binstead\s+of\s+(?:buy|buying)"
    r"|\b(?:buy|buying|bought)\b[^.?!]{0,30}?\binstead\s+of\s+(?:sell|selling)",
    re.I,
)

# A bare "reverse it" is ambiguous: TradeWave also has the Exclude Current Range action
# (legacy internal name: Reverse Date Range), so a reverse request that names
# dates/window/range is NOT a direction flip.
_DIR_DATE_RE = re.compile(
    r"\bdate\s*range\b|\bdates?\b|\bwindow\b|\bcalendar\b|\bduration\b|\bdays?\b",
    re.I,
)
_DIR_BARE_REVERSE_RE = re.compile(
    r"\b(?:reverse|invert|flip)\b[^.?!]{0,15}?\b(?:it|this|that|the\s+trade)\b"
    r"|\b(?:reverse|invert|flip)\s+(?:it|this|that)\b"
    r"|\b(?:trade|pattern|setup|it|this|that)\b[^.?!]{0,20}?"
    r"\b(?:reversed|inverted|flipped)\b",
    re.I,
)

# A screen for setups that ALREADY determine that way is an ordinary scan, not a flip.
_DIRECTION_SCAN_RE = re.compile(
    r"\b(?:find|scan|search|screen|list|any|some|best|top|which)\b[^.?!]{0,40}?"
    r"\b(?:short|long|bearish|bullish)\b[^.?!]{0,30}?"
    r"\b(?:setups?|patterns?|opportunit\w+|trades?|stocks?|names?|tickers?|ideas?|plays?)\b",
    re.I,
)

# A definition or a "why is it labelled this" question is answered elsewhere.
_DIRECTION_DEFINE_RE = re.compile(
    r"\bwhat\s+(?:is|are|does)\b[^.?!]{0,30}?\b(?:short|long|direction)\b"
    r"|\bwhy\s+(?:is|are)\b[^.?!]{0,30}?\b(?:short|long)\b"
    r"|\b(?:short|long)\b\s+mean\b",
    re.I,
)


# Turns that mention a direction word without asking for the other side. The flip reply
# has a fixed shape, so a false match answers a different question entirely: a PE-cycle
# change ("flip this to pe+3"), a metric or hedging question about a short, "how does it
# decide long or short", a report that the label changed, an advice question, or "long"
# used as a duration ("why does it hold so long").
_DIR_NOT_FLIP_RE = re.compile(
    r"\bpe\s*\+?\s*[0-3]\b|\b(?:election|midterm)\b"
    r"|\b(?:mfe|mae|hedg\w*|stops?|std\.?\s*dev\w*|volatil\w*|intraday|closes?)\b"
    r"|\bhow\s+(?:does|do|is|are|did)\b[^.?!]{0,40}"
    r"\b(?:decide\w*|determin\w*|detect\w*|pick\w*|choose\w*|label\w*|know)\b"
    r"|\bwhy\s+(?:does|did|is|are|has|would)\b[^.?!]{0,40}"
    r"\b(?:say|show\w*|label\w*|flip\w*|chang\w*|switch\w*|turn\w*)\b"
    r"|\b(?:flipped|changed|switched|turned)\s+to\s+(?:short|long)\b"
    r"|\b(?:what(?:'s|s|\s+is)|which\s+is)\s+better\b"
    r"|^\s*(?:so\s+)?should\s+i\b"
    r"|\b(?:so|too|how|as|that)\s+long\b|\blong(?:er)?[-\s]+(?:term|time|window|hold|period)\b",
    re.I,
)


# A knob change aimed at the loaded pattern: "change it to 45 days", "switch this to 20
# years", "make the pattern 60 days long". The flip verbs above ("change ... it") match
# these too, and the flip reply then answered a days request with a long-versus-short
# what-if (2026-12-05). With a duration or lookback value and no direction word, the
# turn is a view command, not a flip.
_DIR_KNOB_VALUE_RE = re.compile(
    r"\b\d{1,3}\s*-?\s*(?:calendar\s+|trading\s+)?(?:days?|weeks?|months?|years?|yrs?)\b"
    r"|\b(?:days?|years?|weeks?|months?|lookback|duration|hold(?:ing)?\s+period)\s+"
    r"(?:to|at|of|=)\s*\d{1,3}\b",
    re.I,
)
# "45 days long" is a length, not the long side.
_DIR_LENGTH_LONG_RE = re.compile(
    r"\b\d{1,3}\s*-?\s*(?:calendar\s+|trading\s+)?(?:days?|weeks?|months?|years?)\s+long\b",
    re.I,
)
_DIR_WORD_RE = re.compile(
    r"\b(?:short|shorts|shorted|shorting|long|bearish|bullish|direction|side|opposite|"
    r"other\s+way|bet(?:ting)?\s+against|buy(?:ing)?|bought|sell(?:ing)?|sold|"
    r"revers\w*|invert\w*|flip\w*)\b",
    re.I,
)


def is_direction_flip_request(message: Any) -> bool:
    """Whether the turn asks to see the LOADED pattern in the opposite direction."""

    text = str(message or "").strip()
    if not text:
        return False
    if _DIR_KNOB_VALUE_RE.search(text) and not _DIR_WORD_RE.search(
            _DIR_LENGTH_LONG_RE.sub(" ", text)):
        return False
    if _DIR_NOT_FLIP_RE.search(text) and not _DIR_SWAP_RE.search(text):
        return False
    if _DIRECTION_SCAN_RE.search(text):
        return False
    # Strong, unambiguous intent outranks the definition guard.
    if _DIR_SWAP_RE.search(text) or _DIR_VERB_RE.search(text) or _DIR_OTHER_RE.search(text):
        return True
    if _DIRECTION_DEFINE_RE.search(text):
        return False
    if _DIR_APPLY_RE.search(text):
        return True
    # "reverse it" only counts when the turn is not about the date range.
    if _DIR_BARE_REVERSE_RE.search(text) and not _DIR_DATE_RE.search(text):
        return True
    return False


def needs_opportunity_rows(message: Any) -> bool:
    """Whether the model needs actual on-screen opportunity rows in its prompt."""

    text = str(message or "")
    definition = re.search(
        r"\b(?:what is|explain|how does) (?:the )?(?:opportunity|opp) table\b",
        text,
        re.I,
    )
    if definition and not re.search(r"\b(?:my|current|top|row|rank)\b", text, re.I):
        return False
    return bool(_OPPORTUNITY_ROWS_RE.search(text))


_PROMPT_STAT_KEYS = (
    "Trade Dir",
    "Num Winners",
    "Num Losers",
    "Percent Profitable",
    "Avg Profit - All",
    "Avg Profit",
    "Avg Loss",
    "Median Profit",
    "Annualized Return",
    "Cumulative Return",
    "Std Dev",
    "Sharpe Ratio",
    "Sharpe Ratio2",
    "Trend Long",
    "Trend Short",
    "Trend Long1",
    "Trend Short1",
    "Trend Score Available",
    "next_earnings_est",
    "days_to_earnings",
)


def allowlisted_prompt_stats(stats: Any) -> Iterable[Tuple[str, str]]:
    """Yield useful derived statistics only; raw price/volume fields never enter Tara's prompt."""

    if not isinstance(stats, Mapping):
        return ()
    cleaned = []
    for key in _PROMPT_STAT_KEYS:
        value = stats.get(key)
        if value in (None, "") or isinstance(value, (Mapping, list, tuple, set)):
            continue
        safe_value = re.sub(r"\s+", " ", str(value)).strip()[:100]
        if safe_value:
            cleaned.append((key, safe_value))
    return tuple(cleaned)


def segmented_system_blocks(stable_text: str, topic_text: str, dynamic_text: str):
    """Create Anthropic system blocks with one cache breakpoint after the stable prefix."""

    blocks = [
        {
            "type": "text",
            "text": str(stable_text or "").strip(),
            "cache_control": {"type": "ephemeral"},
        }
    ]
    if str(topic_text or "").strip():
        blocks.append({"type": "text", "text": str(topic_text).strip()})
    if str(dynamic_text or "").strip():
        blocks.append({"type": "text", "text": str(dynamic_text).strip()})
    return blocks


def prompt_segment_sizes(blocks: Any) -> Tuple[int, ...]:
    """Return per-block character counts for diagnostics and efficiency regression tests."""

    if isinstance(blocks, str):
        return (len(blocks),)
    if not isinstance(blocks, (list, tuple)):
        return ()
    return tuple(len(str(block.get("text") or "")) for block in blocks if isinstance(block, Mapping))
