"""Finding the translatable strings without GNU gettext (design 7.2).

`makemessages` needs xgettext, which isn't available on Windows. This extracts the
same strings by pattern; a test fails when Arabic lacks one or keeps an unused one.
"""

import re
from pathlib import Path

from django.conf import settings

_TEMPLATE = re.compile(r'{%\s*translate\s+"((?:[^"\\]|\\.)*)"')
_BLOCK = re.compile(r"{%\s*blocktranslate[^%]*%}(.*?){%\s*endblocktranslate\s*%}", re.S)
_PYTHON = re.compile(r'(?<![\w.])(?:_|gettext|gettext_lazy)\(\s*"((?:[^"\\]|\\.)*)"')
_SKIP_PARTS = {".venv", "migrations", "staticfiles", "locale"}
_SKIP_FILES = {"tests.py", "testing.py", "i18n.py"}


def extract_msgids(base=None):
    base = Path(base or settings.BASE_DIR)
    found = []
    for path in sorted(base.rglob("*")):
        if _SKIP_PARTS & set(path.parts) or path.name in _SKIP_FILES or path.name.startswith("test_"):
            continue
        if path.suffix == ".html":
            pattern = _TEMPLATE
        elif path.suffix == ".py":
            pattern = _PYTHON
        else:
            continue
        for match in pattern.findall(path.read_text(encoding="utf-8")):
            text = match.replace('\\"', '"')
            if text not in found:
                found.append(text)
        if path.suffix == ".html":  # {% blocktranslate %}{{ n }} of {{ total }}{% endblocktranslate %} -> "%(n)s of %(total)s"
            for match in _BLOCK.findall(path.read_text(encoding="utf-8")):
                text = re.sub(r"{{\s*(\w+)\s*}}", r"%(\1)s", match)
                if text not in found:
                    found.append(text)
    return found


def catalogue_path(language="ar"):
    return Path(settings.BASE_DIR) / "locale" / language / "LC_MESSAGES" / "django.po"


def pick(primary, english):
    """A text in the request's language (design G3): English mode shows the English text when there is one; Arabic
    mode shows the typed text. Either falls back to the other when empty."""
    from django.utils.translation import get_language

    if (get_language() or "ar").startswith("en"):
        return english or primary
    return primary or english
