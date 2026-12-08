"""Tara answer "format A": a validated, plain-text parts contract plus its HTML rendering.

A format-A answer is four short lines (lead, facts or rows, how, what_if), up to three
buttons and one disclaimer line. The server sends the parts as ``reply_parts`` and still
sends ``reply`` = ``parts_to_html(parts)``, so the fallback HTML, the audit log and the
chat history always say exactly what the parts say.

Every string is PLAIN TEXT. The client renders the strings as text nodes and bolds signed
percentages itself; ``parts_to_html`` escapes them and uses only the tags the client
sanitizer keeps (b, br, div, span).

Contract owner: docs (owner-approved 2026-12-03). Do not add keys or button kinds
without the matching client change in web-react/src/components/TaraFormatA.js.
"""

from __future__ import annotations

import html
import re
from typing import Any, Dict, List, Mapping, Optional

FORMAT_A = "A"
MAX_BUTTONS = 3
BUTTON_KINDS = frozenset({"ask", "cycle", "study", "popup"})
CYCLES = frozenset({"pe0", "pe1", "pe2", "pe3", "cons"})
# The data-action popup ids the client already opens (Chatbot.js handleRowClick).
KNOWN_POPUPS = frozenset({
    "open-sharpe-popup", "open-trend-popup", "open-seasonal-popup",
    "open-trendchart-popup", "open-barchart-popup", "open-projection-popup",
    "open-pecycle-popup", "open-mfemae-popup", "open-twr-popup",
    "open-watchlist-popup", "open-opptable-popup", "open-gettingstarted-popup",
    "open-daysout-popup", "open-years-popup", "open-filtering-popup",
    "open-aiscores-popup", "open-timingcheck-popup",
})

_TEXT_KEYS = ("lead", "facts", "how", "what_if", "disclaimer")
_MAX_TEXT = 600
_MAX_LABEL = 60
_MAX_PROMPT = 300
_MAX_ROWS = 25
_SYMBOL_RE = re.compile(r"^[A-Z0-9][A-Z0-9.^$=-]{0,14}$")
_EM_DASH = "\u2014"


class TaraReply(str):
    """A reply string that also carries its validated format-A parts.

    Builders that return a plain string keep their signature: callers that only use the
    text are unaffected, and any concatenation or rewrite yields a plain ``str`` that
    no longer carries parts (so a changed reply can never ship stale parts).
    """

    reply_parts: Optional[Dict[str, Any]] = None


def _clean_text(value: Any, *, limit: int = _MAX_TEXT) -> Optional[str]:
    """Return a stripped plain-text string, or None when it is not acceptable."""

    if not isinstance(value, str):
        return None
    text = re.sub(r"\s+", " ", value).strip()
    if not text or len(text) > limit:
        return None
    if "<" in text or ">" in text or _EM_DASH in text:
        return None
    return text


def _clean_button(raw: Any) -> Optional[Dict[str, str]]:
    if not isinstance(raw, Mapping):
        return None
    kind = raw.get("kind")
    label = _clean_text(raw.get("label"), limit=_MAX_LABEL)
    if kind not in BUTTON_KINDS or label is None:
        return None
    if kind == "ask":
        prompt = _clean_text(raw.get("prompt"), limit=_MAX_PROMPT)
        return {"kind": kind, "label": label, "prompt": prompt} if prompt else None
    if kind == "cycle":
        cycle = str(raw.get("cycle") or "").strip().lower()
        return {"kind": kind, "label": label, "cycle": cycle} if cycle in CYCLES else None
    if kind == "study":
        text = _clean_text(raw.get("text"), limit=_MAX_PROMPT)
        if not text:
            return None
        try:
            from study_question import is_study_question
        except Exception:  # pragma: no cover - the module ships with the appserver
            return None
        return {"kind": kind, "label": label, "text": text} if is_study_question(text) else None
    popup = str(raw.get("popup") or "").strip()
    return {"kind": kind, "label": label, "popup": popup} if popup in KNOWN_POPUPS else None


def _clean_row(raw: Any) -> Optional[Dict[str, str]]:
    if not isinstance(raw, Mapping):
        return None
    symbol = str(raw.get("symbol") or "").strip().upper()
    avg = _clean_text(raw.get("avg"), limit=20)
    detail = _clean_text(raw.get("detail"), limit=120)
    if not _SYMBOL_RE.match(symbol) or avg is None or detail is None:
        return None
    row = {"symbol": symbol, "avg": avg, "detail": detail}
    # Optional: the chat prompt that loads exactly this row (the client makes the row a
    # button). It is sent as the user's own words, so it is validated like any message.
    if raw.get("prompt") is not None:
        prompt = _clean_text(raw.get("prompt"), limit=_MAX_PROMPT)
        if prompt is None:
            return None
        row["prompt"] = prompt
    return row


def normalize_reply_parts(parts: Any) -> Optional[Dict[str, Any]]:
    """Validate a parts dict against the format-A contract; None when it is invalid.

    Fail closed: one bad field invalidates the whole answer, so the caller falls back to
    its ordinary HTML reply instead of shipping a partial card.
    """

    if not isinstance(parts, Mapping) or parts.get("format") != FORMAT_A:
        return None
    out: Dict[str, Any] = {"format": FORMAT_A}
    for key in _TEXT_KEYS:
        if parts.get(key) is None:
            continue
        text = _clean_text(parts.get(key))
        if text is None:
            return None
        out[key] = text
    if "lead" not in out or "disclaimer" not in out:
        return None
    raw_rows = parts.get("rows")
    if raw_rows is not None:
        if not isinstance(raw_rows, list) or not raw_rows or len(raw_rows) > _MAX_ROWS:
            return None
        rows = [_clean_row(row) for row in raw_rows]
        if any(row is None for row in rows):
            return None
        out["rows"] = rows
        shown = parts.get("rows_shown", len(rows))
        if isinstance(shown, bool) or not isinstance(shown, int) or not 1 <= shown <= len(rows):
            return None
        out["rows_shown"] = shown
    elif parts.get("rows_shown") is not None:
        return None
    if "facts" not in out and "rows" not in out:
        return None
    raw_buttons = parts.get("buttons") or []
    if not isinstance(raw_buttons, list) or len(raw_buttons) > MAX_BUTTONS:
        return None
    buttons = [_clean_button(button) for button in raw_buttons]
    if any(button is None for button in buttons):
        return None
    if buttons:
        out["buttons"] = buttons
    return out


def _esc(text: str) -> str:
    return html.escape(text, quote=False)


def parts_to_html(parts: Mapping[str, Any]) -> str:
    """Render validated parts as the fallback ``reply`` HTML (one string, no newlines).

    Buttons are not rendered: their actions exist only in the client's format-A view, and
    the fallback must not show a control that does nothing.
    """

    blocks: List[str] = ['<div class="tara-a-lead"><b>%s</b></div>' % _esc(parts["lead"])]
    if parts.get("facts"):
        blocks.append('<div class="tara-a-facts">%s</div>' % _esc(parts["facts"]))
    if parts.get("rows"):
        # One row per line, symbol first, so the row list reads like Tara's other lists.
        rows = "<br>".join(
            "<b>%s</b>: %s avg · %s" % (_esc(row["symbol"]), _esc(row["avg"]), _esc(row["detail"]))
            for row in parts["rows"]
        )
        blocks.append('<div class="tara-a-rows">%s</div>' % rows)
    if parts.get("how"):
        blocks.append('<div class="tara-a-how">%s</div>' % _esc(parts["how"]))
    if parts.get("what_if"):
        blocks.append('<div class="tara-a-whatif">%s</div>' % _esc(parts["what_if"]))
    blocks.append('<div class="tara-a-disclaimer">%s</div>' % _esc(parts["disclaimer"]))
    return '<div class="tara-a">' + "".join(blocks) + "</div>"


def reply_with_parts(parts: Any) -> Optional[TaraReply]:
    """Validate parts and return their HTML as a TaraReply carrying the parts, or None."""

    normalized = normalize_reply_parts(parts)
    if normalized is None:
        return None
    reply = TaraReply(parts_to_html(normalized))
    reply.reply_parts = normalized
    return reply


def reply_parts_of(reply: Any) -> Optional[Dict[str, Any]]:
    """The parts a builder attached to its reply, if any."""

    parts = getattr(reply, "reply_parts", None)
    return parts if isinstance(parts, dict) else None


def parts_matching_reply(parts: Any, reply: Any) -> Optional[Dict[str, Any]]:
    """Return parts only when the final reply text is still exactly their rendering.

    Post-processing (a verdict floor, an appended disclaimer, a model lead, markup
    normalization) changes the text; then the parts no longer describe what was sent and
    are dropped so the client shows the HTML reply.
    """

    normalized = normalize_reply_parts(parts)
    if normalized is None or not isinstance(reply, str):
        return None
    return normalized if str(reply) == parts_to_html(normalized) else None


def has_parts_disclaimer(reply: Any) -> bool:
    """Whether an HTML reply carries a non-empty format-A disclaimer line."""

    return bool(isinstance(reply, str) and re.search(
        r'<div class="tara-a-disclaimer">[^<]*\S[^<]*</div>', reply))
