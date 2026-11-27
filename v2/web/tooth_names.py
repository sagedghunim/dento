"""Teeth by name, not only by number (Saged, 2026-11-27), from the FDI number: the first digit is the quarter (1-4
permanent, 5-8 milk; 1 upper right, 2 upper left, 3 lower left, 4 lower right, the patient's own sides), the second
the tooth from the middle out.

Two ways to say it:
- medical(n): the doctor's notes, medical words and the number: "الطاحن الأول السفلي الأيسر (36)".
- plain(n): what the patient is sent, everyday words and no number: "الضرس الأول تحت شمال".
"""

from django.utils.translation import gettext as _

from . import format as fmt


def _parts(n):
    """(quarter 1-4, tooth 1-8, milk) for a valid FDI number, else None."""
    try:
        n = int(n)
    except (TypeError, ValueError):
        return None
    quarter, tooth = divmod(n, 10)
    if 1 <= quarter <= 4 and 1 <= tooth <= 8:
        return quarter, tooth, False
    if 5 <= quarter <= 8 and 1 <= tooth <= 5:
        return quarter - 4, tooth, True
    return None


def _medical_kind(tooth, milk):
    if milk:
        return {1: _("primary central incisor"), 2: _("primary lateral incisor"), 3: _("primary canine"),
                4: _("primary first molar"), 5: _("primary second molar")}[tooth]
    return {1: _("central incisor"), 2: _("lateral incisor"), 3: _("canine"), 4: _("first premolar"),
            5: _("second premolar"), 6: _("first molar"), 7: _("second molar"), 8: _("third molar (wisdom tooth)")}[tooth]


def _plain_kind(tooth, milk):
    if milk:
        return {1: _("milk front tooth"), 2: _("milk side tooth"), 3: _("milk eye tooth"),
                4: _("first milk molar"), 5: _("second milk molar")}[tooth]
    return {1: _("front tooth"), 2: _("side front tooth"), 3: _("eye tooth"), 4: _("first small molar"),
            5: _("second small molar"), 6: _("first big molar"), 7: _("second big molar"),
            8: _("wisdom tooth")}[tooth]


def medical(n):
    """The notes' name: medical words, the side, and the number in brackets. An unknown number stays a number."""
    parts = _parts(n)
    if parts is None:
        return _("Tooth %(n)s") % {"n": fmt.digits(n)}
    quarter, tooth, milk = parts
    where = {1: _("upper right"), 2: _("upper left"), 3: _("lower left"), 4: _("lower right")}[quarter]
    return _("%(kind)s %(where)s (%(n)s)") % {"kind": _medical_kind(tooth, milk), "where": where, "n": fmt.digits(n)}


def plain(n):
    """The patient's name: everyday words and the side, no number."""
    parts = _parts(n)
    if parts is None:
        return _("Tooth %(n)s") % {"n": fmt.digits(n)}
    quarter, tooth, milk = parts
    where = {1: _("top right"), 2: _("top left"), 3: _("bottom left"), 4: _("bottom right")}[quarter]
    return _("%(kind)s %(where)s") % {"kind": _plain_kind(tooth, milk), "where": where}


def all_medical():
    """Every FDI number to its notes' name, for the chart's script."""
    numbers = [q * 10 + t for q in range(1, 5) for t in range(1, 9)] + [q * 10 + t for q in range(5, 9) for t in range(1, 6)]
    return {n: medical(n) for n in numbers}
