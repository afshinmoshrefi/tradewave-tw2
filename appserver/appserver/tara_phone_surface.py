"""Tara on a phone held upright: which surface asked, and the wording that fits it.

The React client sends ``surface: "phone"`` (and ``screen_context.device``) when Tara is
open in the phone sheet. Desktop requests carry neither, and nothing in this module runs
for them, so desktop answers stay exactly as they were.

A phone answer differs in two ways only:

* WORDS. The knowledge base and the engine replies describe the desktop layout (left
  panel, lower panel, toolbar, Analysis menu, click). The phone has one chart carousel
  ("pages"), a down triangle in the top bar for the controls, and the table under the
  chat sheet.
* SHAPE. The sheet is about 390 pixels wide: short lines, short lists, no tables.

No function here calculates or changes a number. Every figure in a reply still comes from
the engine reply or the tool result it was built from.
"""

from __future__ import annotations

import datetime
import html
import re
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple

from tw_dateformat import format_date_range

from tara_answer_planner import PHONE_PAGE_LABELS, PHONE_PAGES, PHONE_TABLE_HINT
from tara_reply_parts import normalize_reply_parts, parts_to_html, reply_with_parts

PHONE = "phone"
DESKTOP = "desktop"

# Fallback only: a mention of the Analysis menu is normally named as the desktop app's
# right where it stands (``_name_desktop_menu``), so the answer never tells a phone user
# to open a menu and then, lines later, that the menu is not there.
ANALYSIS_MENU_NOTE = "The Analysis menu is on the desktop app."


def surface_of(body: Any, screen_context: Any = None) -> str:
    """Return ``"phone"`` only for an explicit phone request; anything else is desktop."""

    if isinstance(body, Mapping) and body.get("surface") == PHONE:
        return PHONE
    if isinstance(screen_context, Mapping) and screen_context.get("device") == PHONE:
        return PHONE
    return DESKTOP


# Phone portrait: Tara opens as a sheet over the opportunity table, and the chart
# carousel stays visible above her. The knowledge base describes the desktop layout,
# so these rules override its navigation directions for phone users. The page order is
# web-react/src/components/bottomSlides.js MOBILE_SLIDES (owner 2026-12-05).
PHONE_RULES = (
    "PHONE USER (these rules override the desktop layout in the knowledge base): "
    "The user is on a phone held upright and reads you in a sheet about 390 pixels wide. "
    "LAYOUT: one chart page shows at the top. The pages, in swipe order: bar chart, "
    "trend chart, Pattern Stats, AI Scores (U.S. stocks and ETFs only), price chart, "
    "Cumulative Return. The user swipes left or right on the chart to change the page. "
    "The down triangle in the top bar, beside the name of the security, opens the "
    "controls: start date, ticker, days, years, cycle filter, and Ask a Question. "
    "The opportunity table is below the chart. Your chat sheet covers the table and the "
    "chart stays visible above it; the X in your header closes the chat and shows the table. "
    "ANSWER FIRST: the phone changes how you word an answer, never what you do. A question "
    "(what is best today, today's pick, a scan, a comparison, how strong is this) is answered "
    "in words with its numbers from the read tools, exactly as on desktop. Being on a phone is "
    "never a reason to call update_view, to load a symbol, or to move the chart page. "
    "update_view is for the same requests as on desktop only: the user asks to load, show, "
    "open, pull up or change something. When you do use it: a pattern load, a date, days, "
    "years or cycle change, and MFE or MAE show on the bar chart page; bottom_slide moves the "
    "chart to that page (trend_chart is the trend chart page, wave_stats is the Pattern Stats "
    "page, ai_scores is the AI Scores page, price_chart is the price chart page) and is sent "
    "only when the user names that page; a market or list change updates the table under the "
    "chat, so add 'Tap the X to see the table.' "
    "PHONE WORDS ONLY: say 'the chart above', 'the trend chart page', 'the Pattern Stats "
    "page', 'the table below the chart', 'the down triangle in the top bar'. Say 'tap', "
    "never 'click'. Never say toolbar, left panel, right panel, lower panel, bottom tabs, "
    "slide, top right, hover, or dropdown. "
    "NOT ON THE PHONE (say once, in one short line, that it is on the desktop app): the "
    "Analysis menu (Buy & Hold, Compare Symbols, Exclude Current Range and its reports), "
    "hover tooltips, the 3M/6M/1Y price-chart range buttons, daily/weekly bars, earnings "
    "markers, the projection lines, and drawing a level. The price chart page itself is on "
    "the phone; only those price-chart tools are not. "
    "SHAPE: at most 3 short lines unless the user asks for detail. One idea per line, each "
    "line short enough to read at a glance. A list is at most 3 items, one per line. For a "
    "list a tool rendered, write its token with :3, for example [[TW_LIST_1:3]], on a line "
    "of its own with one short lead line above it. Never write a table, columns, or your "
    "own line with more than 3 values. No long paragraphs. Every number comes from the "
    "tool result or the loaded pattern, never from memory. "
    "ONLY in a turn where you called update_view, say in a few words what changed and that "
    "it shows on the chart above. In every other turn nothing is loading: never say "
    "something is on the chart, never say 'once it loads', and never tell the user to tap, "
    "check or wait for the chart. After a list, do not offer to pull one up: TradeWave "
    "makes each row a button, so end with the list."
)


# Said last in the prompt: the knowledge base and the tool rules above it are long and
# written for desktop, and the most recent instruction is the one the model keeps.
PHONE_FINAL_CHECK = (
    "PHONE FINAL CHECK (the user is on a phone; this overrides every layout and length rule "
    "above): answer the question itself in words with its numbers; a reply that only names "
    "a page or a chart status is never an answer. Do not call update_view unless the user "
    "asked to load, show or change something. At most 3 short lines unless detail was asked "
    "for; no table; a list is at most 3 items ([[TW_LIST_1:3]]). Phone words only: 'the chart above', 'page', 'tap', 'the down triangle "
    "in the top bar', 'the table below the chart'. Never say toolbar, panel, slide, hover, "
    "click, dropdown, or 'top right'. Never say 'tap the chart' or 'once it loads' unless you "
    "called update_view in this turn. Never send show_tooltips. Never point to a desktop-only "
    "control except to say once that it is on the desktop app."
)


def phone_actions(actions: Any) -> Tuple[List[Any], bool]:
    """Drop the tooltip switch from a phone turn's view actions.

    Guidance tooltips show on mouse hover, so on a phone the switch changes nothing the
    user can see. Returns ``(actions, dropped)``; every other field is left untouched.
    """

    kept: List[Any] = []
    dropped = False
    for action in actions if isinstance(actions, list) else []:
        spec = action.get("spec") if isinstance(action, Mapping) else None
        if isinstance(spec, Mapping) and "show_tooltips" in spec:
            dropped = True
            rest = {key: value for key, value in spec.items() if key != "show_tooltips"}
            if rest:
                kept.append({**action, "spec": rest})
            continue
        kept.append(action)
    return kept, dropped


def phone_rules(screen: Any = None) -> str:
    """The per-turn phone block: the fixed rules plus the page the user is looking at."""

    page = screen.get("phone_page") if isinstance(screen, Mapping) else None
    if page in PHONE_PAGES:
        return (
            PHONE_RULES
            + " For your information only (do not move it unless asked), the chart page "
              "showing right now: %s." % PHONE_PAGE_LABELS[page]
        )
    return PHONE_RULES


def phone_tooltip_reply() -> str:
    """Guidance tooltips need a mouse pointer, so a phone has nothing to switch."""

    return (
        "<b>Guidance tooltips are on the desktop app.</b> They show when a mouse pointer "
        "rests on a control.<br>On your phone, ask me what any chart or number means."
    )


_TAG_SPLIT = re.compile(r"(<[^>]*>)")
_CLICK_FORMS = {
    "click": "tap", "clicks": "taps", "clicked": "tapped", "clicking": "tapping",
}
_CLICK_RE = re.compile(r"\b(click(?:s|ed|ing)?)\b", re.I)
_LEFT_TABLE_RE = re.compile(r"\bLeft Opportunity Table\b")
_LEFT_PANEL_RE = re.compile(r"\b(t)he left panel\b", re.I)
_ANALYSIS_MENU_RE = re.compile(
    r"\bAnalysis\s*(?:&rarr;|\u2192|->|menu\b|,\s*then\b)", re.I)
_DESKTOP_APP_RE = re.compile(r"\bdesktop app\b", re.I)
# The first place an answer points at the Analysis menu ("open Analysis -> Buy & Hold",
# "the Analysis menu, above the chart"). Same forms as _ANALYSIS_MENU_RE.
_ANALYSIS_POINTER_RE = re.compile(
    r"(?:\b(?P<the>[Tt]he)\s+)?Analysis(?=\s*(?:&rarr;|\u2192|->|menu\b|,\s*then\b))")
# The comparison answer (tara_research) loads the stronger symbol and sends the user to
# the Analysis menu for the full report. On a phone the chart is "above", and the report
# is a desktop feature: say that, instead of an instruction nobody can follow there.
_COMPARE_REPORT_RE = re.compile(
    r"I am loading (?P<symbol>[^;<]{1,24}) in the Wave Viewer; open Analysis, then "
    r"Compare Symbols, for the full report\.")
_COMPARE_REPORT_PHONE = (
    r"I am loading \g<symbol> on the chart above. The full Compare Symbols report is on "
    r"the desktop app.")


def _tap(match: "re.Match[str]") -> str:
    word = match.group(1)
    tapped = _CLICK_FORMS[word.lower()]
    return tapped.capitalize() if word[:1].isupper() else tapped


def _name_desktop_menu(text: str) -> str:
    """Name the first Analysis-menu pointer in ``text`` as the desktop app's."""

    def named(match: "re.Match[str]") -> str:
        return ("The" if match.group("the") == "The" else "the") + " desktop app's Analysis"

    return _ANALYSIS_POINTER_RE.sub(named, text, count=1)


def phone_words(text: str) -> str:
    """Swap desktop-only wording for phone wording in one run of plain text."""

    text = _CLICK_RE.sub(_tap, text)
    text = _COMPARE_REPORT_RE.sub(_COMPARE_REPORT_PHONE, text)
    text = _LEFT_TABLE_RE.sub("Opportunity table", text)
    return _LEFT_PANEL_RE.sub(lambda m: m.group(1) + "he table below the chart", text)


def _phone_html(reply: str) -> str:
    # Only text between tags is reworded: attributes such as data-action stay intact.
    pieces = [
        piece if index % 2 else phone_words(piece)
        for index, piece in enumerate(_TAG_SPLIT.split(reply))
    ]
    out = "".join(pieces)
    # Said once, and where the menu is first named: an answer that already sends the user
    # to the desktop app is left alone.
    if _ANALYSIS_MENU_RE.search(out) and not _DESKTOP_APP_RE.search(out):
        for index in range(0, len(pieces), 2):          # text runs only, never a tag
            named = _name_desktop_menu(pieces[index])
            if named != pieces[index]:
                pieces[index] = named
                return "".join(pieces)
        out += "<br><br>" + ANALYSIS_MENU_NOTE
    return out


def _phone_parts(parts: Mapping[str, Any]) -> Optional[Dict[str, Any]]:
    """Reword format-A parts; None when nothing changed or the result is not valid."""

    out: Dict[str, Any] = dict(parts)
    for key in ("lead", "facts", "how", "what_if"):
        if isinstance(out.get(key), str):
            out[key] = phone_words(out[key])
    if isinstance(out.get("rows"), list):
        out["rows"] = [
            {**row, "detail": phone_words(row["detail"])}
            if isinstance(row, Mapping) and isinstance(row.get("detail"), str) else row
            for row in out["rows"]
        ]
    if isinstance(out.get("buttons"), list):
        # Only the visible label: a button's prompt is sent back as the user's own words.
        out["buttons"] = [
            {**button, "label": phone_words(button["label"])}
            if isinstance(button, Mapping) and isinstance(button.get("label"), str) else button
            for button in out["buttons"]
        ]
    spoken = " ".join(str(out.get(key) or "") for key in ("lead", "facts", "how", "what_if"))
    if _ANALYSIS_MENU_RE.search(spoken) and not _DESKTOP_APP_RE.search(spoken):
        for key in ("lead", "facts", "how", "what_if"):
            if isinstance(out.get(key), str) and _ANALYSIS_POINTER_RE.search(out[key]):
                out[key] = _name_desktop_menu(out[key])
                break
        else:
            target = "how" if out.get("how") else "facts"
            out[target] = (str(out.get(target) or "") + " " + ANALYSIS_MENU_NOTE).strip()
    return out if out != dict(parts) else None


def phone_surface_reply(reply: Any, reply_parts: Any = None) -> Tuple[Any, Any]:
    """Return ``(reply, reply_parts)`` reworded for a phone.

    A format-A answer is reworded in its parts and rendered again, so the parts and the
    HTML still say exactly the same thing (the format-A contract). When that is not
    possible the original answer is returned unchanged.
    """

    if not isinstance(reply, str) or not reply:
        return reply, reply_parts
    normalized = normalize_reply_parts(reply_parts) if reply_parts else None
    if normalized is not None and str(reply) == parts_to_html(normalized):
        changed = _phone_parts(normalized)
        if changed is None:
            return reply, reply_parts
        rendered = reply_with_parts(changed)
        if rendered is None:
            return reply, reply_parts
        return rendered, rendered.reply_parts
    reworded = _phone_html(str(reply))
    if reworded == str(reply):
        return reply, reply_parts
    return reworded, reply_parts


# ---------------------------------------------------------------------------
# Lists on a phone: short rows that load their exact pattern with one tap
# ---------------------------------------------------------------------------

LIST_TAP_HINT = "Tap a row to load it on the chart above."
ROW_FIELDS = ("symbol", "market", "entry_date", "days_out", "years", "pe_cycle")
_BR_SPLIT = re.compile(r"(<br\s*/?>)", re.I)
# The model's own closing offer after a list. On a phone every row is a button, so the
# offer is replaced by the hint above (and "tap the chart once it loads" was never true).
_LOAD_OFFER_RE = re.compile(
    r"(?:Want me to|Would you like me to|Do you want me to|Should I|Shall I|Want to see)\s+"
    r"(?:pull|load|put|open|show|bring|see)[^?<]{0,80}\?", re.I)
# A sentence that sends the user to a chart that is not loading anything.
_FALSE_CHART_RE = re.compile(
    r"(?:(?<=[.?!>])|^)\s*[^.?!<]*\b(?:"
    r"tap\s+(?:on\s+)?the\s+chart"
    r"|once\s+it\s+(?:has\s+)?load(?:s|ed)"
    r"|(?:when|after|as\s+soon\s+as)\s+(?:it|the\s+chart)\s+(?:has\s+)?load(?:s|ed)"
    r")\b[^.?!<]*[.!]?", re.I)


def row_load_payload(row: Mapping[str, Any]) -> Optional[Dict[str, Any]]:
    """The exact setup a tap sends back, or None when the row cannot name one."""

    if not isinstance(row, Mapping):
        return None
    cycle = row.get("pe_cycle") or "cons"
    if cycle == "cons" and not isinstance(row.get("years"), int):
        return None
    payload = {"symbol": row.get("symbol"), "market": row.get("market"),
               "entry_date": row.get("entry_date"), "days_out": row.get("days_out"),
               "pe_cycle": cycle}
    if isinstance(row.get("years"), int):
        payload["years"] = row["years"]
    return payload if all(payload.get(key) for key in ROW_FIELDS[:4]) else None


def _row_window(row: Mapping[str, Any]) -> str:
    try:
        start = datetime.date.fromisoformat(str(row["entry_date"]))
        end = datetime.date.fromisoformat(str(row["end_date"]))
    except (KeyError, ValueError):
        return ""
    return format_date_range(start, end)


def phone_row_html(row: Mapping[str, Any], prompt: Optional[str]) -> str:
    """One engine row laid out for a phone: two short lines, the market as a caption.

    Same engine values as the desktop row (record, average, Sharpe, AI figures), only
    arranged for a narrow sheet. With a prompt the row carries its exact setup as data
    attributes; the chat sends them back and the server validates and loads it.
    """

    esc = lambda value: html.escape(str(value), quote=True)
    direction = row.get("direction") or ""
    short = direction == "short"
    top = "<b>%s%s</b>%s" % (
        ("%d. " % row["rank"]) if row.get("rank") else "", esc(row["symbol"]),
        (" " + direction) if direction else "")
    window = _row_window(row)
    if window:
        top += " · %s (%d days)" % (esc(window), int(row["days_out"]))
    stats = []
    if isinstance(row.get("wins"), int) and isinstance(row.get("n"), int):
        stats.append(("fell %d/%d yrs" if short else "%d/%d yrs") % (row["wins"], row["n"]))
    if row.get("avg") is not None:
        stats.append(("short avg %+.1f%%" if short else "avg %+.1f%%") % row["avg"])
    if row.get("sharpe"):
        stats.append("Sharpe %s" % esc(row["sharpe"]))
    stats.extend(esc(extra) for extra in row.get("extras") or [])
    payload = row_load_payload(row) if prompt else None
    attributes = ""
    if payload:
        attributes = (
            ' data-tara-row="%d" data-symbol="%s" data-market="%s" data-entry="%s" '
            'data-days="%d" data-pe="%s"%s data-prompt="%s" role="button" tabindex="0"' % (
                int(row.get("rank") or 0), esc(payload["symbol"]), esc(payload["market"]),
                esc(payload["entry_date"]), int(payload["days_out"]), esc(payload["pe_cycle"]),
                (' data-years="%d"' % payload["years"]) if "years" in payload else "",
                esc(prompt)))
    return (
        '<div class="tara-row%s"%s><span class="tara-row-top">%s</span>'
        '<span class="tara-row-stats">%s</span>%s</div>' % (
            " tara-row-tap" if payload else "", attributes, top,
            " · ".join(stats) if stats else "historical candidate",
            ('<span class="tara-row-market">%s</span>' % esc(row["market_label"]))
            if row.get("show_market") and row.get("market_label") else ""))


def phone_no_action_cleanup(reply: Any) -> Any:
    """Remove a sentence that sends the user to a chart that is not loading anything."""

    if not isinstance(reply, str) or not reply:
        return reply
    pieces = _TAG_SPLIT.split(reply)
    cleaned = "".join(
        piece if index % 2 else _FALSE_CHART_RE.sub("", piece)
        for index, piece in enumerate(pieces))
    if cleaned == reply:
        return reply
    cleaned = re.sub(r"(?:\s*<br\s*/?>\s*){3,}", "<br><br>", cleaned)
    return re.sub(r"(?:\s*<br\s*/?>\s*)+$", "", cleaned.strip(), flags=re.I) or reply


def phone_list_reply(
    reply: Any, rows: Any, prompt_for: Callable[[Mapping[str, Any]], Optional[str]]
) -> Tuple[Any, List[Dict[str, Any]]]:
    """Re-lay the engine rows in a reply for a phone and make each one a one-tap load.

    ``rows`` maps an engine-rendered row line to its exact setup (tara_gateway keeps it
    for the request). Only a line that is EXACTLY an engine row is touched, so a row the
    model typed or changed is left as it is. Returns ``(reply, rows used in order)``.
    """

    if not isinstance(reply, str) or not isinstance(rows, Mapping) or not rows:
        return reply, []
    pieces = _BR_SPLIT.split(reply)
    used: List[Dict[str, Any]] = []
    out: List[str] = []
    skip_break = False
    for index, piece in enumerate(pieces):
        if index % 2:                                   # a <br>
            if skip_break:
                skip_break = False
                continue
            out.append(piece)
            continue
        row = rows.get(piece.strip())
        if not isinstance(row, Mapping):
            out.append(piece)
            skip_break = False
            continue
        row = dict(row, show_market=piece.strip().endswith("]"))
        prompt = prompt_for(row)
        row["prompt"] = prompt if row_load_payload(row) else None
        out.append(phone_row_html(row, row["prompt"]))
        used.append(row)
        skip_break = True                               # the row is a block: no <br> after it
    if not used:
        return reply, []
    text = "".join(out)
    if any(row.get("prompt") for row in used):
        last = text.rfind("</div>") + len("</div>")
        tail = _LOAD_OFFER_RE.sub("", text[last:])
        tail = re.sub(r"^(?:\s*<br\s*/?>\s*)+|(?:\s*<br\s*/?>\s*)+$", "", tail.strip(), flags=re.I)
        text = (text[:last] + '<div class="tara-row-hint">%s</div>' % LIST_TAP_HINT
                + (tail if tail else ""))
    text = re.sub(r"(?:\s*<br\s*/?>\s*)+(<div class=\"tara-row)", r"<br>\1", text, count=1)
    return text, used


def _chip(label: str, prompt: str, row: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    chip: Dict[str, Any] = {"label": label[:60], "prompt": prompt[:240]}
    payload = row_load_payload(row) if row else None
    if payload:
        chip["row"] = payload
    return chip


def phone_list_suggestions(used: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Cards that fit a list answer: load the first row, compare the top, the other side."""

    chips: List[Dict[str, Any]] = []
    first = next((row for row in used if row.get("prompt")), None)
    if first:
        chips.append(_chip("Load #%d" % (first.get("rank") or 1), first["prompt"], first))
    symbols: List[str] = []
    for row in used:
        if row["symbol"] not in symbols:
            symbols.append(row["symbol"])
    top = symbols[:3]
    if len(top) >= 2:
        chips.append(_chip(
            "Compare top %d" % len(top),
            "Compare %s and %s" % (", ".join(top[:-1]), top[-1])))
    sides = {row.get("direction") for row in used if row.get("direction")}
    if sides == {"long"}:
        chips.append(_chip("Short setups", "Show the best short setups entering now"))
    elif sides == {"short"}:
        chips.append(_chip("Long setups", "Show the best long setups entering now"))
    elif sides:
        chips.append(_chip("Only long setups", "Show only long setups entering now"))
    return chips[:3]


def phone_card_suggestions(
    cards: Any, reply: Any, current_view: Any,
    prompt_for: Callable[[Mapping[str, Any]], Optional[str]],
) -> List[Dict[str, Any]]:
    """"Load SYM" cards for the setups an answer talks about (a pick, compared symbols)."""

    if not isinstance(cards, Mapping) or not isinstance(reply, str):
        return []
    plain = re.sub(r"<[^>]*>", " ", reply)
    view = current_view if isinstance(current_view, Mapping) else {}
    loaded = (str(view.get("symbol") or "").upper(),
              str(view.get("entry_date") or view.get("start_date") or ""),
              str(view.get("days_out") or ""))
    chips: List[Dict[str, Any]] = []
    for symbol, row in cards.items():
        if not isinstance(row, Mapping) or not re.search(
                r"(?<![A-Za-z0-9])%s(?![A-Za-z0-9])" % re.escape(str(symbol)), plain):
            continue
        if (row["symbol"], row["entry_date"], str(row["days_out"])) == loaded:
            continue                                    # already on the chart
        prompt = prompt_for(row)
        if prompt and row_load_payload(row):
            chips.append(_chip("Load %s" % row["symbol"], prompt, row))
    return chips[:3]


__all__: List[str] = [
    "ANALYSIS_MENU_NOTE", "DESKTOP", "PHONE", "PHONE_FINAL_CHECK", "PHONE_RULES",
    "LIST_TAP_HINT", "PHONE_TABLE_HINT", "phone_actions", "phone_card_suggestions",
    "phone_list_reply", "phone_list_suggestions", "phone_no_action_cleanup",
    "phone_row_html", "phone_rules", "phone_surface_reply", "phone_tooltip_reply",
    "phone_words", "row_load_payload", "surface_of",
]
