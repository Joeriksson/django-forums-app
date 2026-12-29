"""Which names a member may show to others."""

import re
import unicodedata

from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils import translation
from django.utils.translation import gettext

# Control and format characters (zero-width ones, those that turn the text's direction)
# and line and paragraph separators. The zero-width joiners are among them, though some
# scripts use them in names: they would make two names that look the same differ.
HIDDEN_CATEGORIES = {'Cc', 'Cf', 'Zl', 'Zp'}
# Shown as nothing, though Unicode calls them letters, marks or symbols, or has not given
# them out: the rest of its Default_Ignorable_Code_Point, and the braille blank
HIDDEN_RANGES = (
    (0x034F, 0x034F),
    (0x115F, 0x1160),  # Hangul fillers, like 3164 and FFA0
    (0x17B4, 0x17B5),
    (0x180B, 0x180F),  # Mongolian variation selectors
    (0x2065, 0x2065),
    (0x2800, 0x2800),
    (0x3164, 0x3164),
    (0xFE00, 0xFE0F),  # Variation selectors; some keyboards add one to an emoji
    (0xFFA0, 0xFFA0),
    (0xFFF0, 0xFFF8),
    (0xE0000, 0xE0FFF),  # Tags and more variation selectors
)


def is_hidden(character):
    return unicodedata.category(character) in HIDDEN_CATEGORIES or any(
        first <= ord(character) <= last for first, last in HIDDEN_RANGES
    )


def looks_like_a_member_number(name):
    """Whether it reads as the site's own name for a member without one, in any of its languages."""
    # Wide and other variants of the letters and digits count as the plain ones
    name = unicodedata.normalize('NFKC', name)
    for language, _name in settings.LANGUAGES:
        with translation.override(language):
            before, after = gettext('Member %(id)s').split('%(id)s')
        pattern = rf'{re.escape(before.strip())}\s*\d+\s*{re.escape(after.strip())}'
        if re.fullmatch(pattern, name.strip(), re.IGNORECASE):
            return True
    return False


def validate_name(first_name, last_name=''):
    """Raise ValidationError for a name that can't be seen or passes for another member's."""
    name = f'{first_name} {last_name}'
    if any(is_hidden(character) for character in name):
        raise ValidationError(gettext('The name has a character that is not visible. Type it again.'))
    if not any(character.isalnum() for character in name):
        raise ValidationError(gettext('The name needs at least one letter or digit.'))
    if looks_like_a_member_number(name):
        raise ValidationError(
            gettext('This looks like the name of a member without a name. Choose another.')
        )


class NameMixin:
    """For a form with the fields first_name and last_name."""

    def clean(self):
        cleaned_data = super().clean()
        first_name = self.cleaned_data.get('first_name')
        # Missing if it has an error of its own
        if first_name:
            try:
                validate_name(first_name, self.cleaned_data.get('last_name') or '')
            except ValidationError as error:
                self.add_error('first_name', error)
        return cleaned_data
