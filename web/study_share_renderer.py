"""Shared study page + image card (TW-TASK-0038).

Writes ``/var/www/tradewave/s/{id}/index.html`` and ``card.png`` (1200x630, the
picture X, Reddit and StockTwits show) from a frozen record the appserver built in
``appserver/appserver/study_share.py``. Every word and number comes from that record
(engine numbers + server-built sentences); this file only lays them out and escapes
them. Owner decisions: public, no login, ``noindex``, kept until the owner deletes it.
"""

import html
import os
import re
import shutil
import sys
import textwrap
from datetime import datetime
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.ticker

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))
import config

SHARE_ROOT = os.environ.get('TW2_STUDY_SHARE_ROOT', '/var/www/tradewave/s')
SHARE_ID = re.compile(r'[0-9a-f]{12}')
DOMAIN_ROOT = (config.domain_root.rstrip('/') + '/') if config.domain_root else 'https://tw2.trxstat.com/'
GREEN, RED, GREY = '#2e9d4f', '#d0453a', '#8a8f9c'
BG, TEXT, MUTED, BLUE = '#10141f', '#f2f4f8', '#a9b0c0', '#4a7dff'


def _num(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _signed(value):
    return '%s%.2f%%' % ('+' if value > 0 else '', value) if _num(value) else '-'


def _plain(value):
    return '%.2f%%' % value if _num(value) else '-'


def _shared_on(created):
    try:
        when = datetime.strptime(created, '%Y-%m-%dT%H:%M:%SZ')
    except (TypeError, ValueError):
        return ''
    return '%s %d, %d' % (when.strftime('%B'), when.day, when.year)


def _wrap(text, width, max_lines):
    lines = textwrap.wrap(text, width) or ['']
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1][:max(0, width - 3)].rstrip() + '...'
    return '\n'.join(lines)


def draw_card(record, path):
    """The 1200x630 image card: question, the plain answer, and the year bars."""
    text, response = record['text'], record['response']
    pairs = response.get('pairs') or []
    fig = plt.figure(figsize=(12, 6.3), dpi=100, facecolor=BG)
    trade = fig.text(0.04, 0.92, 'Trade', color=TEXT, fontsize=24, fontweight='bold', va='center')
    # "Wave" starts where "Trade" really ends (font widths differ by box).
    box = trade.get_window_extent(renderer=fig.canvas.get_renderer())
    fig.text(box.x1 / fig.bbox.width, 0.92, 'Wave', color=BLUE, fontsize=24, fontweight='bold', va='center')
    fig.text(0.96, 0.92, 'Ask a Question', color=MUTED, fontsize=16, ha='right', va='center')
    fig.text(0.04, 0.80, _wrap(text['sentence'], 52, 2), color=TEXT, fontsize=26,
             fontweight='bold', va='top', linespacing=1.25)
    fig.text(0.04, 0.635, 'Looking back ' + text['years_label'], color=MUTED, fontsize=15, va='top')
    headline = text['meaning'] or (text['verdict'] or [''])[0]
    fig.text(0.04, 0.575, _wrap(headline, 92, 3), color=TEXT, fontsize=16, va='top', linespacing=1.35)
    if pairs:
        ax = fig.add_axes([0.04, 0.13, 0.92, 0.25], facecolor=BG)
        values = [p.get('then_return') or 0 for p in pairs]
        colors = [(GREEN if v >= 0 else RED) if p.get('matched') else GREY for p, v in zip(pairs, values)]
        ax.bar(range(len(pairs)), values, color=colors, width=0.72)
        ax.axhline(0, color=MUTED, linewidth=0.8)
        step = max(1, len(pairs) // 10)
        ticks = list(range(0, len(pairs), step))
        ax.set_xticks(ticks)
        ax.set_xticklabels([str(pairs[i]['then_year']) for i in ticks], color=MUTED, fontsize=11)
        ax.tick_params(axis='y', colors=MUTED, labelsize=10)
        ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: '%d%%' % v))
        for side in ax.spines.values():
            side.set_visible(False)
    # Two conditions: the server's own clause ("CL September and CL November were both up").
    clause = text.get('when_clause') or '%s was %s' % (
        text['when_subject'],
        text.get('condition_text') or response.get('request', {}).get('condition', ''))
    fig.text(0.04, 0.045, 'Colored bars: %s, years when %s. Grey: the other years.' % (
        text['then_subject'], clause), color=MUTED, fontsize=12)
    fig.text(0.96, 0.045, 'History only, not a forecast', color=MUTED, fontsize=12, ha='right')
    fig.savefig(path, facecolor=BG, dpi=100)
    plt.close(fig)


PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta name="robots" content="noindex">
<title>{title}</title>
<meta name="description" content="{description}">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{description}">
<meta property="og:type" content="article">
<meta property="og:url" content="{url}">
<meta property="og:image" content="{image}">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{title}">
<meta name="twitter:description" content="{description}">
<meta name="twitter:image" content="{image}">
<link rel="icon" type="image/png" href="/favicon.png">
<link rel="stylesheet" href="/_static/report.css">
<style>
.tw-share {{ max-width: 860px; margin: 0 auto; padding: 28px 18px 40px; color: #1d2330; font: 16px/1.5 Arial, Helvetica, sans-serif; }}
.tw-share-tag {{ color: #3b63d6; font-size: 13px; font-weight: 700; letter-spacing: .06em; text-transform: uppercase; }}
.tw-share h1 {{ margin: 6px 0 4px; font-size: 27px; line-height: 1.25; }}
.tw-share-meta {{ margin: 0 0 18px; color: #5d6577; font-size: 14px; }}
.tw-share-verdict {{ margin: 0 0 6px; font-size: 18px; }}
.tw-share-verdict b {{ font-weight: 700; }}
.tw-share-meaning {{ margin: 14px 0; padding: 10px 14px; border-left: 4px solid #3b63d6; background: #eef2fd; border-radius: 4px; }}
.tw-share-live {{ color: #5d6577; font-size: 15px; }}
.tw-share-card {{ display: block; width: 100%; height: auto; margin: 18px 0; border-radius: 10px; }}
.tw-share table {{ width: 100%; border-collapse: collapse; margin: 10px 0 22px; font-size: 14px; font-variant-numeric: tabular-nums; }}
.tw-share th, .tw-share td {{ padding: 6px 8px; border-bottom: 1px solid #e2e5ec; text-align: right; white-space: nowrap; }}
.tw-share th:first-child, .tw-share td:first-child {{ text-align: left; }}
.tw-share thead th {{ color: #5d6577; font-size: 12.5px; }}
.tw-share-bar {{ width: 34%; }}
.tw-share-bar span {{ display: inline-block; height: 10px; border-radius: 2px; vertical-align: middle; }}
.tw-share-matched td {{ background: #fff6ea; }}
.tw-share h2 {{ margin: 26px 0 6px; font-size: 19px; }}
.tw-share-note {{ color: #5d6577; font-size: 13px; }}
.tw-share-cta {{ display: inline-block; margin: 18px 0 8px; padding: 11px 18px; border-radius: 8px; background: #3b63d6; color: #fff !important; font-weight: 700; text-decoration: none; }}
@media (max-width: 640px) {{ .tw-share h1 {{ font-size: 22px; }} .tw-share-bar {{ display: none; }} .tw-share th, .tw-share td {{ padding: 6px 4px; }} }}
</style>
</head>
<body>
{header}
<main class="tw-share">
  <p class="tw-share-tag">A TradeWave Study</p>
  <h1>{title}</h1>
  <p class="tw-share-meta">Looking back {years_label}. Shared on {shared_on}; these numbers are frozen as of that day.</p>
  {verdict}
  {meaning}
  {live}
  <img class="tw-share-card" src="card.png" alt="{card_alt}" width="1200" height="630">
  <h2>The Numbers</h2>
  <table>
    <thead><tr><th>{then_subject}</th><th>Years</th><th>Rose</th><th>% Up</th><th>Average</th><th>Median</th></tr></thead>
    <tbody>{summary_rows}</tbody>
  </table>
  <h2>Year by Year</h2>
  <table>
    <thead><tr><th>Year</th><th>{when_subject}</th>{and_header}<th>{condition_word}?</th><th>{then_subject}</th><th class="tw-share-bar"></th></tr></thead>
    <tbody>{year_rows}</tbody>
  </table>
  <p class="tw-share-note">{conventions}</p>
  <a class="tw-share-cta" href="{home}">Ask Your Own Question on TradeWave</a>
</main>
{footer}
</body>
</html>
"""


def _summary_rows(summary):
    rows = []
    for label, key in (('Years when matched', 'matching'), ('Other years', 'others'), ('All years', 'all')):
        group = summary.get(key)
        if not group:
            continue
        rows.append('<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>' % (
            label, group.get('count', '-'), group.get('up', '-'), _plain(group.get('pct_up')),
            _signed(group.get('average')), _signed(group.get('median'))))
    return ''.join(rows)


def _year_rows(pairs, two=False):
    scale = max([abs(p.get('then_return') or 0) for p in pairs] + [1])
    rows = []
    for pair in pairs:
        value = pair.get('then_return') or 0
        color = (GREEN if value >= 0 else RED) if pair.get('matched') else GREY
        width = abs(value) / scale * 100
        second = '<td>%s</td>' % _signed(pair.get('and_return')) if two else ''
        rows.append('<tr%s><td>%s</td><td>%s</td>%s<td>%s</td><td>%s</td>'
                    '<td class="tw-share-bar"><span style="width:%.1f%%;background:%s"></span></td></tr>' % (
                        ' class="tw-share-matched"' if pair.get('matched') else '', pair.get('then_year'),
                        _signed(pair.get('when_return')), second, 'yes' if pair.get('matched') else '',
                        _signed(value), width, color))
    return ''.join(rows)


def _partial(path):
    try:
        return Path(path).read_text(encoding='utf-8')
    except OSError:
        return ''


def page_html(record):
    e = html.escape
    text, response = record['text'], record['response']
    url = '%ss/%s/' % (DOMAIN_ROOT, record['id'])
    # 'down more than 5%' for a size-limited study; older shared records only have 'down'.
    condition = text.get('condition_text') or (response.get('request') or {}).get('condition', '')
    two = bool(text.get('and_subject'))
    if two:
        condition = 'both held'   # the matched column of a two-condition study
    verdict = ''.join('<p class="tw-share-verdict">%s</p>' % (('<b>%s</b>' % e(line)) if i == 0 else e(line))
                      for i, line in enumerate(text.get('verdict') or []))
    return PAGE.format(
        title=e(text['sentence']),
        description=e((text.get('verdict') or [''])[0]),
        url=e(url), image=e(url + 'card.png'),
        header=_partial(_REPO_ROOT / 'site' / 'templates' / '_tw_header.html'),
        footer=_partial('/var/www/tradewave/_partials/tw_app_footer.html'),
        years_label=e(text['years_label']),
        shared_on=e(_shared_on(record.get('created'))),
        verdict=verdict,
        meaning=('<p class="tw-share-meaning"><b>What this means:</b> %s</p>' % e(text['meaning'])
                 if text.get('meaning') else ''),
        live=('<p class="tw-share-live">On the day it was shared: %s</p>' % e(text['live'])
              if text.get('live') else ''),
        card_alt=e('Chart of %s by year' % text['then_subject']),
        when_subject=e(text['when_subject']), then_subject=e(text['then_subject']),
        condition_word=e(condition[:1].upper() + condition[1:]),
        summary_rows=_summary_rows(response.get('summary') or {}),
        year_rows=_year_rows(response.get('pairs') or [], two),
        and_header=('<th>%s</th>' % e(text['and_subject'])) if two else '',
        conventions=e(response.get('conventions') or ''),
        home=e(DOMAIN_ROOT),
    )


def render(record, root=None):
    """Write the page and card for one share. Returns the page path."""
    share_id = str(record.get('id', ''))
    if not SHARE_ID.fullmatch(share_id):
        raise ValueError('bad share id')
    root = Path(root or SHARE_ROOT)
    root.mkdir(parents=True, exist_ok=True)
    work = root / ('.tmp-' + share_id)
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir()
    try:
        draw_card(record, work / 'card.png')
        (work / 'index.html').write_text(page_html(record), encoding='utf-8')
        final = root / share_id
        shutil.rmtree(final, ignore_errors=True)
        os.replace(work, final)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return final / 'index.html'


def delete(share_id, root=None):
    if not SHARE_ID.fullmatch(str(share_id)):
        raise ValueError('bad share id')
    shutil.rmtree(Path(root or SHARE_ROOT) / share_id, ignore_errors=True)
