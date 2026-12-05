"""Tara and the user's portfolios: read the saved lists, and offer an Add card.

Owner-approved scope (2026-12-05, "option A"):

  READ   "what's in my Swing list?", "which of my saved patterns start this week?",
         "is AAPL Dec 1 in any of my lists?". Answered here, in code, from the stored
         records (portfolio_access). No model call is made for these turns. The plain-text
         answer does stay in the chat history the app sends with later turns (it is the
         user's own data, and a follow-up may refer to it), so a later model turn can read
         what Tara printed. The stored records themselves are never put in a prompt.
  ADD    "add this to my Swing list" / "save this" / "add the second one to Swing".
         Tara NEVER saves. This module resolves the exact pattern, checks the plan and
         the engine, and returns a signed confirm token; the chat shows a card with Add
         and Cancel. Only a tap on Add calls /chatbot/portfolio_add, which verifies the
         token and then saves through the app's own /dr_report_publish route as the
         signed-in user, so the record is the one the + icon writes.
  NOT    delete, move, rename, create. Those get a short pointer to the Portfolio Manager.

Everything here is deterministic: a message either is one of these requests (and gets an
exact answer) or it is left to the normal chat path (classify returns None).

Security model
  * The user id comes only from the verified session token (the caller passes it in).
  * The confirm token is an HS256 JWT under a key derived from the app secret for this
    one purpose, with its own audience, so it can never act as a session token and a
    session token can never act as a confirm. It binds user + turn + exact pattern +
    list id + expiry (15 minutes) and carries a one-time id.
  * The engine values saved with the record (direction, Sharpe) are read from ChartData4
    by the server when the card is made, never taken from the browser or the model.
  * Plan market, date lock, duplicates and the saved-pattern cap are checked when the
    card is made AND again when Add is tapped; the publish route enforces them a third
    time (plus the per-day cap).
"""

import calendar
import datetime
import hashlib
import hmac
import html
import logging
import re
import time
import uuid
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple
from urllib.parse import quote

import jwt
import requests

import config
import portfolio_access as pa
from tw_dateformat import format_date_range

log = logging.getLogger(__name__)

CONFIRM_TTL_SECONDS = 15 * 60
CONFIRM_AUDIENCE = "tara-portfolio-add"
CONFIRM_ISSUER = "tw2-tara"
ROWS_DESKTOP = 10
ROWS_PHONE = 5
MAX_LISTED_ROWS = 10
READ_MAX_WORDS = 14          # a longer message is a research question, not a list lookup
PRICING = "tradewave.ai/pricing"

# A pattern Tara can load or save: the ViewSpec symbol (chatbot._validate_view_spec).
_SYMBOL_RE = re.compile(r"[A-Z0-9.\-]{1,15}")
# A symbol as the app stores it. The market lists go beyond the ViewSpec: 17 characters
# for some NIFTY indices, 28 for some crypto pairs, and "_" in two Russell names. Reads
# show every one of them; only the tap-to-load and add paths need the ViewSpec form.
_STORED_SYMBOL_RE = re.compile(r"[A-Z0-9._\-]{1,32}")
_MARKETS = frozenset(str(i) for i in range(17) if i not in (14, 15))
_SHARPE_RE = re.compile(r"-?(?:\d{1,6}(?:\.\d{1,4})?|inf|nan)")
_CYCLE_WORDS = {"pe0": "PE+0", "pe1": "PE+1", "pe2": "PE+2", "pe3": "PE+3"}


# ---------------------------------------------------------------------------
# Reading the message
# ---------------------------------------------------------------------------

_QUOTES = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"'})
_LISTWORD = r"(?:portfolios?|lists?)"
# Other features that use the same words. They stay with the normal chat path.
_OTHER_FEATURE_RE = re.compile(
    r"\bwatch[-\s]?lists?\b|\b(?:holdings?|scenarios?|import(?:ed|ing|s)?|csv|brokerage|"
    r"shares?|calendar|reminders?|alerts?|notes?|articles?|published\s+lists?|"
    r"securit(?:y|ies)\s+lists?|symbol\s+lists?)\b", re.I)
_ADVICE_RE = re.compile(
    r"\bshould\s+(?:i|we)\b|\bwhat\s+should\b|\bworth\b|\bgood\s+idea\b|\brecommend|"
    r"\b(?:is|are|which)\b[^?]{0,40}\b(?:best|better|safest|riskiest)\b|\b(?:buy|sell)\b", re.I)
_HOWTO_RE = re.compile(
    r"^\s*(?:(?:tara[,:]?\s+)?how\s+(?:do|does|can|could|would|should|to)\b|"
    r"where\s+(?:do|can|is|are)\b|what\s+is\s+(?:a|the)\s+portfolio|what\s+does\b|"
    r"explain\b|why\b)", re.I)
_NOUN = r"(?:patterns?|setups?|waves?|opportunit(?:y|ies)|trades?|ideas?)"
# "my list", "my Swing list", "my saved patterns". Not "my list of questions".
_LIST_PHRASE = (r"(?:my|the)\s+(?:[\w&'-]+\s+){0,3}?(?:" + _LISTWORD + r"\b(?!\s+of\b)"
                r"|saved\s+" + _NOUN + r"\b)")
_TOPIC_RE = re.compile(
    r"\bmy\s+(?:[\w&'-]+\s+){0,3}?" + _LISTWORD + r"\b(?!\s+of\b)"
    r"|\bsaved\s+" + _NOUN + r"\b"
    r"|\b(?:is|was)\s+(?:this|it|that)\b(?!\s+(?:week|month|year|weekend|quarter)\b)"
    r"[^?]{0,20}\bsaved\b"
    r"|\b(?:portfolios|lists)\s+(?:do|have|did)\s+i\b", re.I)
# "have I saved ...", "do I have AAPL saved": a topic only when what was saved is a
# pattern (see _saved_verb_topic). "I have saved up $5k" is not about the lists.
_SAVED_VERB_RE = re.compile(
    r"\b(?:i(?:'ve|\s+have)?|have\s+i|did\s+i|do\s+i\s+have)\b(?P<middle>[^?.!,;]{0,40}?)"
    r"\b(?:saved?|added)\b(?P<tail>[^?.!,;]*)", re.I)
_SAVED_TAIL_OK_RE = re.compile(
    r"(?:\s*\b(?:this|it|that|these|those|already|yet|so\s+far|before|here|now|one|any|"
    r"anything|something|in|to|on|into|my|the|all|of|" + _LISTWORD[3:-1] + r"|" + _NOUN[3:-1]
    + r")\b)*\s*", re.I)
_MY_LIST_NAME_RE = re.compile(r"((?:[\w&'-]+\s+){1,3}?)(?:list|portfolio)\b", re.I)
_GENERIC_LIST_WORDS = frozenset(
    "saved pattern patterns setup setups wave waves own current selected main default whole "
    "entire first other new trading trade stock stocks research tradewave portfolio list "
    "opportunity opportunities same right any all".split())
# A captured "name" with one of these in it is a clause, not a name
# ("the stocks on my list" is not a list called "stocks on my").
_NOT_NAME_WORDS = frozenset(
    "a an and are as at by do does for from have i in into is it me my of on or that the "
    "these this those to was were what which with your".split())
_POLITE = (r"(?:(?:hey\s+)?tara[,:]?\s+)?(?:please\s+)?(?:(?:can|could|would|will)\s+you\s+|"
           r"i\s+want\s+(?:you\s+)?to\s+|i(?:'d|\s+would)\s+like\s+(?:you\s+)?to\s+|let's\s+|"
           r"go\s+ahead\s+and\s+)?(?:please\s+)?(?:also\s+)?")
_MANAGE_RE = re.compile(
    r"^\s*" + _POLITE + r"(?:(delete|remove|erase|clear|empty|move|rename)\b"
    r"|(create|make|start|open|add)\s+(?:me\s+)?(?:a|another|one\s+more)\s+(?:new\s+)?"
    r"(?:[\w&'-]+\s+)?(?:portfolio|list)\b(?!\s+of\b))", re.I)
_ORDINAL_WORDS = {"first": 1, "top": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5,
                  "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10}
_OBJ_THIS = (r"(?:this|that|it|the\s+(?:current|loaded)(?:\s+(?:pattern|setup|wave|one|chart))?|"
             r"what(?:'s|\s+is)\s+(?:on\s+(?:the\s+)?(?:chart|screen)|loaded))"
             r"(?:\s+(?:pattern|setup|wave|one|trade|window|opportunity))?")
_OBJ_ORDINAL = (r"(?:the\s+)?(?:(?P<word>first|top|second|third|fourth|fifth|sixth|seventh|"
                r"eighth|ninth|tenth|last)|(?:#|number\s+|no\.?\s*|row\s+)(?P<num>\d{1,2})|"
                r"(?P<nth>\d{1,2})(?:st|nd|rd|th))"
                r"(?:\s+(?:one|row|pattern|setup|wave|result|pick))?")
_OBJ_SYMBOL = r"(?P<symbol>[A-Za-z][A-Za-z0-9.\-]{0,14})"
_ADD_RE = re.compile(
    r"^\s*" + _POLITE + r"(?P<verb>add|save|put|keep|store|copy|bookmark|track)\s+"
    r"(?:(?P<this>" + _OBJ_THIS + r")|(?P<ordinal>" + _OBJ_ORDINAL + r")|" + _OBJ_SYMBOL + r")"
    r"(?:\s+(?:pattern|setup|wave))?"
    r"(?:\s+(?:to|in|into|on|under|inside)\s+(?P<target>.+?))?"
    r"(?:\s+(?:please|for\s+me|for\s+later|too|as\s+well))*\s*[.!?]*\s*$", re.I)
_NO_TARGET_VERBS = frozenset(("save", "bookmark"))
_NOT_A_LIST_TARGET_RE = re.compile(
    r"\b(?:chart|screen|viewer|view|table|comparison|compare|study|trend|stats)\b", re.I)
_CONTAINS_RE = re.compile(
    r"^\s*(?:tara[,:]?\s+)?(?:is|are|was|were|do\s+i\s+have|did\s+i|have\s+i|am\s+i)\b"
    r"|\balready\s+(?:saved|in|on|there)\b", re.I)
# "this" / "that" as the pattern on the chart. Never "this week", "that month".
_THIS_RE = re.compile(
    r"\b(?:(?:this|that)(?!\s+(?:week|month|year|weekend|quarter|morning|afternoon|evening|"
    r"time|season|list|portfolio)\b)|it|the\s+(?:current|loaded)\s+(?:pattern|setup|wave|one))\b",
    re.I)
_WHEN_START_RE = re.compile(
    r"\b(?:start(?:s|ing|ed)?|begin(?:s|ning)?|enter(?:s|ing)?|entr(?:y|ies)|kick(?:s|ing)?\s+off|"
    r"open(?:s|ing)?\s+(?:up\s+)?(?:today|tomorrow|this|next|soon)|coming\s+up|upcoming|"
    r"due|soon|next\s+up)\b", re.I)
_WHEN_END_RE = re.compile(
    r"\b(?:end(?:s|ing)?|exit(?:s|ing)?|expir(?:e|es|ing)|finish(?:es|ing)?|wrap(?:s|ping)?\s+up|"
    r"clos(?:e|es|ing)\s+out)\b", re.I)
_WHEN_ACTIVE_RE = re.compile(
    r"\b(?:active|in\s+progress|running|under\s*way|live\s+now|open\s+(?:right\s+)?now|"
    r"currently\s+(?:open|on|in))\b", re.I)
_OVERVIEW_RE = re.compile(
    r"\b(?:what|which|name)\b[^?]{0,25}\b(?:portfolios|lists)\b(?:\s+(?:do|have|did)\s+i\b|\s*\??\s*$)"
    r"|\bhow\s+many\b"
    r"|^\s*(?:(?:show|list|see|view)\s+(?:me\s+)?)?(?:all\s+)?my\s+(?:portfolios|lists)\s*[.?!]*\s*$", re.I)
# A read verb counts only when it is bound to the list phrase ("show my lists", "what's
# in my Swing list") or to the saving ("what have I saved"). A bare "what" or "list"
# elsewhere in the sentence is not a request to print the lists.
_SHOW = r"(?:show|list|see|open|view|display|read|check|give\s+me|tell\s+me|pull\s+up|look\s+at)"
_WHAT_IN = (r"what(?:'s|\s+is|\s+are|\s+do\s+i\s+have|\s+have\s+i\s+got)?\s+(?:is\s+)?"
            r"(?:in|on|inside)")
_READ_VERB_RE = re.compile(
    r"\b" + _WHAT_IN + r"\s+(?:all\s+(?:of\s+)?)?" + _LIST_PHRASE
    + r"|\bwhat\b[^?.!,;]{0,30}\b(?:have\s+i|did\s+i|do\s+i\s+have)\s+(?:already\s+)?saved?\b"
    r"|\bwhat\s+" + _NOUN + r"\s+(?:are|do\s+i\s+have|have\s+i|did\s+i)\b"
    r"|\b" + _SHOW + r"\s+(?:me\s+)?(?:(?:what(?:'s|\s+is)|everything|all|the\s+(?:"
    r"patterns?|setups?|waves?|contents?))\s+(?:that\s+is\s+)?(?:in|on|of)\s+|of\s+)?"
    r"(?:all\s+(?:of\s+)?)?" + _LIST_PHRASE
    + r"|\bcontents?\s+of\s+" + _LIST_PHRASE, re.I)
# With one of the user's OWN list names in the sentence the verb may stand anywhere.
# ("list" only as the first word: in "my Swing list" it is the noun.)
_READ_VERB_NAMED_RE = re.compile(
    r"\b(?:" + _WHAT_IN + r"|" + _SHOW.replace("list|", "") + r"|contents?\s+of)\b"
    r"|^\s*list\b", re.I)
_SHORT_TOPIC_RE = re.compile(r"^\s*(?:and\s+)?(?:in\s+)?" + _LIST_PHRASE + r"\s*[.?!]*\s*$", re.I)
_NOT_TICKERS = frozenset(
    "I A AI AN AM ANY ALL AND ARE AS AT DO DID FOR HAVE IN IS IT ME MY NO NOT OF ON OR THE TO "
    "US USA OK PE MFE MAE TWR TWA ETF ETFS SAVED LIST LISTS PORTFOLIO JAN FEB MAR APR MAY JUN "
    "JUL AUG SEP SEPT OCT NOV DEC THIS THAT WAS YES".split())
_MONTHS = {name: index for index, name in enumerate(
    ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}
_MONTH_DAY_RE = re.compile(
    r"\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|"
    r"sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b"
    r"|\b(\d{1,2})/(\d{1,2})\b|\b\d{4}-(\d{2})-(\d{2})\b", re.I)


def _plain(message: Any) -> str:
    return re.sub(r"\s+", " ", str(message or "").translate(_QUOTES)).strip()


def named_portfolio(text: str, portfolios: List[Mapping[str, Any]]) -> Optional[Mapping[str, Any]]:
    """The user's own list this message names, longest name first, or None.

    A name counts when it is followed by "list"/"portfolio", or comes after
    in/to/into/on/from/under (with an optional my/the), or directly after "my".
    """

    for portfolio in sorted(portfolios, key=lambda item: -len(str(item.get("name") or ""))):
        name = str(portfolio.get("name") or "").strip()
        if len(name) < 2:
            continue
        escaped = re.escape(name).replace(r"\ ", r"\s+")
        pattern = (
            r"(?<![\w&])" + escaped + r"\s+(?:list|portfolio)\b"
            r"|\b(?:in|to|into|on|from|under|inside)\s+(?:(?:my|the)\s+)?" + escaped + r"(?![\w&])"
            r"|\bmy\s+" + escaped + r"(?![\w&])"
        )
        if re.search(pattern, text, re.I):
            return portfolio
    return None


def _unknown_list_name(text: str) -> str:
    """A list name the message uses that is not one of the user's ("my Momentum list").

    Only the words directly after "my"/"the" and directly before "list"/"portfolio"
    count, and a capture with a function word in it is a clause, not a name.
    """

    for start in re.finditer(r"\b(?:my|the)\s+", text, re.I):
        match = _MY_LIST_NAME_RE.match(text, start.end())
        if not match:
            continue
        words = match.group(1).split()
        lowered = [word.lower() for word in words]
        if any(word in _NOT_NAME_WORDS for word in lowered):
            continue
        if any(word not in _GENERIC_LIST_WORDS for word in lowered):
            return " ".join(words)[:60]
    return ""


def _saved_verb_topic(text: str, known: set) -> bool:
    """"have I saved ..." counts as a question about the lists only when a pattern is
    what was saved: a pattern noun or a ticker is named, or nothing follows the verb but
    this/it/already/"to my list"."""

    for match in _SAVED_VERB_RE.finditer(text):
        around = match.group("middle") + " " + match.group("tail")
        if re.search(r"\b(?:" + _NOUN[3:-1] + r"|" + _LISTWORD[3:-1] + r")\b", around, re.I):
            return True
        if _symbols_in(around, known, shouting=text.upper() == text):
            return True
        if _SAVED_TAIL_OK_RE.fullmatch(match.group("tail")):
            return True
    return False


def _month_day(text: str) -> Optional[Tuple[int, int]]:
    match = _MONTH_DAY_RE.search(text)
    if not match:
        return None
    try:
        if match.group(1):
            month, day = _MONTHS[match.group(1)[:3].lower()], int(match.group(2))
        elif match.group(3):
            month, day = int(match.group(3)), int(match.group(4))
        else:
            month, day = int(match.group(5)), int(match.group(6))
        datetime.date(2024, month, day)          # a leap year, so Feb 29 is a date
    except (KeyError, ValueError):
        return None
    return month, day


def _symbols_in(text: str, known: set, shouting: Optional[bool] = None) -> List[str]:
    """Tickers a message names: a symbol the user has (any case) or an UPPERCASE token.

    In a message typed all in capitals only a symbol the user has counts.
    """

    if shouting is None:
        shouting = text.upper() == text
    found: List[str] = []
    for token in re.findall(r"(?<![\w.\-])[A-Za-z][A-Za-z0-9._\-]{0,31}(?![\w])", text):
        upper = token.upper().rstrip(".-")
        if not upper or upper in _NOT_TICKERS or upper in found:
            continue
        if upper in known or (token == upper and not shouting and len(upper) <= 6):
            found.append(upper)
    return found


def _window(text: str, today: datetime.date) -> Tuple[datetime.date, datetime.date, str]:
    """The calendar window a "starts this week" question names. Default: the next 7 days."""

    low = text.lower()
    day = datetime.timedelta(days=1)
    monday = today - day * today.weekday()
    if re.search(r"\btoday\b", low):
        return today, today, "today"
    if re.search(r"\btomorrow\b", low):
        return today + day, today + day, "tomorrow"
    if re.search(r"\bnext\s+week\b", low):
        return monday + 7 * day, monday + 13 * day, "next week"
    if re.search(r"\b(?:this|the)\s+week\b", low):
        return monday, monday + 6 * day, "this week"
    month = re.search(r"\b(this|next)\s+month\b", low)
    if month:
        year, number = today.year, today.month
        if month.group(1) == "next":
            year, number = (year + 1, 1) if number == 12 else (year, number + 1)
        last = calendar.monthrange(year, number)[1]
        return (datetime.date(year, number, 1), datetime.date(year, number, last),
                "%s month" % month.group(1))
    span = re.search(r"\b(\d{1,3})\s+(day|week)s?\b", low)
    if span:
        days = int(span.group(1)) * (7 if span.group(2) == "week" else 1)
        days = max(1, min(days, 366))
        return today, today + days * day, "in the next %d days" % days
    if re.search(r"\bsoon\b|\bcoming\s+up\b|\bupcoming\b|\bnext\s+up\b", low):
        return today, today + 14 * day, "in the next 14 days"
    return today, today + 7 * day, "in the next 7 days"


def classify(message: Any, portfolios: List[Mapping[str, Any]],
             known_symbols: Optional[set] = None) -> Optional[Dict[str, Any]]:
    """What portfolio request this message is, or None when it is not one.

    Precision over recall: only an explicit read, add or manage request is taken. A
    message that merely mentions a portfolio ("my portfolio is mostly tech, find me
    energy patterns"), a how-to question, an advice question and anything about
    watchlists, holdings, notes or reminders is left to the normal chat path.
    """

    text = _plain(message)
    if not text or len(text) > 300:
        return None
    if _OTHER_FEATURE_RE.search(text) or _ADVICE_RE.search(text) or _HOWTO_RE.search(text):
        return None
    known = set(known_symbols or ())
    named = named_portfolio(text, portfolios)
    has_listword = bool(re.search(r"\b" + _LISTWORD + r"\b", text, re.I))

    manage = _MANAGE_RE.search(text)
    if manage and (named or has_listword):
        verb = (manage.group(1) or manage.group(2) or "").lower()
        return {"kind": "manage",
                "verb": "create" if verb in ("create", "make", "start", "open", "add") else verb}

    add = _ADD_RE.match(text)
    if add:
        verb = add.group("verb").lower()
        target = (add.group("target") or "").strip()
        intent: Dict[str, Any] = {"kind": "add", "portfolio": None, "unknown_list": ""}
        if add.group("this"):
            intent["source"] = "loaded"
        elif add.group("ordinal"):
            intent["source"] = "listed"
            word = (add.group("word") or "").lower()
            intent["rank"] = (-1 if word == "last" else _ORDINAL_WORDS.get(word)
                              or int(add.group("num") or add.group("nth") or 0))
            if not intent["rank"]:
                return None
        else:
            symbol = add.group("symbol")
            upper = symbol.upper()
            if upper in _NOT_TICKERS or not (upper in known or symbol == upper):
                return None
            intent["source"] = "symbol"
            intent["symbol"] = upper
        if target:
            if _NOT_A_LIST_TARGET_RE.search(target):
                return None
            target_named = named_portfolio("to " + target, portfolios)
            target_has_listword = bool(re.search(r"\b" + _LISTWORD + r"\b", target, re.I))
            if target_named:
                intent["portfolio"] = target_named
            elif target_has_listword:
                intent["unknown_list"] = _unknown_list_name(target if re.match(
                    r"(?:my|the)\b", target, re.I) else "my " + target)
            else:
                return None                       # "add this to the comparison": not a list
        elif verb not in _NO_TARGET_VERBS:
            return None                           # "add this" names no destination
        return intent

    if (not (named or _TOPIC_RE.search(text) or _saved_verb_topic(text, known))
            or len(text.split()) > READ_MAX_WORDS):
        return None
    unknown = "" if named else _unknown_list_name(text)
    base = {"portfolio": named, "unknown_list": unknown}
    asks = bool(_CONTAINS_RE.search(text))
    symbols = _symbols_in(text, known)

    if asks and symbols:
        return {**base, "kind": "contains", "symbol": symbols[0], "month_day": _month_day(text)}
    # "Are any of my saved patterns starting this week?" is a WHEN question: it is read
    # before "is this saved?", and "this week" is never "this pattern".
    when = ("active" if _WHEN_ACTIVE_RE.search(text) else
            "end" if _WHEN_END_RE.search(text) else
            "start" if _WHEN_START_RE.search(text) else "")
    if when:
        return {**base, "kind": "when", "when": when, "window_text": text}
    if asks and _THIS_RE.search(text):
        return {**base, "kind": "contains", "symbol": None, "month_day": None}
    if not named and not unknown and _OVERVIEW_RE.search(text):
        return {**base, "kind": "overview"}
    if ((_READ_VERB_NAMED_RE if named else _READ_VERB_RE).search(text)
            or _SHORT_TOPIC_RE.match(text)):
        if symbols and not named:
            return {**base, "kind": "contains", "symbol": symbols[0],
                    "month_day": _month_day(text)}
        return {**base, "kind": "contents"}
    return None


# ---------------------------------------------------------------------------
# Wording
# ---------------------------------------------------------------------------

def _esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def lookback_label(cycle: str, years: Optional[int]) -> str:
    if cycle in _CYCLE_WORDS:
        return "%s cycle%s" % (_CYCLE_WORDS[cycle], (", %d years" % years) if years else "")
    return ("%d years" % years) if years else ""


def _status(pattern: Mapping[str, Any], today: datetime.date) -> str:
    start = datetime.date.fromisoformat(pattern["entry_date"])
    end = datetime.date.fromisoformat(pattern["end_date"])
    return "upcoming" if start > today else ("active" if end >= today else "ended")


def _window_words(pattern: Mapping[str, Any], today: datetime.date) -> str:
    """"Dec 8 to Jan 6", with the years when the window is not this year's."""

    start = datetime.date.fromisoformat(pattern["entry_date"])
    end = datetime.date.fromisoformat(pattern["end_date"])
    if start.year == today.year:
        return "%s %d to %s %d" % (start.strftime("%b"), start.day, end.strftime("%b"), end.day)
    return "%s %d, %d to %s %d, %d" % (start.strftime("%b"), start.day, start.year,
                                       end.strftime("%b"), end.day, end.year)


def pattern_words(pattern: Mapping[str, Any], today: datetime.date) -> str:
    """One saved pattern in a sentence: "AAPL long, Dec 8 to Jan 6 (30 days, 10 years)"."""

    lookback = lookback_label(pattern.get("pe_cycle") or "", pattern.get("years"))
    return "%s%s, %s (%d days%s)" % (
        pattern["symbol"], (" " + pattern["direction"]) if pattern.get("direction") else "",
        _window_words(pattern, today), pattern["days_out"],
        (", " + lookback) if lookback else "")


def _row(rank: int, pattern: Mapping[str, Any], today: datetime.date,
         market_label: Callable[[str], str], show_market: bool,
         list_name: str = "") -> Tuple[str, Dict[str, Any]]:
    """One saved pattern as (the desktop line, the row data a phone lays out and taps)."""

    lookback = lookback_label(pattern.get("pe_cycle") or "", pattern.get("years"))
    status = _status(pattern, today)
    note = {"active": "active now", "ended": "ended"}.get(status, "")
    pieces = ["%s (%d days)" % (_window_words(pattern, today), pattern["days_out"])]
    extras = []
    for piece in (lookback, note, ("in " + list_name) if list_name else ""):
        if piece:
            pieces.append(piece)
            extras.append(piece)
    start_year = int(pattern["entry_date"][:4])
    if start_year != today.year:
        extras.insert(0, str(start_year))
    label = market_label(pattern["market"]) if pattern.get("market") in _MARKETS else ""
    line = "%d. <b>%s</b>%s - %s" % (
        rank, _esc(pattern["symbol"]),
        (" " + pattern["direction"]) if pattern.get("direction") else "",
        _esc("; ".join(pieces)))
    if show_market and label:
        line += " [%s]" % _esc(label)
    # A symbol outside the ViewSpec form (longer than 15 characters, or with "_") is shown
    # like any other row but cannot be loaded or added from chat: without a market the
    # row is not a tap target and is not offered as "the second one".
    loadable = bool(_SYMBOL_RE.fullmatch(pattern["symbol"]))
    data = {
        "rank": rank, "symbol": pattern["symbol"],
        "market": (pattern.get("market") or "") if loadable else "",
        "market_label": label, "direction": pattern.get("direction") or "",
        "entry_date": pattern["entry_date"], "days_out": pattern["days_out"],
        "end_date": pattern["end_date"], "wins": None, "n": None, "avg": None, "sharpe": "",
        "years": pattern.get("years"), "pe_cycle": pattern.get("pe_cycle") or "cons",
        "extras": extras,
    }
    return line, data


def _count(number: int, noun: str) -> str:
    return "%d %s%s" % (number, noun, "" if number == 1 else "s")


def _cap_first(text: str) -> str:
    return text if text[:1] == "<" else text[:1].upper() + text[1:]


def _names(portfolios: List[Mapping[str, Any]]) -> str:
    return ", ".join("<b>%s</b>" % _esc(item["name"]) for item in portfolios[:12]) + (
        " and %d more" % (len(portfolios) - 12) if len(portfolios) > 12 else "")


MANAGE_REPLIES = {
    "create": ("I can read your lists and add a pattern to one, but I do not create lists. "
               "To make one: open the Portfolio Manager (pencil-on-paper icon), click its "
               "settings icon, type a name and click Add Portfolio."),
    "rename": ("I can read your lists and add a pattern to one, but I do not rename them. "
               "Open the Portfolio Manager (pencil-on-paper icon) and click its settings "
               "icon to edit a list name."),
    "move": ("I can read your lists and add a pattern to one, but I do not move patterns. "
             "I can add it to the other list if you ask; removing it from the first one is "
             "the trash icon on its row in the Portfolio Manager."),
}
MANAGE_DEFAULT = ("I can read your lists and add a pattern to one, but I do not remove "
                  "anything. Open the Portfolio Manager (pencil-on-paper icon) and use the "
                  "trash icon on the row.")
NOTHING_LOADED = ("There is no complete pattern on the chart to save yet. Load one, then "
                  "say <b>save this</b>.")
LOAD_FIRST = ("I can only add an exact pattern. Load it on the chart, then say "
              "<b>save this</b>.")
ENGINE_NO_DATA = ("TradeWave's engine returned no data for that exact pattern, so there is "
                  "nothing to add.")
ENGINE_DIFFERENT = ("TradeWave's engine does not return that exact pattern on your plan (the "
                    "start date or the lookback is adjusted), so I have not offered to save "
                    "it. Load the pattern on the chart and say <b>save this</b>.")
DATE_LOCKED = ("Your plan's start date is locked to today, so a pattern with a different "
               "start date cannot be saved. Custom start dates are part of the paid plans: "
               + PRICING + ".")
ENGINE_DOWN = "I could not reach TradeWave's engine just now, so nothing was offered. Try again."


CHIP_SAVE = {"label": "Save this", "prompt": "Save this"}
CHIP_WEEK = {"label": "Starting this week",
             "prompt": "Which of my saved patterns start this week?"}
CHIP_LISTS = {"label": "My lists", "prompt": "What lists do I have?"}


def _unknown_list_reply(name: str, portfolios: List[Mapping[str, Any]]) -> str:
    return ("You have no list named <b>%s</b>. Your lists: %s. I do not create lists: the "
            "Portfolio Manager's settings icon does that." % (_esc(name), _names(portfolios)))


def cap_reply(limit: int, count: int) -> str:
    if limit <= 0:
        return ("Your plan does not include saved patterns, so nothing was added. Plans are "
                "at %s." % PRICING)
    return ("Your plan keeps up to %s and you have %d, so nothing was added. Remove one in "
            "the Portfolio Manager, or see %s." % (_count(limit, "saved pattern"), count, PRICING))


# ---------------------------------------------------------------------------
# Reads
# ---------------------------------------------------------------------------

def _ordered(patterns: List[Dict[str, Any]], today: datetime.date) -> List[Dict[str, Any]]:
    """Open and upcoming windows first (soonest start), then ended ones (latest first)."""

    live = [p for p in patterns if _status(p, today) != "ended"]
    done = [p for p in patterns if _status(p, today) == "ended"]
    return (sorted(live, key=lambda p: (p["entry_date"], p["symbol"]))
            + sorted(done, key=lambda p: p["entry_date"], reverse=True))


def _render_rows(patterns: List[Dict[str, Any]], today: datetime.date,
                 market_label: Callable[[str], str], limit: int,
                 names: Optional[Mapping[int, str]] = None) -> Tuple[List[str], Dict[str, Any]]:
    shown = patterns[:limit]
    show_market = len({p.get("market") for p in shown}) > 1
    lines, rows = [], {}
    for index, pattern in enumerate(shown, 1):
        line, data = _row(index, pattern, today, market_label, show_market,
                          (names or {}).get(pattern["portfolio_id"], ""))
        lines.append(line)
        rows[line] = data
    return lines, rows


def _more(total: int, shown: int) -> str:
    return ("<br>Showing %d of %d. Name a list or a symbol to narrow it." % (shown, total)
            if total > shown else "")


def read_reply(intent: Mapping[str, Any], *, portfolios: List[Dict[str, Any]],
               patterns: List[Dict[str, Any]], record_count: int, limits: Mapping[str, Any],
               loaded: Optional[Mapping[str, Any]], today: datetime.date, phone: bool,
               market_label: Callable[[str], str]) -> Dict[str, Any]:
    """The answer to a read request. Returns {"reply", "rows"}; rows maps a line to its setup."""

    limit = ROWS_PHONE if phone else ROWS_DESKTOP
    names = {item["id"]: item["name"] for item in portfolios}
    many_lists = len(portfolios) > 1
    target = intent.get("portfolio")
    kind = intent["kind"]

    if intent.get("unknown_list"):
        return {"reply": _unknown_list_reply(intent["unknown_list"], portfolios), "rows": {}}

    def in_scope(items):
        return [p for p in items if p["portfolio_id"] == target["id"]] if target else items

    scope_words = ("<b>%s</b>" % _esc(target["name"])) if target else (
        "your lists" if many_lists else "<b>%s</b>" % _esc(portfolios[0]["name"]))
    list_names = None if (target or not many_lists) else names

    if kind == "overview":
        cap = limits.get("patterns")
        counts = ", ".join("<b>%s</b> (%d)" % (
            _esc(item["name"]), sum(1 for p in patterns if p["portfolio_id"] == item["id"]))
            for item in portfolios[:12])
        reply = "You have %s: %s." % (_count(len(portfolios), "list"), counts)
        reply += "<br>%s in total.%s" % (
            _count(len(patterns), "saved pattern"),
            (" Your plan keeps up to %d." % cap) if isinstance(cap, int) and cap > 0 else "")
        other = record_count - len(patterns)
        if other > 0 and isinstance(cap, int) and cap > 0:
            # The app counts every stored record toward the cap (imported holdings too).
            reply += " %s also count%s toward that limit." % (
                _count(other, "other saved item"), "s" if other == 1 else "")
        return {"reply": reply, "rows": {}}

    if kind == "contents":
        chosen = _ordered(in_scope(patterns), today)
        if not chosen:
            if target:
                return {"reply": "<b>%s</b> has no saved patterns yet. Load a pattern and "
                                 "say <b>add this to %s</b>." % (
                                     _esc(target["name"]), _esc(target["name"])), "rows": {}}
            return {"reply": "You have no saved patterns yet. Load a pattern and say "
                             "<b>save this</b> to add one.", "rows": {}}
        lines, rows = _render_rows(chosen, today, market_label, limit, list_names)
        head = "%s: %s." % (_cap_first(scope_words), _count(len(chosen), "saved pattern"))
        return {"reply": head + "<br>" + "<br>".join(lines) + _more(len(chosen), len(lines)),
                "rows": rows}

    if kind == "when":
        start, end, label = _window(intent.get("window_text") or "", today)
        when = intent["when"]
        scoped = in_scope(patterns)
        if when == "active":
            chosen = [p for p in scoped if _status(p, today) == "active"]
            verb, label = "are open today", ""
        else:
            key = "entry_date" if when == "start" else "end_date"
            chosen = [p for p in scoped if start.isoformat() <= p[key] <= end.isoformat()]
            verb = "start" if when == "start" else "end"
        chosen = sorted(chosen, key=lambda p: (p["entry_date" if when != "end" else "end_date"],
                                               p["symbol"]))
        span = "" if when == "active" or start == end else " (%s)" % format_date_range(start, end)
        if not chosen:
            return {"reply": "None of the saved patterns in %s %s%s%s." % (
                scope_words, verb, (" " + label) if label else "", span), "rows": {}}
        lines, rows = _render_rows(chosen, today, market_label, limit, list_names)
        head = "%s in %s %s%s%s:" % (
            _count(len(chosen), "saved pattern"), scope_words,
            verb if len(chosen) != 1 or when == "active" else verb + "s",
            (" " + label) if label else "", span)
        if when == "active" and len(chosen) == 1:
            head = "1 saved pattern in %s is open today:" % scope_words
        return {"reply": head + "<br>" + "<br>".join(lines) + _more(len(chosen), len(lines)),
                "rows": rows}

    # contains
    symbol = intent.get("symbol")
    if symbol is None:
        spec = loaded_spec(loaded)
        if not spec:
            return {"reply": "There is no complete pattern on the chart to check. Name a "
                             "symbol, for example <b>is AAPL in my lists?</b>", "rows": {}}
        text = pa.years_text(spec["pe_cycle"], spec["years"])
        exact = in_scope(pa.find_saved(patterns, spec["symbol"], spec["entry_date"],
                                       spec["days_out"], text))
        described = _esc(pattern_words({**spec, "end_date": pa.end_date(
            spec["entry_date"], spec["days_out"]), "direction": ""}, today))
        if exact:
            where = ", ".join("<b>%s</b>" % _esc(names.get(p["portfolio_id"], "main"))
                              for p in exact[:6])
            return {"reply": "Yes. This exact pattern (%s) is saved in %s." % (described, where),
                    "rows": {}}
        others = [p for p in in_scope(patterns) if p["symbol"] == spec["symbol"]]
        reply = "No. This exact pattern (%s) is not in %s." % (described, scope_words)
        if others:
            lines, rows = _render_rows(_ordered(others, today), today, market_label, limit,
                                       list_names)
            return {"reply": reply + " Other saved %s windows:<br>%s" % (
                _esc(spec["symbol"]), "<br>".join(lines)), "rows": rows}
        return {"reply": reply + " Say <b>save this</b> to add it.", "rows": {}}

    matches = [p for p in in_scope(patterns) if p["symbol"] == symbol]
    month_day = intent.get("month_day")
    if not matches:
        return {"reply": "No. <b>%s</b> is not in %s." % (_esc(symbol), scope_words), "rows": {}}
    if month_day:
        dated = [p for p in matches
                 if (int(p["entry_date"][5:7]), int(p["entry_date"][8:10])) == month_day]
        day_words = "%s %d" % (calendar.month_abbr[month_day[0]], month_day[1])
        if dated:
            lines, rows = _render_rows(_ordered(dated, today), today, market_label, limit,
                                       list_names)
            return {"reply": "Yes. <b>%s</b> starting %s is saved in %s:<br>%s" % (
                _esc(symbol), day_words, scope_words, "<br>".join(lines)), "rows": rows}
        lines, rows = _render_rows(_ordered(matches, today), today, market_label, limit,
                                   list_names)
        return {"reply": "No <b>%s</b> pattern starting %s is saved. %s with other start "
                         "dates:<br>%s" % (_esc(symbol), day_words, _esc(symbol),
                                           "<br>".join(lines)), "rows": rows}
    lines, rows = _render_rows(_ordered(matches, today), today, market_label, limit, list_names)
    return {"reply": "Yes. %s in %s:<br>%s%s" % (
        _count(len(matches), "saved <b>%s</b> pattern" % _esc(symbol)), scope_words,
        "<br>".join(lines), _more(len(matches), len(lines))), "rows": rows}


# ---------------------------------------------------------------------------
# The exact pattern an Add request means
# ---------------------------------------------------------------------------

def clean_spec(raw: Any) -> Optional[Dict[str, Any]]:
    """A complete, well-formed pattern identity or None. Nothing is defaulted."""

    if not isinstance(raw, Mapping):
        return None
    symbol = str(raw.get("symbol") or "").strip().upper()
    market = str(raw.get("market") if raw.get("market") is not None else "")
    entry = str(raw.get("entry_date") or raw.get("start_date") or "")
    days, years = raw.get("days_out"), raw.get("years")
    cycle = str(raw.get("pe_cycle") or "cons").lower()
    cycle = "cons" if cycle == "consecutive" else cycle
    try:
        datetime.date.fromisoformat(entry)
    except ValueError:
        return None
    if (not _SYMBOL_RE.fullmatch(symbol) or market not in _MARKETS or len(entry) != 10
            or not isinstance(days, int) or isinstance(days, bool) or not 1 <= days <= 367
            or not isinstance(years, int) or isinstance(years, bool) or not 1 <= years <= 99
            or cycle not in ("cons",) + pa.PE_CYCLES):
        return None
    return {"symbol": symbol, "market": market, "entry_date": entry, "days_out": days,
            "years": years, "pe_cycle": cycle}


def loaded_spec(wave_viewer: Any) -> Optional[Dict[str, Any]]:
    """The pattern on the chart as an exact identity, or None when it is not complete."""

    return clean_spec(wave_viewer)


def resolve_add_spec(intent: Mapping[str, Any], wave_viewer: Any,
                     listed_rows: List[Mapping[str, Any]]) -> Tuple[Optional[Dict[str, Any]], str]:
    """(exact pattern, "") or (None, the reply that says why there is none)."""

    source = intent.get("source")
    loaded = loaded_spec(wave_viewer)
    if source == "loaded":
        return (loaded, "") if loaded else (None, NOTHING_LOADED)
    rows = list(listed_rows or [])            # positions as shown; None = not an exact row
    if source == "listed":
        if not any(isinstance(row, Mapping) for row in rows):
            return None, ("I do not have a list to pick from here. Load the pattern on the "
                          "chart, then say <b>save this</b>.")
        rank = intent.get("rank") or 0
        index = len(rows) - 1 if rank == -1 else rank - 1
        if not 0 <= index < len(rows):
            return None, "That list has %s." % _count(len(rows), "row")
        spec = clean_spec(rows[index])
        return (spec, "") if spec else (None, LOAD_FIRST)
    symbol = intent.get("symbol")
    matching = [row for row in rows if isinstance(row, Mapping)
                and str(row.get("symbol") or "").upper() == symbol]
    if len(matching) == 1:
        spec = clean_spec(matching[0])
        return (spec, "") if spec else (None, LOAD_FIRST)
    if len(matching) > 1:
        return None, ("The list has %d %s rows. Say which one, for example <b>add the "
                      "second one</b>." % (len(matching), _esc(symbol)))
    if loaded and loaded["symbol"] == symbol:
        return loaded, ""
    return None, LOAD_FIRST


def resolve_target(intent: Mapping[str, Any], portfolios: List[Dict[str, Any]],
                   current_portfolio: Any) -> Tuple[Optional[Dict[str, Any]], bool, str]:
    """(list, the user named it, "") or (None, _, the reply that says why).

    No list named: the CURRENT list, like the + icon and the Remind me button; an
    auto-trading ("&") or unknown current list falls back to the default list (id 0).
    """

    if intent.get("unknown_list"):
        return None, True, _unknown_list_reply(intent["unknown_list"], portfolios)
    named = intent.get("portfolio")
    if named:
        if str(named["name"]).startswith("&"):
            return None, True, ("<b>%s</b> is an auto-trading list, which holds trade "
                                "instruments. Name another list." % _esc(named["name"]))
        return dict(named), True, ""
    current = str(current_portfolio or "").strip()
    if current and not current.startswith("&"):
        for portfolio in portfolios:
            if portfolio["name"] == current:
                return dict(portfolio), False, ""
    for portfolio in portfolios:
        if portfolio["id"] == 0 and not str(portfolio["name"]).startswith("&"):
            return dict(portfolio), False, ""
    usable = [p for p in portfolios if not str(p["name"]).startswith("&")]
    if len(usable) == 1:
        return dict(usable[0]), False, ""
    return None, False, "Which list? You have %s." % _names(portfolios)


# ---------------------------------------------------------------------------
# Engine and app calls (loopback, as the signed-in user)
# ---------------------------------------------------------------------------

def engine_chart(spec: Mapping[str, Any], token: str) -> Tuple[Optional[int], Optional[dict]]:
    """ChartData4 for one exact pattern, the same request the Wave Viewer makes."""

    base = (config.appserver_url or "").rstrip("/")
    if not base or not token:
        return None, None
    path = "/ChartData4/%s/%s/%s/%d/%s" % (
        quote(spec["market"], safe=""), quote(spec["entry_date"], safe=""),
        quote(spec["symbol"], safe=""), int(spec["days_out"]) - 1,
        quote(pa.years_text(spec["pe_cycle"], spec["years"]) or "", safe=""))
    try:
        response = requests.get(base + path, params={"token": token}, timeout=(5, 30))
        payload = response.json()
    except (requests.RequestException, ValueError) as exc:
        log.warning("tara portfolio engine check failed: %s", type(exc).__name__)
        return None, None
    return response.status_code, payload if isinstance(payload, dict) else None


NOT_SENT = -1        # publish(): the request never left, so nothing can have been saved


def publish(spec: Mapping[str, Any], direction: str, sharpe: str, portfolio_name: str,
            token: str) -> Tuple[Optional[int], Optional[dict]]:
    """Save through the app's own route: the request the + icon sends, as this user.

    Returns (http status, body). NOT_SENT means the request never left (no engine URL,
    no connection). None means it was sent and no answer came back (a timeout, a dropped
    connection): the route may have saved, so the caller must look before it says
    anything about the outcome.
    """

    base = (config.appserver_url or "").rstrip("/")
    if not base or not token:
        return NOT_SENT, None
    parts = (spec["market"], spec["symbol"], spec["entry_date"], str(spec["days_out"]),
             pa.years_text(spec["pe_cycle"], spec["years"]) or "", direction, sharpe,
             portfolio_name)
    path = "/dr_report_publish/" + "/".join(quote(str(part), safe="") for part in parts)
    try:
        response = requests.post(base + path, params={"token": token}, json={}, timeout=(5, 30))
    except requests.exceptions.ConnectTimeout:
        log.warning("tara portfolio save: could not connect")
        return NOT_SENT, None
    except requests.RequestException as exc:
        log.warning("tara portfolio save: no answer (%s)", type(exc).__name__)
        return None, None
    try:
        payload = response.json()
    except ValueError:
        payload = None
    return response.status_code, payload if isinstance(payload, dict) else None


def engine_values(spec: Mapping[str, Any], status: Optional[int],
                  payload: Optional[dict]) -> Tuple[Optional[Dict[str, str]], str]:
    """(direction + Sharpe exactly as the engine gives them, "") or (None, reason).

    The engine echoes the request it actually computed. A plan clamp (locked start
    date, capped lookback) shows up as an echo that differs from what was asked, and
    then there is no card: Tara never offers to save a pattern other than the one named.
    """

    if status is None:
        return None, "engine_down"
    if status == 403:
        return None, "market_not_in_plan"
    if status != 200 or not isinstance(payload, dict):
        return None, "no_data"
    stats = payload.get("stats") if isinstance(payload.get("stats"), dict) else {}
    used = payload.get("request") if isinstance(payload.get("request"), dict) else {}
    rows = payload.get("ChartData4")
    if not stats or not isinstance(rows, list) or not rows:
        return None, "no_data"
    try:
        echo = {"market": str(used.get("market")), "symbol": str(used.get("symbol") or "").upper(),
                "entry_date": str(used.get("entry_date") or ""),
                "days_out": int(used.get("days_out")), "years": int(used.get("years")),
                "pe_cycle": str(used.get("pe_cycle") or "cons")}
    except (TypeError, ValueError):
        return None, "different"
    if echo != {key: spec[key] for key in echo}:
        return None, "different"
    direction = str(stats.get("Trade Dir") or "").strip().lower()
    sharpe = str(stats.get("Sharpe Ratio") or "").strip().lower()
    if direction not in ("long", "short") or not _SHARPE_RE.fullmatch(sharpe):
        return None, "no_data"
    return {"direction": direction, "sharpe": sharpe}, ""


# ---------------------------------------------------------------------------
# The confirm token
# ---------------------------------------------------------------------------

def _confirm_key(secret: Any) -> str:
    """A key for this one purpose, so a confirm and a session token never share a key."""

    return hmac.new(str(secret).encode("utf-8"), b"tara-portfolio-add:v1",
                    hashlib.sha256).hexdigest()


def mint_confirm(secret: Any, userid: str, turn_id: str, spec: Mapping[str, Any],
                 portfolio_id: int, direction: str, sharpe: str,
                 now: Optional[int] = None) -> Tuple[str, int]:
    """(token, expiry) binding this user, this turn, this exact pattern and this list."""

    issued = int(now if now is not None else time.time())
    expires = issued + CONFIRM_TTL_SECONDS
    claims = {
        "aud": CONFIRM_AUDIENCE, "iss": CONFIRM_ISSUER, "sub": str(userid),
        "turn": str(turn_id), "jti": uuid.uuid4().hex, "iat": issued, "exp": expires,
        "spec": dict(clean_spec(spec) or {}), "pid": int(portfolio_id),
        "dir": direction, "sr": sharpe,
    }
    return jwt.encode(claims, _confirm_key(secret), algorithm="HS256"), expires


def read_confirm(secret: Any, token: Any, userid: Any) -> Tuple[Optional[Dict[str, Any]], str]:
    """(claims, "") for a valid confirm of THIS user, else (None, "expired" | "invalid")."""

    if not isinstance(token, str) or not 20 <= len(token) <= 4096:
        return None, "invalid"
    try:
        claims = jwt.decode(
            token, _confirm_key(secret), algorithms=["HS256"], audience=CONFIRM_AUDIENCE,
            issuer=CONFIRM_ISSUER,
            options={"require": ["exp", "iat", "aud", "iss", "sub", "jti"]})
    except jwt.ExpiredSignatureError:
        return None, "expired"
    except jwt.InvalidTokenError:
        return None, "invalid"
    spec = clean_spec(claims.get("spec"))
    pid = claims.get("pid")
    if (not userid or claims.get("sub") != str(userid) or spec is None or spec != claims.get("spec")
            or not isinstance(pid, int) or isinstance(pid, bool)
            or claims.get("dir") not in ("long", "short")
            or not isinstance(claims.get("sr"), str) or not _SHARPE_RE.fullmatch(claims["sr"])
            or not re.fullmatch(r"[a-f0-9]{32}", str(claims.get("jti") or ""))
            # The chat turn that made the card: recorded with the tap in the audit log.
            or not re.fullmatch(r"[a-f0-9]{32}", str(claims.get("turn") or ""))):
        return None, "invalid"
    claims["spec"] = spec
    return claims, ""


# ---------------------------------------------------------------------------
# One chat turn
# ---------------------------------------------------------------------------

def _card(spec: Mapping[str, Any], direction: str, portfolio_name: str, expires: int,
          token: str, market_label: Callable[[str], str], note: str = "") -> Dict[str, Any]:
    start = datetime.date.fromisoformat(spec["entry_date"])
    end = datetime.date.fromisoformat(pa.end_date(spec["entry_date"], spec["days_out"]))
    lines = [
        "%s %s · %s (%d days)" % (spec["symbol"], direction,
                                  format_date_range(start, end, with_year=True),
                                  spec["days_out"]),
        "%s · %s" % (lookback_label(spec["pe_cycle"], spec["years"]),
                     market_label(spec["market"])),
    ]
    if note:
        lines.append(note)
    return {"token": token, "title": "Add to %s" % portfolio_name, "lines": lines,
            "expires_at": int(expires)}


def state(redis_db: Any, userid: Any) -> Dict[str, Any]:
    """The user's lists, saved patterns and stored-record count, read once."""

    records = pa.load_records(redis_db, userid)
    patterns = [p for p in pa.saved_patterns(records)
                if _STORED_SYMBOL_RE.fullmatch(p["symbol"])]
    return {"portfolios": pa.load_portfolios(redis_db, userid), "patterns": patterns,
            "record_count": len(records)}


def gate(spec: Mapping[str, Any], target: Mapping[str, Any], named: bool,
         current: Mapping[str, Any], limits: Mapping[str, Any], *,
         plan_markets: Optional[set], date_locked: Callable[[Mapping[str, Any]], bool],
         today: datetime.date, market_label: Callable[[str], str]) -> Tuple[str, str, str]:
    """Everything that can refuse an add before the engine is asked.

    Returns (reason, reply, note). reason "" means the add may go ahead; note is a line
    for the card ("Also saved in Main."). Used when the card is made and again on Add.
    """

    names = {item["id"]: item["name"] for item in current["portfolios"]}
    if plan_markets is not None and spec["market"] not in plan_markets:
        return "market_not_in_plan", (
            "<b>%s</b> is not included in your plan, so this pattern cannot be saved. "
            "Plans are at %s." % (_esc(market_label(spec["market"])), PRICING)), ""
    if date_locked(spec):
        return "date_locked", DATE_LOCKED, ""
    text = pa.years_text(spec["pe_cycle"], spec["years"])
    copies = pa.find_saved(current["patterns"], spec["symbol"], spec["entry_date"],
                           spec["days_out"], text)
    words = _esc(pattern_words({**spec, "direction": "", "end_date": pa.end_date(
        spec["entry_date"], spec["days_out"])}, today))
    here = [p for p in copies if p["portfolio_id"] == target["id"]]
    if here or (copies and not named):
        where = names.get((here or copies)[0]["portfolio_id"], "main")
        return "already_saved", (
            "%s is already in <b>%s</b>. Nothing was added." % (words, _esc(where))), ""
    cap = limits.get("patterns")
    if isinstance(cap, int) and current["record_count"] >= cap:
        return "limit", cap_reply(cap, current["record_count"]), ""
    note = ("Also saved in %s." % names.get(copies[0]["portfolio_id"], "main")) if copies else ""
    return "", "", note


def portfolio_turn(message: Any, *, userid: Any, claims: Mapping[str, Any], token: Any,
                   secret: Any, turn_id: str, redis_db: Any, wave_viewer: Any,
                   listed_rows: Any, current_portfolio: Any, today: datetime.date,
                   phone: bool, plan_markets: Optional[set],
                   date_locked: Callable[[Mapping[str, Any]], bool],
                   market_label: Callable[[str], str],
                   chart: Optional[Callable[..., Tuple[Optional[int], Optional[dict]]]] = None,
                   ) -> Optional[Dict[str, Any]]:
    """Answer a portfolio request, or return None when the message is not one.

    Returns {"reply", "rows", "confirm", "event"}: ``rows`` maps each rendered list line
    to its exact setup (the caller registers them so a phone can lay them out and a
    later "add the second one" can name them); ``confirm`` is the Add card or None.
    """

    uid = pa.safe_userid(userid)
    if uid is None or not isinstance(message, str) or not pa.has_access(
            uid, claims.get("user_level"), bool(claims.get("is_admin"))):
        return None                 # not signed in / not registered: no portfolio to read
    # A cheap look before any storage read: no list word, no save verb, no "saved".
    if not re.search(r"portfolio|\blists?\b|\bsaved?\b|\badd\b|\bput\b|\bkeep\b|\bstore\b|"
                     r"\bcopy\b|\bbookmark\b|\btrack\b|\b(?:delete|remove|move|rename)\b",
                     message, re.I):
        return None
    current = state(redis_db, uid)
    loaded = loaded_spec(wave_viewer)
    listed = list(listed_rows or [])
    known = {p["symbol"] for p in current["patterns"]}
    known.update(str(row.get("symbol") or "").upper() for row in listed
                 if isinstance(row, Mapping))
    if loaded:
        known.add(loaded["symbol"])
    known.discard("")
    intent = classify(message, current["portfolios"], known)
    if intent is None:
        return None
    limits = pa.plan_limits(config, claims.get("user_level"), bool(claims.get("is_admin")))
    out = {"rows": {}, "confirm": None, "suggestions": [],
           "event": {"event": "portfolio", "kind": intent["kind"]}}

    if intent["kind"] == "manage":
        return {**out, "reply": MANAGE_REPLIES.get(intent["verb"], MANAGE_DEFAULT)}

    if intent["kind"] != "add":
        answer = read_reply(
            intent, portfolios=current["portfolios"], patterns=current["patterns"],
            record_count=current["record_count"], limits=limits, loaded=loaded, today=today,
            phone=phone, market_label=market_label)
        chips = [CHIP_SAVE] if (intent["kind"] == "contains" and intent.get("symbol") is None
                                and loaded and "save this" in answer["reply"]) else []
        chips += [chip for chip in (CHIP_WEEK, CHIP_LISTS)
                  if not (chip is CHIP_WEEK and intent["kind"] == "when")
                  and not (chip is CHIP_LISTS and intent["kind"] == "overview")]
        return {**out, "reply": answer["reply"], "rows": answer["rows"], "suggestions": chips}

    def refuse(reason, reply):
        out["event"]["boundary"] = reason
        return {**out, "reply": reply}

    target, named, why = resolve_target(intent, current["portfolios"], current_portfolio)
    if target is None:
        return refuse("no_list", why)
    if "/" in target["name"]:
        return refuse("list_name", (
            "The name of <b>%s</b> contains a slash, which I cannot save to from chat. "
            "Rename it in the Portfolio Manager, or use the + icon." % _esc(target["name"])))
    spec, why = resolve_add_spec(intent, wave_viewer, listed)
    if spec is None:
        return refuse("no_exact_pattern", why)
    reason, reply, note = gate(
        spec, target, named, current, limits, plan_markets=plan_markets,
        date_locked=date_locked, today=today, market_label=market_label)
    if reason:
        return refuse(reason, reply)
    values, reason = engine_values(spec, *(chart or engine_chart)(spec, token))
    if values is None:
        return refuse(reason, {
            "engine_down": ENGINE_DOWN, "no_data": ENGINE_NO_DATA,
            "market_not_in_plan": "<b>%s</b> is not included in your plan, so this pattern "
                                  "cannot be saved. Plans are at %s." % (
                                      _esc(market_label(spec["market"])), PRICING),
        }.get(reason, ENGINE_DIFFERENT))
    confirm_token, expires = mint_confirm(
        secret, uid, turn_id, spec, target["id"], values["direction"], values["sharpe"])
    out["event"]["confirm_offered"] = True
    return {**out,
            "reply": "Here is the exact pattern. Press <b>Add</b> to save it to <b>%s</b>. "
                     "Nothing is saved until you do." % _esc(target["name"]),
            "confirm": _card(spec, values["direction"], target["name"], expires,
                             confirm_token, market_label, note)}


# ---------------------------------------------------------------------------
# The tap on Add
# ---------------------------------------------------------------------------

UNCONFIRMED = ("I could not confirm the save. Check the Portfolio Manager before trying "
               "again.")
NOT_SAVED = ("The save did not go through, so nothing was saved. Try again, or use the + "
             "icon above the chart.")
# Answers of /dr_report_publish that are given BEFORE it writes anything.
_REFUSED_BEFORE_WRITE = frozenset(
    ("total_limit_reached", "daily_limit_reached", "market_not_in_plan"))


def confirm_add(confirm_token: Any, *, userid: Any, claims: Mapping[str, Any], token: Any,
                secret: Any, redis_db: Any, today: datetime.date,
                plan_markets: Optional[set],
                date_locked: Callable[[Mapping[str, Any]], bool],
                market_label: Callable[[str], str],
                claim_once: Callable[[str, int], Tuple[bool, Callable[[], None]]],
                save: Optional[Callable[..., Tuple[Optional[int], Optional[dict]]]] = None,
                cancel: bool = False,
                ) -> Tuple[int, Dict[str, Any]]:
    """Verify a tapped confirm and save it (or, with ``cancel``, spend it unsaved).

    Returns (http status, body). body: {"ok", "status", "message"} plus "saved": True
    only when a new record was written and read back, and "turn_id" (the chat turn that
    made the card, for the audit log). ``message`` is plain text.

    "Nothing was saved" is said only when that is known: the confirm was refused before
    the app's route was called, the request never left, or the route refused before it
    wrote. After a timeout, a 5xx or an unreadable answer the lists are read again; if
    the record is not there the answer is "could not confirm", and the one-time id stays
    spent so the same card cannot write a second copy later.
    """

    def body(ok, status, message, **extra):
        return {"ok": ok, "status": status, "message": message, **extra}

    uid = pa.safe_userid(userid)
    if uid is None or not pa.has_access(uid, claims.get("user_level"),
                                        bool(claims.get("is_admin"))):
        return 403, body(False, "invalid", "That request could not be verified. Nothing was saved.")
    confirmed, problem = read_confirm(secret, confirm_token, uid)
    if confirmed is None:
        if problem == "expired":
            return 410, body(False, "expired",
                             "That card has expired. Ask me again and I will make a new one. "
                             "Nothing was saved.")
        return 400, body(False, "invalid", "That request could not be verified. Nothing was saved.")
    turn = {"turn_id": confirmed["turn"]}
    once = hashlib.sha256(("portfolio_add|%s|%s" % (uid, confirmed["jti"])).encode()).hexdigest()
    if cancel:
        # Cancel spends the one-time id, so the card cannot be used after it.
        claimed, _release = claim_once(once, int(confirmed["exp"]))
        if not claimed:
            return 409, body(False, "in_progress", "That card was already used.", **turn)
        return 200, body(True, "cancelled", "Cancelled. Nothing was saved.", saved=False, **turn)
    spec = confirmed["spec"]
    current = state(redis_db, uid)
    target = next((p for p in current["portfolios"] if p["id"] == confirmed["pid"]), None)
    if target is None or str(target["name"]).startswith("&") or "/" in target["name"]:
        return 409, body(False, "no_list",
                         "That list is no longer available. Nothing was saved.", **turn)
    limits = pa.plan_limits(config, claims.get("user_level"), bool(claims.get("is_admin")))
    reason, reply, _note = gate(
        spec, target, True, current, limits, plan_markets=plan_markets,
        date_locked=date_locked, today=today, market_label=market_label)
    plain = lambda text: html.unescape(re.sub(r"<[^>]*>", "", text))
    if reason == "already_saved":
        return 200, body(True, reason, plain(reply), saved=False, **turn)
    if reason:
        return 200, body(False, reason, plain(reply), **turn)
    claimed, release = claim_once(once, int(confirmed["exp"]))
    if not claimed:
        return 409, body(False, "in_progress", "That card was already used.", **turn)
    years = pa.years_text(spec["pe_cycle"], spec["years"])
    identity = (spec["symbol"], spec["entry_date"], spec["days_out"], years)
    before = {p["dr_id"] for p in pa.find_saved(current["patterns"], *identity)}
    status, payload = (save or publish)(
        spec, confirmed["dir"], confirmed["sr"], target["name"], token)
    result = str((payload or {}).get("publish_dr_report") or "")

    # 1. Known to have written nothing: the request never left, the limiter or the route
    #    refused before its write, or another 4xx (the route answers those before writing).
    if (status == NOT_SENT or result in _REFUSED_BEFORE_WRITE
            or (isinstance(status, int) and 400 <= status < 500)):
        release()
        if result == "total_limit_reached":
            return 200, body(False, "limit", plain(cap_reply(
                int((payload or {}).get("limit") or 0), current["record_count"])), **turn)
        if result == "daily_limit_reached":
            return 200, body(False, "daily_limit", (
                "You have reached today's limit of %s saves on your plan. Nothing was saved. "
                "It resets after midnight Eastern." % (payload or {}).get("limit", 0)), **turn)
        if result == "market_not_in_plan":
            return 200, body(False, "market_not_in_plan", (
                "%s is not included in your plan. Nothing was saved."
                % market_label(spec["market"])), **turn)
        if status == 429:
            return 200, body(False, "busy", "Too many requests just now. Nothing was saved. "
                                            "Try again in a minute.", **turn)
        log.warning("tara portfolio save refused: status=%s result=%s", status, result[:40])
        return 200, body(False, "failed", NOT_SAVED, **turn)

    # 2. Success, or an outcome that does not prove nothing was written (no answer, a
    #    5xx, an unreadable 200). Either way the lists are read again and the answer is
    #    what is actually there. The one-time id stays spent.
    succeeded = status == 200 and result == "success"
    if not succeeded:
        log.warning("tara portfolio save: outcome unknown status=%s result=%s",
                    status, result[:40])
    try:
        after = state(redis_db, uid)
    except Exception:                                # noqa: BLE001 - never claim an outcome
        log.exception("tara portfolio save: read-back failed")
        return 200, body(False, "unconfirmed", UNCONFIRMED, **turn)
    copies = pa.find_saved(after["patterns"], *identity)
    words = pattern_words({**spec, "direction": confirmed["dir"], "end_date": pa.end_date(
        spec["entry_date"], spec["days_out"])}, today)
    names = {item["id"]: item["name"] for item in after["portfolios"]}
    if any(p["portfolio_id"] == target["id"] for p in copies):
        if succeeded and (payload or {}).get("refreshed"):
            return 200, body(True, "already_saved", "%s is already in %s. Nothing was added."
                             % (words, target["name"]), saved=False, **turn)
        cap = limits.get("patterns")
        left = (" %d of %d used." % (after["record_count"], cap)) if isinstance(cap, int) else ""
        return 200, body(True, "saved", "Added %s to %s.%s" % (words, target["name"], left),
                         saved=True, portfolio=target["name"], **turn)
    # Not in the list it was meant for. The app's route files a save under the default
    # list (id 0) when it no longer finds the list name, which happens when the list is
    # renamed or removed while the save is on its way: say where the new record is.
    elsewhere = [p for p in copies if p["dr_id"] not in before]
    if elsewhere:
        landed = names.get(elsewhere[0]["portfolio_id"], "main")
        return 200, body(True, "saved_elsewhere", (
            "Saved %s, but in %s, not in %s: that list was renamed or removed during the "
            "save. Check the Portfolio Manager." % (words, landed, target["name"])),
            saved=True, portfolio=landed, **turn)
    return 200, body(False, "unconfirmed", UNCONFIRMED, **turn)


__all__ = [
    "CONFIRM_TTL_SECONDS", "MAX_LISTED_ROWS", "NOT_SAVED", "NOT_SENT", "UNCONFIRMED", "classify", "clean_spec", "confirm_add",
    "engine_chart", "engine_values", "gate", "loaded_spec", "mint_confirm",
    "named_portfolio", "portfolio_turn", "publish", "read_confirm", "read_reply",
    "resolve_add_spec", "resolve_target", "state",
]
