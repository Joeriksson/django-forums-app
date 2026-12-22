"""
The header's two menus on a narrow screen. The header wraps there, so the member's name
or the flag may stand at either edge, and a menu that opens from it would leave the
screen (issue #179). The tests don't run a browser: they check the rules that prevent it.
"""

import re
from pathlib import Path

from django.conf import settings


def narrow_rules():
    """The rules of base.css's block for the widths where the header may wrap."""
    css = (Path(settings.BASE_DIR) / 'static/css/base.css').read_text()
    block = re.search(r'@media \(max-width: 56rem\) \{\n(.*?)\n\}', css, re.DOTALL)
    assert block, 'base.css has no block for the header menus on narrow screens'
    rules = {}
    for selectors, body in re.findall(r'([^{}]+)\{([^}]*)\}', block[1]):
        for selector in selectors.split(','):
            rules[selector.strip()] = dict(
                re.findall(r'([\w-]+):\s*([^;]+);', body)
            )
    return rules


def test_menus_are_placed_from_the_header_and_not_from_the_name_or_flag():
    rules = narrow_rules()
    assert rules['.menu']['position'] == 'static'
    assert rules['.site-header__row']['position'] == 'relative'


def test_both_menus_keep_to_the_page_edges():
    rules = narrow_rules()
    for selector in ('.menu__items', '.language-menu .menu__items'):
        assert rules[selector]['left'] == rules[selector]['right'] == '1.25rem'
        assert rules[selector]['min-width'] == '0'
