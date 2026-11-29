"""Normalising names, digits and phone numbers (design 5.7)."""

import re
import unicodedata

# Arabic-Indic and Eastern Arabic-Indic digits, as typed on Arabic keyboards.
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
# Letters that people write interchangeably in names.
_LETTERS = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ة": "ه", "ى": "ي", "ؤ": "و", "ئ": "ي"})
# Harakat, Quranic marks, superscript alef and tatweel.
_MARKS = re.compile("[ؐ-ًؚ-ٰٟۖ-ۭـ]")
_EGYPT_MOBILE = re.compile(r"^01[0125]\d{8}$")


def ascii_digits(value):
    """Return `value` with Arabic digits replaced by 0-9."""
    return (value or "").translate(_DIGITS)


def normalize_name(value):
    """The search form of a name: the same for every common way of writing it."""
    text = unicodedata.normalize("NFKC", value or "")
    text = _MARKS.sub("", text).translate(_LETTERS).translate(_DIGITS).casefold()
    return " ".join(text.split())


# The skeleton of a name (fuzzy search, Saged 2026-11-17): after normalize_name's folding, the long vowels and hamza,
# Latin vowels and spaces are dropped, then a run of one letter is kept once. "ابرهيم" and "إبراهيم", "عبد الله" and
# "عبدالله", "Mohamed" and "Mohammed" share one. patients.models.Patient.name_skel computes the same thing in the
# database from these two patterns: change them together (patients.tests checks both agree).
SKELETON_DROP = "[اويءaeiouy ]"
SKELETON_RUNS = r"(.)\1+"
_SKELETON_DROP = re.compile(SKELETON_DROP)
_SKELETON_RUNS = re.compile(SKELETON_RUNS)


def name_skeleton(name_norm):
    """The skeleton of an already normalised name (see SKELETON_DROP)."""
    return _SKELETON_RUNS.sub(r"\1", _SKELETON_DROP.sub("", name_norm or ""))


def edit_distance(a, b, limit=2):
    """Insertions, deletions, substitutions and swaps of two neighbours (optimal string alignment), capped at
    limit + 1: the callers only ask "within `limit`?"."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    before, previous = None, list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i] + [0] * len(b)
        for j, cb in enumerate(b, 1):
            current[j] = min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (ca != cb))
            if i > 1 and j > 1 and ca == b[j - 2] and a[i - 2] == cb:
                current[j] = min(current[j], before[j - 2] + 1)
        if min(current) > limit:
            return limit + 1
        before, previous = previous, current
    return min(previous[-1], limit + 1)


def clean_name(value):
    """The display form: spaces collapsed, nothing else changed."""
    return " ".join(unicodedata.normalize("NFKC", value or "").split())


def normalize_phone(value):
    """Digits only. Egyptian numbers in their national form (01xxxxxxxxx).

    Returns "" for empty input. Callers validate with `is_valid_phone`.
    """
    digits = "".join(ch for ch in ascii_digits(value) if ch.isdigit())
    if digits.startswith("0020"):
        digits = "0" + digits[4:]
    elif digits.startswith("20") and len(digits) == 12:
        digits = "0" + digits[2:]
    elif len(digits) == 10 and digits.startswith("1"):
        digits = "0" + digits
    return digits


def is_valid_phone(phone_norm):
    """An Egyptian mobile number, or an international number of 8-15 digits."""
    if not phone_norm:
        return False
    if phone_norm.startswith("01"):
        return bool(_EGYPT_MOBILE.match(phone_norm))
    return 8 <= len(phone_norm) <= 15


def is_egypt_mobile(phone_norm):
    """An Egyptian mobile number in its national form: 11 digits starting 010, 011, 012 or 015."""
    return bool(_EGYPT_MOBILE.match(phone_norm or ""))


def looks_like_phone(query):
    """A search query made only of digits, spaces, + and - is a phone or a file number."""
    text = ascii_digits(query).strip()
    return bool(text) and all(ch.isdigit() or ch in " +-" for ch in text) and any(ch.isdigit() for ch in text)


# The sound of a name in one alphabet (Saged, 2026-11-29: "آدم" finds ADAM and "ad" finds آدم, in every search).
# After normalize_name: x becomes ks and the Latin pairs one sound (sh, ch, kh, gh, th, ph); then every letter maps to
# one Latin letter, and the vowels (Latin a e i o u y w; Arabic ا و ي ء ع) are dropped; anything else but a-z, 0-9 and
# spaces goes; a word's last h goes (فاطمه = Fatma, طه = Taha); then the spaces, and a run of one letter is kept once.
# آدم and ADAM are "dm", محمد and Mohamed "mhmd", عبدالله and Abdallah "bdl". Patient.name_sound computes the same
# thing in the database from these constants, and web/static/js/combo.js sound() in the browser: change all three.
SOUND_PAIRS = (("x", "ks"), ("sh", "x"), ("ch", "x"), ("kh", "k"), ("gh", "g"), ("th", "t"), ("ph", "f"))
SOUND_FROM = "بتثجحخدذرزسشصضطظغفقكلمنهگپچژڤcqjvpaeiouywاويءعئؤ"
SOUND_TO = "bttghkdzrzsxsdtzgfkklmnhgbxgfkkgfb"
SOUND_KEEP = "[^a-z0-9 ]"
SOUND_LAST_H = "h( |$)"
_SOUND_TABLE = str.maketrans(SOUND_FROM[:len(SOUND_TO)], SOUND_TO, SOUND_FROM[len(SOUND_TO):])
_SOUND_KEEP = re.compile(SOUND_KEEP)
_SOUND_LAST_H = re.compile(SOUND_LAST_H)


def _sound_words(name_norm):
    text = name_norm or ""
    for pair, sound in SOUND_PAIRS:
        text = text.replace(pair, sound)
    text = _SOUND_LAST_H.sub(r"\1", _SOUND_KEEP.sub("", text.translate(_SOUND_TABLE)))
    return text


def name_sound(name_norm):
    """The sound of an already normalised name (see SOUND_PAIRS)."""
    return _SKELETON_RUNS.sub(r"\1", _sound_words(name_norm).replace(" ", ""))


def sounds_like(query, text):
    """True when the sound of `query` starts the sound of `text` from one of its words: "اد" finds "ADAM",
    "ali" finds "احمد علي". A query with no sound (only vowels) matches nothing here."""
    key = name_sound(normalize_name(query))
    if not key:
        return False
    words = normalize_name(text).split()
    return any(name_sound(" ".join(words[i:])).startswith(key) for i in range(len(words)))
