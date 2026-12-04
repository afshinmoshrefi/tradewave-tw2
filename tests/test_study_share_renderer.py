"""The shared study page and card (TW-TASK-0038): escaped, noindex, 1200x630 card."""
import sys
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).parents[1] / 'web'))

import study_share_renderer  # noqa: E402

pytestmark = pytest.mark.unit

RECORD = {
    'id': 'a1b2c3d4e5f6', 'created': '2026-12-02T18:05:00Z', 'user': '42',
    'text': {'sentence': 'When CL was down in November, what did CL do in December?',
             'years_label': '20 years since 2006',
             'verdict': ['CL November was down in 13 of 20 years. <script>x</script>', 'In the other 7 years, CL December rose 5 times (71%).'],
             'meaning': 'When CL November was down, CL December was weaker than usual.',
             'live': '2026: CL November was down (-14.28%).',
             'when_subject': 'CL November', 'then_subject': 'CL December'},
    'response': {'request': {'condition': 'down'}, 'conventions': 'History only, not a forecast.',
                 'summary': {'matching': {'count': 13, 'up': 6, 'pct_up': 46.15, 'average': -1.78, 'median': -0.85},
                             'others': {'count': 7, 'up': 5, 'pct_up': 71.43, 'average': 2.96, 'median': 3.53}},
                 'pairs': [{'when_year': y, 'then_year': y, 'when_return': (-1) ** y * 2.0,
                            'then_return': (-1) ** (y + 1) * 3.0, 'matched': y % 2 == 1} for y in range(2006, 2026)]},
}


def test_render_writes_page_and_card(tmp_path):
    page = study_share_renderer.render(RECORD, root=tmp_path)
    assert page == tmp_path / 'a1b2c3d4e5f6' / 'index.html'
    html = page.read_text()
    assert '<meta name="robots" content="noindex">' in html
    assert 's/a1b2c3d4e5f6/card.png' in html and 'summary_large_image' in html
    assert '<script>x</script>' not in html and '&lt;script&gt;x&lt;/script&gt;' in html
    assert 'Shared on December 2, 2026' in html and '46.15%' in html and '-1.78%' in html
    assert html.count('<tr class="tw-share-matched">') == 10
    with Image.open(tmp_path / 'a1b2c3d4e5f6' / 'card.png') as card:
        assert card.size == (1200, 630)
    assert not any(p.name.startswith('.tmp-') for p in tmp_path.iterdir())


def test_bad_ids_never_touch_the_disk(tmp_path):
    for bad in ('../etc', 'A1B2C3D4E5F6', 'a1b2c3', ''):
        with pytest.raises(ValueError):
            study_share_renderer.render({**RECORD, 'id': bad}, root=tmp_path)
        with pytest.raises(ValueError):
            study_share_renderer.delete(bad, root=tmp_path)
    study_share_renderer.render(RECORD, root=tmp_path)
    study_share_renderer.delete('a1b2c3d4e5f6', root=tmp_path)
    assert not (tmp_path / 'a1b2c3d4e5f6').exists()


def test_size_limited_header_uses_the_condition_text():
    record = {**RECORD, 'text': {**RECORD['text'], 'condition_text': 'down more than 5%'}}
    assert 'Down more than 5%?' in study_share_renderer.page_html(record)
