"""TradeWave Study: turn a typed question into a Study request (TW-TASK-0038).

The user types "if November was bad, how does December do?".  Tara's model reads
the words and returns a small JSON description of the study.  This module checks
that JSON strictly and returns it in the same shape the React Study dialog already
uses for its windows.  The model never computes a number: every return and
statistic still comes from GET /Study (ChartData4).
"""

import json
import logging
import re

logger = logging.getLogger(__name__)

MAX_QUESTION_CHARS = 300
# Any whole number of years the engine accepts (study.py: 2 to 100).
MIN_YEARS, MAX_YEARS = 2, 100
DEFAULT_YEARS = 20
# A first year ("since 2000"); the engine checks it against the real calendar.
MIN_SINCE, MAX_SINCE = 1900, 2100
# A typed question about the worst dip (MAE) or best gain (MFE) inside window B.
FOCUS_VALUES = ('mae', 'mfe')
# A size limit the reader may set ("down more than 5%"); /Study itself accepts up to 100.
MAX_READER_MIN_MOVE = 50
_MIN_MOVE_TEXT = re.compile(r'^\d{1,3}(?:\.\d{1,2})?$')
CYCLES = ('cons', 'pe0', 'pe1', 'pe2', 'pe3')
# Which markets hold each kind of security, most common first.  A kind only breaks a
# tie such as CL (the crude future) versus CL (Colgate); the market lists stay the
# authority.  The five US stock markets hold the same stocks, so they count as one.
US_STOCK_MARKETS = ('2', '0', '1', '3', '4')
KIND_MARKETS = {
    'us_stock': US_STOCK_MARKETS,
    'stock': US_STOCK_MARKETS + ('12', '13'),
    'london_stock': ('12',),
    'toronto_stock': ('13',),
    'future': ('7',),
    'index': ('5', '6'),
    'etf': ('11',),
    'forex': ('8', '9'),
    'bond': ('10',),
    'crypto': ('16',),
}
# Plain market names for the user (one name for the five US stock markets).
MARKET_NAMES = {'0': 'US stocks', '1': 'US stocks', '2': 'US stocks', '3': 'US stocks',
                '4': 'US stocks', '5': 'Indices', '6': 'Indices', '7': 'Futures',
                '8': 'Forex', '9': 'Forex', '10': 'Bonds', '11': 'ETFs',
                '12': 'London stocks', '13': 'Toronto stocks', '16': 'Crypto'}
SYMBOL = re.compile(r'[A-Z0-9.^_=-]{1,20}')
MONTH_DAYS = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)

SYSTEM_PROMPT = """You turn a trader's question into a TradeWave Study, or say it cannot be one.

A Study answers exactly one shape of question:
  "When WHEN_SYMBOL was DOWN (or UP) in window A, what did THEN_SYMBOL do in window B?"
TradeWave counts every past year where window A was down (any loss) or up (any gain),
then shows how window B did in those years, next to the other years.
TWO CONDITIONS ARE SUPPORTED (at most two): a second window A2 with its own symbol,
direction and size, and a year counts only when BOTH held.  Fill the "and_" fields:
  "if crude went up in September and November, how did Exxon do in December?" ->
    when_symbol "CL" (kind future), condition "up", when September,
    and_symbol null, and_name null (unnamed = the same security as window A),
    and_condition "up", and_when November, then_name "Exxon", then December.
  "when CL was up in September and XOM was down in November, what did XOM do in
   December?" -> condition "up" September for CL, and_symbol "XOM", and_condition
    "down", and_when November, then_symbol "XOM", then December.
  "up in both September and November" is two conditions (one for each month), each
  with the same direction.  "up from September through November" is ONE custom window.
With two conditions always set "then"; when the user names no window B, use the
window right after the later condition window.  With one condition every "and_" field
is null.  THREE OR MORE conditions are NOT supported: set "supported": false, the
message "A Study can use at most 2 conditions. Pick the 2 that matter most.", and
suggest the same question with only the first two conditions.
SIZE LIMITS ARE SUPPORTED: "min_move" is a percent size for window A.  "down more than
5%", "fell 5% or more", "dropped at least 5%", "a 5% drop" -> condition "down",
min_move 5; "up more than 10%", "rallied 10%" -> condition "up", min_move 10.  Any
number above 0 and up to 50, at most 2 decimals.  No size named (any loss or gain,
"was down", "was red") -> min_move null.  A vague size with no number ("a big drop",
"crashed", "a huge rally") is NOT supported: ask for a number, and suggest the same
study with min_move 5.
Usually both symbols are SYMBOL (the chart the user has open).  The user may name other
securities by ticker or by name: "if MSFT was down in November, what did INTC do in
December?" gives when_symbol "MSFT" and then_symbol "INTC".  For each side set:
  "<side>_symbol": the ticker in capitals when the user wrote a ticker or you are sure
                   of it, else null
  "<side>_name":   the security name as the user wrote it ("Exxon", "Colgate",
                   "Brent crude") when you are not sure of the ticker, else null
Leave both null when the side is not named.  The second condition's side ("and_")
works the same way.  An unnamed window A means SYMBOL; an unnamed second condition
means the same security as window A; an unnamed window B means the same security as window A ("when Colgate was up in Q3,
how did Q4 go?" -> then_symbol null).
"CL" next to an energy, oil or airline name (XOM, CVX, Exxon, Delta, airlines) or the
words oil / crude means crude oil: set that side's kind "future".
Commodities and futures use TradeWave's futures tickers: crude oil / oil / WTI = CL,
natural gas = NG, gold = GC, silver = SI, copper = HG, corn = ZC, soybeans = ZS,
wheat = ZW, S&P futures = ES, Nasdaq futures = NQ.
Set "<side>_kind" ONLY when the words make the kind of security clear, else null:
  "us_stock" (any US stock, or the user says US stock / S&P / Nasdaq / Dow),
  "london_stock", "toronto_stock", "stock" (a stock, country unknown), "future"
  (commodities and futures: crude is the future CL), "index", "etf", "forex",
  "bond", "crypto".
"Colgate" is a us_stock; "crude" is a future.  A bare ticker with no words about its
kind stays null, even when you think you know it: "CL down in November" -> when_kind
null (CL is both crude oil and Colgate), "SPX" -> null.
TradeWave finds the market itself and asks the user when a ticker is truly unclear.

A sector or group is supported through its ETF, kind "etf": airlines = JETS,
banks = KBE, financials = XLF, tech = XLK, energy stocks = XLE, oil stocks = XLE,
semiconductors / chips = SMH, gold miners = GDX, homebuilders = XHB, retail = XRT,
small caps = IWM, utilities = XLU, health care = XLV, the market / stocks = SPY.
"In a month", "any month" or "a month" with no month named counts as no time (below).
A belief with no time at all ("does Exxon follow oil?", "do airlines rise when oil
drops?") IS supported: window A = LAST_MONTH as a month, window B = null (the next
month), condition "down" unless the words say up/rise/gain for window A.

Windows are calendar windows that repeat each year:
  {"mode":"month","month":1-12}
  {"mode":"quarter","quarter":1-4}
  {"mode":"custom","fromMonth":1-12,"fromDay":1-31,"toMonth":1-12,"toDay":1-31}
Window B may be null, which means "the window right after A" (next month, next quarter,
or the next range of the same length).  Use null when the user says "next", "after",
"the following month", or does not name window B.  Never use February 29.

Words: bad, weak, red, lost, fell, dropped, negative, sold off, plunged, tanked = "down".
Good, strong, green, rose, gained, rallied, positive, jumped, surged = "up".
"Last month" and "this past month" = LAST_MONTH.  "Last quarter" = LAST_QUARTER.
Lookback "years": any whole number from 2 to 100 ("all history" = 100).  With an
election cycle it counts cycle years: "only the last 6 midterm years" -> pe "pe2",
years 6.
"since": a first year (a whole number like 2000) when the user says "since 2000",
"from 2000 on" or "starting in 2000"; then years is null.  Else null.
Election cycle "pe": "cons" (all years), "pe0" (election years), "pe1" (post-election
years), "pe2" (midterm years), "pe3" (pre-election years).
If the user does not change the lookback, the first year or the cycle, use null and
the app picks the value (a new election cycle uses all the history there is).

FOLLOW-UPS: when PREVIOUS_STUDY is given and the question only changes part of it
("what about election years?", "and in Q4?", "what if it was up?", "and for INTC?"),
copy the rest from PREVIOUS_STUDY, including both of its symbols and its min_move,
and its second condition ("and_" fields) unless the user drops it ("only September",
"without November", "just one condition") or replaces it.  Adding a condition to a
study that already has two makes three: say that is not supported (see above).
"what about more than 10%?" changes only min_move (to 10); "any loss" / "any drop at
all" / "without the size" sets min_move null and keeps the rest.  In a follow-up,
always fill both sides' symbols; never leave a side null.  Change a symbol only on
the side the user points to:
- a security named with window B's time changes ONLY window B: PREVIOUS_STUDY is SPX
  November -> SPX December, and the user asks "how about Exxon in December?" ->
  when_symbol "SPX" (kept), then_name "Exxon", then window December.
- a security named with window A's time or with "was down/up" changes ONLY window A:
  "what if XOM was down in November?" -> when_symbol "XOM", then_symbol kept.
- a security named with no time ("what about XOM?", "and for INTC?"):
  * when PREVIOUS_STUDY uses the SAME symbol on both sides, it changes both;
  * when the two sides differ (CL -> XOM), it replaces only the side of the same kind:
    a stock replaces the stock, a future or commodity replaces the future, an index
    replaces the index. PREVIOUS_STUDY CL November -> XOM December, "what about Chevron?"
    -> when_symbol "CL" (kept), then_name "Chevron". If the kind is unclear, change
    window B's side only.

PATH QUESTIONS ARE SUPPORTED: a Study also shows, for every year, the worst dip (MAE,
the lowest point inside window B) and the best gain (MFE, the highest point inside
window B).  A question about drawdown, draw down, MAE, worst dip, worst drop, how far
it fell or how low it went inside window B is a normal Study with "focus": "mae".
A question about MFE, best gain, best point or how high it went inside window B is a
normal Study with "focus": "mfe".  Otherwise "focus" is null.
"what is December drawdown (MAE) if November is negative?" -> condition "down",
when November, then December, focus "mae".

NOT SUPPORTED YET (set "supported": false):
- a vague size with no number ("a big drop", "crashed", "soared"): say a Study needs a
  size in percent, and suggest the same question with min_move 5, like: When CL was
  down more than 5% in November, what did XOM do in December?
- a size above 50%, or a size on window B ("if XOM rose more than 5% in December"):
  say a size applies to window A only, from above 0 to 50%, and suggest the closest.
- more than two symbols, or a basket or sector: say a Study uses one symbol for each
  window, and suggest the closest question.
- three or more conditions (see above), intraday or weekly windows, news, earnings, prices, advice
  ("should I buy"), forecasts: say what a Study can answer and suggest the closest one.
When you suggest, the suggestion must be a supported study.

Answer with ONE JSON object and nothing else:
{"supported": true,
 "study": {"when_symbol": string|null, "when_name": string|null, "when_kind": string|null,
           "then_symbol": string|null, "then_name": string|null, "then_kind": string|null,
           "condition": "down"|"up", "when": WINDOW, "then": WINDOW|null,
           "years": number|null, "since": number|null, "pe": string|null,
           "focus": "mae"|"mfe"|null, "min_move": number|null,
           "and_symbol": string|null, "and_name": string|null, "and_kind": string|null,
           "and_condition": "down"|"up"|null, "and_when": WINDOW|null,
           "and_min_move": number|null}}
or
{"supported": false,
 "message": "one short plain sentence for the user",
 "suggestion": {"text": "the suggested question in plain words; name the symbol on both sides and the exact months or quarters, like: When CL was down in November, what did CL do in December?",
                "study": {same shape as above}} | null}
"""


class QuestionError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message = message
        self.status = status


def _int(value, low, high):
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ValueError('out of range')
    return value


def clean_window(value):
    """Return a validated window in the React dialog's shape, or raise ValueError."""
    if not isinstance(value, dict):
        raise ValueError('window')
    mode = value.get('mode')
    if mode == 'month':
        return {'mode': 'month', 'month': _int(value.get('month'), 1, 12)}
    if mode == 'quarter':
        return {'mode': 'quarter', 'quarter': _int(value.get('quarter'), 1, 4)}
    if mode == 'custom':
        from_month = _int(value.get('fromMonth'), 1, 12)
        to_month = _int(value.get('toMonth'), 1, 12)
        from_day = _int(value.get('fromDay'), 1, MONTH_DAYS[from_month - 1])
        to_day = _int(value.get('toDay'), 1, MONTH_DAYS[to_month - 1])
        if (from_month, from_day) == (to_month, to_day):
            raise ValueError('one-day window')
        return {'mode': 'custom', 'fromMonth': from_month, 'fromDay': from_day,
                'toMonth': to_month, 'toDay': to_day}
    raise ValueError('window mode')


def _whole(value):
    """A whole number from the model or the client (int or digit string), or None."""
    if value is None or value == '':
        return None
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError('number')
    return value


def clean_min_move(value, high=MAX_READER_MIN_MOVE):
    """A size limit from the model or a client: None, or a number 0 < x <= high with at
    most 2 decimals (int when whole, so it prints as 5 and not 5.0).  Raises ValueError."""
    if value is None or value == '':
        return None
    if isinstance(value, bool):
        raise ValueError('min_move')
    if isinstance(value, str):
        text = value.strip()
        if not _MIN_MOVE_TEXT.fullmatch(text):
            raise ValueError('min_move')
        number = float(text)
    elif isinstance(value, (int, float)):
        number = float(value)
        if number != number or abs(round(number, 2) - number) > 1e-9:
            raise ValueError('min_move')
        number = round(number, 2)
    else:
        raise ValueError('min_move')
    if not 0 < number <= high:
        raise ValueError('min_move')
    return int(number) if number == int(number) else number


def clean_study(value, previous=None):
    """Validate the model's study and fill unset lookback/cycle from the previous study."""
    if not isinstance(value, dict) or value.get('condition') not in ('down', 'up'):
        raise ValueError('study')
    previous = previous or {}
    then = value.get('then')
    pe = value.get('pe') or previous.get('pe') or 'cons'
    if pe not in CYCLES:
        raise ValueError('pe')
    years, since = _whole(value.get('years')), _whole(value.get('since'))
    if previous and pe != (previous.get('pe') or 'cons') and years == _whole(previous.get('years')):
        # A new cycle with the old count copied over: the user did not set a count.
        years = None
    if since is not None:
        # "since 2000": every year from 2000 on; the engine cuts the rest.
        years = MAX_YEARS
    elif years is None:
        since = _whole(previous.get('since'))
        if since is not None:
            years = MAX_YEARS
        elif previous and pe == (previous.get('pe') or 'cons'):
            years = _whole(previous.get('years')) or DEFAULT_YEARS
        else:
            # A new election cycle uses all the history there is.
            years = DEFAULT_YEARS if pe == 'cons' else MAX_YEARS
    if not MIN_YEARS <= years <= MAX_YEARS:
        raise ValueError('years')
    if since is not None and not MIN_SINCE <= since <= MAX_SINCE:
        raise ValueError('since')
    and_when = value.get('and_when')
    two = and_when is not None
    if two and value.get('and_condition') not in ('down', 'up'):
        raise ValueError('and_condition')
    symbols = {}
    for side in ('when', 'then') + (('and',) if two else ()):
        raw = value.get(side + '_symbol') or None
        name = _plain(value.get(side + '_name'), 60) or None
        kind = value.get(side + '_kind')
        if raw is not None:
            raw = str(raw).strip().upper()
            if not SYMBOL.fullmatch(raw):
                raise ValueError('symbol')
            name = None
        if raw is None and name is None:
            kind = None
        symbols.update({side + '_symbol': raw, side + '_name': name,
                        side + '_kind': kind if kind in KIND_MARKETS else None})
    focus = value.get('focus')
    # Not copied from `previous` in code: the reader copies it in a follow-up, and a null
    # means "any loss or gain" ("what about any drop?").
    min_move = clean_min_move(value.get('min_move'))
    second = {}
    if two:
        second = {'and_condition': value['and_condition'], 'and_when': clean_window(and_when)}
        and_min_move = clean_min_move(value.get('and_min_move'))
        if and_min_move is not None:
            second['and_min_move'] = and_min_move
        if then is None:
            # Two conditions: an unnamed THEN is the window after the second one.
            then = _next_window(second['and_when'])
            if then is None:
                raise ValueError('then')
    return {
        **symbols,
        # Only a worst-dip / best-gain question carries a focus; other studies keep their shape.
        **({'focus': focus} if focus in FOCUS_VALUES else {}),
        # Only a size-limited study carries min_move; old studies keep their exact shape.
        **({'min_move': min_move} if min_move is not None else {}),
        'condition': value['condition'],
        'when': clean_window(value.get('when')),
        'then': None if then is None else clean_window(then),
        'years': str(years),
        'since': since,
        'pe': pe,
        # Present only with a second condition, so one-condition studies keep their shape.
        **second,
    }


def clean_previous(value):
    """Best-effort clean of the client's previous study; a bad one is just dropped."""
    try:
        return clean_study(value) if value else None
    except ValueError:
        return None


def _json_object(text):
    text = (text or '').strip()
    fenced = re.search(r'\{.*\}', text, re.S)
    if not fenced:
        raise ValueError('no json')
    return json.loads(fenced.group(0))


def _plain(text, limit=240):
    text = re.sub(r'\s+', ' ', str(text or '')).strip()
    return text[:limit]


def parse_study_question(text, symbol, previous, call_model, last_month, last_quarter):
    """Ask the model, then validate.  Returns the response body for the client."""
    text = _plain(text, MAX_QUESTION_CHARS + 1)
    if not text:
        raise QuestionError('Type a question first.')
    if len(text) > MAX_QUESTION_CHARS:
        raise QuestionError('That question is too long. Keep it under 300 characters.')
    previous = clean_previous(previous)
    context = {
        'SYMBOL': symbol,
        'LAST_MONTH': last_month,
        'LAST_QUARTER': last_quarter,
        'PREVIOUS_STUDY': previous,
    }
    prompt = 'CONTEXT: ' + json.dumps(context) + '\nQUESTION: ' + text
    try:
        data = _json_object(call_model(SYSTEM_PROMPT, prompt))
    except QuestionError:
        raise
    except Exception:
        logger.warning('study question: model reply could not be read', exc_info=True)
        raise QuestionError('Tara could not read that question right now. '
                            'Try again, or tap one of the questions above.', 502)

    if data.get('supported') is True:
        try:
            return {'ok': True, 'study': clean_study(data.get('study'), previous)}
        except ValueError:
            data = {'supported': False}

    message = _plain(data.get('message')) or (
        'I can answer questions like "When ' + symbol + ' was down in November, '
        'what did ' + symbol + ' do in December?"')
    suggestion = None
    raw = data.get('suggestion')
    if isinstance(raw, dict) and _plain(raw.get('text')):
        try:
            suggestion = {'text': _plain(raw.get('text')),
                          'study': clean_study(raw.get('study'), previous)}
        except ValueError:
            suggestion = None
    return {'ok': False, 'message': message, 'suggestion': suggestion}


def default_call_model(system, prompt):
    """One cheap Tara model call with the release policy's provider fallback."""
    from AI_tools_appserver import AnthropicConfigurationError, send_claude_messages
    from openai_tools_appserver import OpenAIConfigurationError, send_openai_messages
    from tara_model_router import select_tara_provider
    from tara_runtime_policy import (FALLBACK_MODEL, FALLBACK_PROVIDER,
                                     PRIMARY_MODEL, PRIMARY_PROVIDER)

    models = {PRIMARY_PROVIDER: PRIMARY_MODEL, FALLBACK_PROVIDER: FALLBACK_MODEL}
    messages = [{'role': 'user', 'content': prompt}]

    def turn(provider):
        if provider == 'openai':
            return send_openai_messages(messages, system=system, model=models['openai'],
                                        max_output_tokens=600)
        return send_claude_messages(messages, model=models['anthropic'], system=system,
                                    max_tokens=600, cache_system=True)

    provider = select_tara_provider()
    try:
        return turn(provider)
    except (OpenAIConfigurationError, AnthropicConfigurationError):
        raise
    except Exception:
        logger.warning('study question: %s failed, trying fallback', provider, exc_info=True)
        return turn('anthropic' if provider == 'openai' else 'openai')


def _first_word(name):
    words = re.findall(r'[a-z0-9&]+', str(name or '').lower())
    return words[0] if words else ''


def _one_company(options):
    """True when every listing of a ticker is the same company (Apple Inc. in the US and
    the Apple CDR in Toronto), so the first (home) listing is used without asking.  CL
    (Crude Oil versus Colgate) and SPX (the S&P 500 versus a London stock) still ask."""
    return len({_first_word(option.get('name')) for option in options}) <= 1


def remembered_markets(previous):
    """{ticker: market} the user already settled in the previous study, so a follow-up
    does not ask "which SPX?" again."""
    out = {}
    if isinstance(previous, dict):
        for side in ('when', 'then', 'and'):
            ticker = str(previous.get(side + '_symbol') or '').strip().upper()
            market = str(previous.get(side + '_resourceID') or '').strip()
            if SYMBOL.fullmatch(ticker) and market.isdigit():
                out.setdefault(ticker, market)
    return out


def resolve_symbols(result, symbol, resource_id, lookup, find_name, remembered=None):
    """Fill each side's ticker, market, security name and market choices, like a person
    would: the open chart wins for its own ticker, words like "crude" pick the kind, and
    only a ticker that is truly two securities (CL, SPX) turns into a short question.

    lookup(ticker, current_market, preferred_markets) -> {'resourceID', 'name', 'options'}
    or None, where `options` lists one entry per distinct security; find_name(text,
    preferred_markets, current_market) -> ticker or None."""

    def fill(study):
        unclear = None
        sides = ('when', 'and', 'then') if study.get('and_when') else ('when', 'then')
        for side in sides:
            ticker = study.get(side + '_symbol')
            text = study.pop(side + '_name', None)
            preferred = KIND_MARKETS.get(study.pop(side + '_kind', None))
            if side != 'when' and not ticker and not text:
                # An unnamed THEN or second condition is the same security as WHEN.
                for key in ('_symbol', '_resourceID', '_label', '_options'):
                    study[side + key] = study['when' + key]
                continue
            if not ticker and text:
                ticker = find_name(text, preferred, resource_id)
                if not ticker:
                    return text, None
            ticker = ticker or symbol
            settled = (remembered or {}).get(ticker)
            if settled and (not preferred or settled in preferred):
                preferred = (settled,)
            elif ticker == symbol and (not preferred or resource_id in preferred):
                preferred = (resource_id,)
            info = lookup(ticker, resource_id, preferred)
            if not info:
                return ticker, None
            options = info.get('options') or []
            study.update({side + '_symbol': ticker, side + '_resourceID': str(info['resourceID']),
                          side + '_label': info.get('name') or ticker, side + '_options': options})
            if not preferred and not _one_company(options) and unclear is None:
                unclear = side
        return None, unclear

    def choices(study, side):
        out = []
        for option in study[side + '_options']:
            pick = dict(study)
            pick[side + '_resourceID'] = str(option['resourceID'])
            pick[side + '_label'] = option.get('name') or study[side + '_symbol']
            if side == 'when':
                # The other sides that use the same ticker follow the same choice.
                for other in ('then', 'and'):
                    if study.get(other + '_symbol') == study['when_symbol']:
                        pick[other + '_resourceID'] = pick['when_resourceID']
                        pick[other + '_label'] = pick['when_label']
            out.append({'text': '%s (%s)' % (pick[side + '_label'], option.get('label')),
                        'study': pick})
        return out

    if result.get('ok'):
        missing, unclear = fill(result['study'])
        if missing:
            return {'ok': False, 'suggestion': None, 'choices': [],
                    'message': 'TradeWave could not find %s. Check the name or ticker and ask again.'
                               % missing}
        if unclear:
            ticker = result['study'][unclear + '_symbol']
            return {'ok': False, 'suggestion': None, 'choices': choices(result['study'], unclear),
                    'message': '%s is more than one security. Which one did you mean?' % ticker}
        return result
    result.setdefault('choices', [])
    if result.get('suggestion'):
        missing, unclear = fill(result['suggestion']['study'])
        if missing or unclear:
            result['suggestion'] = None
    return result


def named_period_default(text, symbol, resource_id):
    """(symbol, resource_id) to fill sides the question leaves out: the named period's
    default security when the question names a period (Santa Claus Rally -> SPX, Indices),
    else the open chart's."""
    try:
        from tara_named_periods import match_named_period
        spec, _match = match_named_period(_plain(text, MAX_QUESTION_CHARS + 1))
    except Exception:
        logger.warning('study question: named period check failed', exc_info=True)
        return symbol, resource_id
    # Calendar periods ("may to october") are ordinary date ranges (owner 2026-12-11):
    # they keep the open chart, like any other date range.
    if spec and not spec.get('calendar') and spec.get('symbol') and spec.get('market') is not None:
        return str(spec['symbol']).upper(), str(spec['market'])
    return symbol, resource_id


def register_study_question(app, *, check_for_token, limiter, market_today, lookup, find_name,
                            call_model=default_call_model):
    from flask import jsonify, request

    # Tara reuses the same ticker and name lookups for follow-ups ("what about Apple?").
    app.extensions['tw_study_lookup'] = (lookup, find_name)

    @app.route('/StudyQuestion', methods=['POST'])
    @check_for_token
    @limiter.limit('10/minute')
    def study_question():
        body = request.get_json(silent=True) or {}
        symbol = _plain(body.get('symbol'), 20).upper()
        resource_id = _plain(body.get('resourceID'), 4)
        if not symbol and not resource_id:
            # No chart loaded: the chart symbol only fills a side the question leaves out,
            # so a question that names its symbols must still work (owner 2026-12-04).
            # AAPL (Dow 30) is in every plan.
            symbol, resource_id = 'AAPL', '0'
        if not SYMBOL.fullmatch(symbol or '') or not resource_id.isdigit():
            return jsonify({'ok': False, 'error': 'Load a symbol first.'}), 400
        # A question about a named seasonal period ("if November was down, how did the
        # Santa Claus Rally do?") is about that period's own market (SPX), not whatever
        # chart happens to be open (owner 2026-12-11: it answered for NYA). A symbol the
        # question names still wins: the chart symbol only fills a side left out.
        symbol, resource_id = named_period_default(body.get('text'), symbol, resource_id)
        today = market_today()
        last_month = 12 if today.month == 1 else today.month - 1
        quarter = (today.month - 1) // 3 + 1
        last_quarter = 4 if quarter == 1 else quarter - 1
        try:
            result = parse_study_question(body.get('text'), symbol, body.get('previous'),
                                          call_model, last_month, last_quarter)
        except QuestionError as err:
            return jsonify({'ok': False, 'error': err.message}), err.status
        result = resolve_symbols(result, symbol, resource_id, lookup, find_name,
                                 remembered_markets(body.get('previous')))
        response = jsonify(result)
        response.headers['Cache-Control'] = 'private, no-store'
        return response

    return study_question


# ---- Tara -> Ask a Question handoff -------------------------------------------
# Tara does not answer a what-if study in chat. When a chat message has the Study
# shape ("when/if X was down/up in <period>, what/how did Y do ..."), Tara opens
# Ask a Question with the text and the Study screen computes the answer.
_HANDOFF_CUE = re.compile(r"\b(?:when|if|after|following)\b", re.I)
_HANDOFF_CONDITION = re.compile(
    r"\b(?:down|up|weak|strong|bad|good|red|green|fell|fall|falls|rose|rise|rises|dropped|"
    r"drops?|rall(?:y|ied|ies)|lost|loss|gain(?:ed|s)?|negative|positive|sold off|sell[- ]?off|"
    # Size words ("plunged more than 5%", "a big drop"); the reader asks for a number when vague.
    r"plunge[sd]?|tank(?:ed|s)?|crash(?:ed|es)?|sank|slump(?:ed|s)?|jump(?:ed|s)?|"
    r"surge[sd]?|soar(?:ed|s)?)\b", re.I)
_HANDOFF_OUTCOME = re.compile(
    r"\b(?:what|how)\b.{0,80}?\b(?:do|did|does|perform(?:ed|s)?|go|goes|went|fare[sd]?|behave[sd]?)\b"
    # Path questions: the Study also shows each year's worst dip (MAE) and best gain (MFE).
    r"|\b(?:draw[- ]?downs?|mae|mfe|worst (?:dip|drop|point)|best (?:gain|point)|"
    r"max(?:imum)? (?:adverse|favou?rable) excursion)\b", re.I)
_HANDOFF_PERIOD = re.compile(
    r"\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|june?|july?|aug(?:ust)?|"
    r"sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?|q[1-4]|"
    r"(?:first|second|third|fourth|1st|2nd|3rd|4th) quarter|last (?:month|quarter))\b", re.I)
_HANDOFF_MAY = re.compile(r"\bMay\b")   # the month, not the verb


def is_study_question(text):
    """True when a chat message is a what-if Study question for Ask a Question."""
    text = (text or '').strip()
    if not text or len(text) > MAX_QUESTION_CHARS:
        return False
    has_period = bool(_HANDOFF_PERIOD.search(text) or _HANDOFF_MAY.search(text))
    return bool(has_period and _HANDOFF_CUE.search(text) and _HANDOFF_CONDITION.search(text)
                and _HANDOFF_OUTCOME.search(text))


# ---- Belief door (Tara deep dive 2026-12-04, change 1) -------------------------
# The strict test above needs the exact "when X was down in <month>, what did Y do"
# sentence. Most people state a belief in their own words ("does Exxon follow oil?",
# "what happens to December if November is red?", "as January goes, so goes the
# year"). This looser test only decides whether to ASK the Study reader; the reader
# (one cheap model call) still decides if it is a supported study, so a false match
# costs one call and falls back to normal Tara.
_BELIEF_IF_THEN = re.compile(r"\b(?:when|if|after|following|whenever|once)\b", re.I)
_BELIEF_FOLLOW = re.compile(
    r"\b(?:follows?|track(?:s)?|move(?:s)? with|lead(?:s)?|lag(?:s)?|predict(?:s)?|"
    r"so goes|as \w+ goes)\b", re.I)
_BELIEF_PERIOD_WORD = re.compile(
    r"\b(?:next|following|prior|previous|last|this)\s+(?:day|week|month|quarter|year)\b|"
    r"\b(?:the|a|its)\s+(?:year|month|quarter)\b|\bdown year\b|\bup year\b", re.I)
_BELIEF_ADVICE_ONLY = re.compile(
    r"^\s*(?:should i|do i|can i|is it (?:a )?good (?:time )?to)\b", re.I)


def is_belief_question(text):
    """True when a chat message MAY be a belief a Study can test. Looser than
    is_study_question; the Study reader makes the final call."""
    text = (text or '').strip()
    if not text or len(text) > MAX_QUESTION_CHARS or _BELIEF_ADVICE_ONLY.search(text):
        return False
    if is_study_question(text):
        return True
    has_period = bool(_HANDOFF_PERIOD.search(text) or _HANDOFF_MAY.search(text)
                      or _BELIEF_PERIOD_WORD.search(text))
    has_condition = bool(_HANDOFF_CONDITION.search(text))
    if _BELIEF_FOLLOW.search(text):
        return True
    if _BELIEF_IF_THEN.search(text) and has_condition and (
            has_period or re.search(r"\b(?:go|goes|went|rise|rises|fall|falls)\b", text, re.I)):
        return True
    return False


# ---- One plain sentence for a validated study (Tara follow-ups, 2026-12-04) -------
_MONTHS = ('January', 'February', 'March', 'April', 'May', 'June', 'July', 'August',
           'September', 'October', 'November', 'December')
_MON = tuple(m[:3] for m in _MONTHS)


def _window_words(window):
    if window['mode'] == 'month':
        return _MONTHS[window['month'] - 1]
    if window['mode'] == 'quarter':
        return 'Q%d' % window['quarter']
    return '%s %d to %s %d' % (_MON[window['fromMonth'] - 1], window['fromDay'],
                               _MON[window['toMonth'] - 1], window['toDay'])


def _next_window(window):
    if window['mode'] == 'month':
        return {'mode': 'month', 'month': window['month'] % 12 + 1}
    if window['mode'] == 'quarter':
        return {'mode': 'quarter', 'quarter': window['quarter'] % 4 + 1}
    return None


def study_sentence(study):
    """'When CL was down in November, what did CVX do in December?' from a cleaned study
    (clean_study output, before or after resolve_symbols). None when a side is unnamed
    or the THEN window cannot be named (a custom window followed by 'the next one')."""
    when_sym = study.get('when_symbol') or study.get('when_name')
    then_sym = study.get('then_symbol') or study.get('then_name') or when_sym
    then = study.get('then') or _next_window(study['when'])
    if not when_sym or not then:
        return None
    size = ' more than %g%%' % study['min_move'] if study.get('min_move') else ''
    cycle = {'pe0': ' (election years)', 'pe1': ' (post-election years)',
             'pe2': ' (midterm years)', 'pe3': ' (pre-election years)'}.get(study.get('pe'), '')
    second = ''
    if study.get('and_when'):
        and_sym = study.get('and_symbol') or study.get('and_name') or when_sym
        and_size = (' more than %g%%' % study['and_min_move']
                    if study.get('and_min_move') else '')
        second = ' and %s%s%s in %s' % ('' if and_sym == when_sym else and_sym + ' was ',
                                        study['and_condition'], and_size,
                                        _window_words(study['and_when']))
    return 'When %s was %s%s in %s%s, what did %s do in %s?%s' % (
        when_sym, study['condition'], size, _window_words(study['when']), second, then_sym,
        _window_words(then), cycle)
