"""The coverage line of a Summary card that plots one value per tilt series.

Say it once (D9 V2.5): at full coverage the card says nothing about coverage;
otherwise it says how many tilt series have no value, in one sentence. The
defocus readout and the camera dose cards use the same rule with their own
noun.
"""
from __future__ import annotations


def missing_value_sentence(with_value: int, total: int, noun: str) -> str | None:
    """``None`` when every tilt series has a value, else "n of N tilt series have no <noun> value."

    ``with_value`` is clamped to ``0..total``. An empty scope (``total`` 0) has
    nothing to miss and returns ``None``; the card's own empty note says why.
    """

    missing = total - min(max(with_value, 0), total)
    if total <= 0 or missing <= 0:
        return None
    verb = "has" if missing == 1 else "have"
    return f"{missing:,} of {total:,} tilt series {verb} no {noun} value."
