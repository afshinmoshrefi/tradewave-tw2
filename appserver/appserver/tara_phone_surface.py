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

import re
from typing import Any, Dict, List, Mapping, Optional, Tuple

from tara_answer_planner import PHONE_PAGE_LABELS, PHONE_PAGES, PHONE_TABLE_HINT
from tara_reply_parts import normalize_reply_parts, parts_to_html, reply_with_parts

PHONE = "phone"
DESKTOP = "desktop"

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
    "When you change the chart, say in a few words what changed and that it shows on the "
    "chart above, because the user may be looking at the chat."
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
    "click, dropdown, or 'top right'. Never send show_tooltips. Never point to a desktop-only "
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
_ANALYSIS_MENU_RE = re.compile(r"\bAnalysis\s*(?:&rarr;|→|->|menu\b)", re.I)
_DESKTOP_APP_RE = re.compile(r"\bdesktop app\b", re.I)


def _tap(match: "re.Match[str]") -> str:
    word = match.group(1)
    tapped = _CLICK_FORMS[word.lower()]
    return tapped.capitalize() if word[:1].isupper() else tapped


def phone_words(text: str) -> str:
    """Swap desktop-only wording for phone wording in one run of plain text."""

    text = _CLICK_RE.sub(_tap, text)
    text = _LEFT_TABLE_RE.sub("Opportunity table", text)
    return _LEFT_PANEL_RE.sub(lambda m: m.group(1) + "he table below the chart", text)


def _phone_html(reply: str) -> str:
    # Only text between tags is reworded: attributes such as data-action stay intact.
    pieces = _TAG_SPLIT.split(reply)
    out = "".join(
        piece if index % 2 else phone_words(piece) for index, piece in enumerate(pieces)
    )
    # Said once: an answer that already sends the user to the desktop app needs no note.
    if _ANALYSIS_MENU_RE.search(out) and not _DESKTOP_APP_RE.search(out):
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


__all__: List[str] = [
    "ANALYSIS_MENU_NOTE", "DESKTOP", "PHONE", "PHONE_FINAL_CHECK", "PHONE_RULES",
    "PHONE_TABLE_HINT", "phone_actions", "phone_rules", "phone_surface_reply",
    "phone_tooltip_reply", "phone_words", "surface_of",
]
