"""
Long words and wide tables must not make a page wider than a phone's screen. The tests
don't run a browser: they check the rules that prevent it.
"""

import re
from pathlib import Path

from django.conf import settings

CSS = Path(settings.BASE_DIR) / 'static' / 'css'


def rule(filename, selector):
    """The declarations of the first rule with exactly this selector."""
    css = re.sub(r'/\*.*?\*/', '', (CSS / filename).read_text(), flags=re.DOTALL)
    body = re.search(rf'^{re.escape(selector)} \{{([^}}]*)\}}', css, re.MULTILINE)
    assert body, f'{filename} has no rule for {selector}'
    return dict(re.findall(r'([\w-]+):\s*([^;]+);', body[1]))


def test_long_words_break_everywhere_on_the_site():
    # "break-word" would not let a grid or flex item get narrower than the word
    assert rule('base.css', 'body')['overflow-wrap'] == 'anywhere'


def test_post_text_does_not_undo_it():
    assert 'overflow-wrap' not in rule('thread.css', '.prose')


def test_wide_table_in_a_post_scrolls_by_itself():
    table = rule('thread.css', '.prose table')
    assert table['display'] == 'block'
    assert table['max-width'] == '100%'
    assert table['overflow-x'] == 'auto'


def test_monogram_keeps_its_size_beside_a_long_name():
    assert rule('base.css', '.monogram')['flex'] == 'none'
