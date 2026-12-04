"""Study sentences on the server (TW-TASK-0038 share).

A shared study is a public page, so its words must come from the server, never from
text the browser sends. These functions are a line-for-line port of the formatting
helpers in ``web-react/src/components/StudyDialog.js`` (resolveWindow, autoThenWindow,
buildStudyQuery, studySentence, studyVerdict, studyMeaning, studyLiveLine,
studyYearsLabel). They only format numbers the engine already returned; there is no
new math. ``tests/test_study_text.py`` pins the same strings the React tests show.
"""

import math

MONTH_NAMES = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August',
               'September', 'October', 'November', 'December']
MONTH_SHORT = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
MONTH_DAYS = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
QUARTERS = [(1, 1, 90), (2, 4, 91), (3, 7, 92), (4, 10, 92)]
CYCLE_WORD = {'cons': '', 'pe0': 'election', 'pe1': 'post-election', 'pe2': 'midterm',
              'pe3': 'pre-election'}
CYCLE_NOTE = {'cons': '', 'pe0': 'election years only', 'pe1': 'post-election years only',
              'pe2': 'midterm years only', 'pe3': 'pre-election years only'}
LOOKBACK_LABEL = {10: '10 years', 15: '15 years', 20: '20 years', 25: '25 years',
                  30: '30 years', 100: 'All years'}


def _mmdd(month, day):
    return '%02d-%02d' % (month, day)


def _day_of_year(month, day):
    return sum(MONTH_DAYS[:month - 1]) + day


def _from_day_of_year(value):
    day = ((value - 1) % 365) + 1
    month = 1
    while day > MONTH_DAYS[month - 1]:
        day -= MONTH_DAYS[month - 1]
        month += 1
    return month, day


def _short_date(month, day):
    return '%s %d' % (MONTH_SHORT[month - 1], day)


def resolve_window(choice):
    """A window choice -> start (MM-DD), inclusive days, name, phrase."""
    if choice['mode'] == 'quarter':
        quarter, start_month, days = QUARTERS[choice['quarter'] - 1]
        name = 'Q%d' % quarter
        return {'start': _mmdd(start_month, 1), 'days': days, 'name': name, 'phrase': 'in ' + name}
    if choice['mode'] == 'custom':
        start = _day_of_year(choice['fromMonth'], choice['fromDay'])
        end = _day_of_year(choice['toMonth'], choice['toDay'])
        name = '%s to %s' % (_short_date(choice['fromMonth'], choice['fromDay']),
                             _short_date(choice['toMonth'], choice['toDay']))
        return {'start': _mmdd(choice['fromMonth'], choice['fromDay']),
                'days': ((end - start + 365) % 365) + 1, 'name': name, 'phrase': 'from ' + name}
    month = choice['month']
    return {'start': _mmdd(month, 1), 'days': MONTH_DAYS[month - 1], 'name': MONTH_NAMES[month - 1],
            'phrase': 'in ' + MONTH_NAMES[month - 1]}


def auto_then_window(when):
    if when['mode'] == 'month':
        return {'mode': 'month', 'month': 1 if when['month'] == 12 else when['month'] + 1}
    if when['mode'] == 'quarter':
        return {'mode': 'quarter', 'quarter': 1 if when['quarter'] == 4 else when['quarter'] + 1}
    days = resolve_window(when)['days']
    first = _day_of_year(when['fromMonth'], when['fromDay']) + days
    start_month, start_day = _from_day_of_year(first)
    end_month, end_day = _from_day_of_year(first + days - 1)
    return {'mode': 'custom', 'fromMonth': start_month, 'fromDay': start_day,
            'toMonth': end_month, 'toDay': end_day}


def condition_text(condition, min_move=None):
    """'down', or 'down more than 5%' with a size limit (conditionText in React)."""
    return '%s more than %g%%' % (condition, min_move) if min_move else condition


def study_query(study):
    """A cleaned saved-study dict -> the query the dialog builds (buildStudyQuery)."""
    when = resolve_window(study['when'])
    then = resolve_window(study['then'] or auto_then_window(study['when']))
    when_symbol = study['when_symbol'].upper()
    then_symbol = (study['then_symbol'] or when_symbol).upper()
    return {
        'when_symbol': when_symbol, 'when_resourceID': study['when_resourceID'],
        'then_symbol': then_symbol, 'then_resourceID': study['then_resourceID'],
        'when_subject': '%s %s' % (when_symbol, when['name']),
        'then_subject': '%s %s' % (then_symbol, then['name']),
        'condition': study['condition'],
        'when_start': when['start'], 'when_days': when['days'],
        'then_start': then['start'], 'then_days': then['days'],
        'years': int(study['years']), 'since': study.get('since'), 'pe': study.get('pe') or 'cons',
        'when_phrase': when['phrase'], 'then_phrase': then['phrase'],
        'min_move': study.get('min_move'),
        'condition_text': condition_text(study['condition'], study.get('min_move')),
    }


def study_params(query):
    """The /Study query string values (studyQueryParams in studyService.js)."""
    params = {
        'resourceID': query['when_resourceID'], 'symbol': query['when_symbol'],
        'then_resourceID': query['then_resourceID'], 'then_symbol': query['then_symbol'],
        'condition': query['condition'],
        'when_start': query['when_start'], 'when_days': str(query['when_days']),
        'then_start': query['then_start'], 'then_days': str(query['then_days']),
        'years': str(query['years']), 'pe': query['pe'],
    }
    if query.get('since'):
        params['since'] = str(query['since'])
    if query.get('min_move'):
        params['min_move'] = '%g' % query['min_move']
    return params


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def signed_percent(value):
    if not _is_number(value):
        return '-'
    return '%s%.2f%%' % ('+' if value > 0 else '', value)


def whole_percent(value):
    # Math.round, not Python's round-half-to-even.
    return '%d%%' % math.floor(value + 0.5) if _is_number(value) else '-'


def _years_word(count):
    return 'year' if count == 1 else 'years'


def _times_word(count):
    return 'time' if count == 1 else 'times'


def _cond(query):
    return query.get('condition_text') or query['condition']


def study_sentence(query):
    note = ', '.join(part for part in (CYCLE_NOTE.get(query['pe'], ''),
                                       'since %s' % query['since'] if query.get('since') else '') if part)
    text = 'When %s was %s %s, what did %s do %s?' % (
        query['when_symbol'], _cond(query), query['when_phrase'],
        query['then_symbol'], query['then_phrase'])
    return text + (' (%s)' % note if note else '')


def study_verdict(response, query):
    summary = response.get('summary') or {}
    matching, others = summary.get('matching'), summary.get('others')
    if not matching or not matching.get('count'):
        return ['%s was never %s in these years.' % (query['when_subject'], _cond(query))]
    count = matching['count']
    lines = ['%s was %s in %s of %s years. In %s, %s rose %s %s (%s), average %s.' % (
        query['when_subject'], _cond(query), response['matched_count'], response['pair_count'],
        'that 1 year' if count == 1 else 'those %d years' % count, query['then_subject'],
        matching['up'], _times_word(matching['up']), whole_percent(matching.get('pct_up')),
        signed_percent(matching.get('average')))]
    if others and others.get('count'):
        lines.append('In the other %d %s, %s rose %s %s (%s).' % (
            others['count'], _years_word(others['count']), query['then_subject'], others['up'],
            _times_word(others['up']), whole_percent(others.get('pct_up'))))
    return lines


def study_meaning(response, query):
    summary = response.get('summary') or {}
    matching, others = summary.get('matching') or {}, summary.get('others') or {}
    if (not matching.get('count') or not others.get('count')
            or not _is_number(matching.get('pct_up')) or not _is_number(others.get('pct_up'))):
        return ''
    gap = matching['pct_up'] - others['pct_up']
    tilt = ('was weaker than usual' if gap <= -10 else
            'was stronger than usual' if gap >= 10 else 'did about the same as usual')
    fewest = min(matching['count'], others['count'])
    few = (' One group has only %d years, so this is a weak signal.' % fewest) if fewest < 8 else ''
    return 'When %s was %s, %s %s: it rose %s of the time, against %s in the other years.%s' % (
        query['when_subject'], _cond(query), query['then_subject'], tilt,
        whole_percent(matching['pct_up']), whole_percent(others['pct_up']), few)


def study_live_line(live, query):
    if not live:
        return ''
    prefix = '%s: ' % live['when_year']
    if live['when_state'] == 'waiting':
        return '%s%s has not started yet.' % (prefix, query['when_subject'])
    if live['when_state'] == 'running':
        return '%s%s is still under way.' % (prefix, query['when_subject'])
    when_return = ' (%s)' % signed_percent(live['when_return']) if _is_number(live.get('when_return')) else ''
    met = ('was not %s' if live.get('condition_met') is False else 'was %s') % _cond(query)
    then_text = '%s has not started yet.' % query['then_subject']
    if live['then_state'] == 'running':
        so_far = (' (%s so far)' % signed_percent(live['then_return'])
                  if _is_number(live.get('then_return')) else '')
        then_text = '%s is under way%s.' % (query['then_subject'], so_far)
    elif live['then_state'] == 'done':
        then_text = ('%s finished at %s.' % (query['then_subject'], signed_percent(live['then_return']))
                     if _is_number(live.get('then_return')) else '%s has finished.' % query['then_subject'])
    return '%s%s %s%s. %s' % (prefix, query['when_subject'], met, when_return, then_text)


def study_years_label(response, query):
    used = response.get('pair_count')
    if not _is_number(used):
        return LOOKBACK_LABEL.get(query['years'], '%d years' % query['years'])
    word = CYCLE_WORD.get(query['pe'], '')
    first = ' since %s' % response['first_year'] if response.get('first_year') else ''
    all_history = ' (all the history there is)' if not query.get('since') and used < query['years'] else ''
    return '%d %s%s%s%s' % (used, word + ' ' if word else '', _years_word(used), first, all_history)


def study_text(response, query):
    """Every sentence the shared page shows."""
    return {
        'sentence': study_sentence(query),
        'years_label': study_years_label(response, query),
        'verdict': study_verdict(response, query),
        'meaning': study_meaning(response, query),
        'live': study_live_line(response.get('live'), query),
        'when_subject': query['when_subject'],
        'then_subject': query['then_subject'],
        # Only a size-limited study needs it (the shared page's column header and card).
        **({'condition_text': _cond(query)} if query.get('min_move') else {}),
    }
