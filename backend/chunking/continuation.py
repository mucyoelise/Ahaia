"""Detects "continued" markers in slide titles and headings.

Slide authors mark overflow slides in many ways: "CONT...", "Cont…", "(cont.)",
"(continued)", "Contd", "Con't", or the same marker after the original title
("Software Paradigms (cont.)"). Such a slide is not a new topic: its content belongs
to the previous card. A bare marker must never be shown as a card title.
"""

import re

# "continued" | "contd" | "cont" | "con't" (straight or curly apostrophe),
# optionally followed by dots or an ellipsis character.
_MARKER = r"(?:continued|contd|cont|con['’]t)\s*(?:\.{1,3}|…)?\.?"

# The whole title is just a marker, optionally wrapped in brackets/dashes/dots.
_BARE_RE = re.compile(rf"^[\s(\[\-–—:.]*{_MARKER}[\s)\].…\-–—]*$", re.IGNORECASE)

# A marker after a real title: "Topic (cont.)", "Topic - continued", "Topic cont...".
# It must be separated from the title by whitespace, a dash/colon/comma or a bracket,
# so words that merely start with "cont" ("Course Content") are left alone.
_SUFFIX_RE = re.compile(
    rf"(?:\s*[(\[]\s*|\s*[\-–—:,]\s*|\s+){_MARKER}\s*[)\]]?[\s.…]*$",
    re.IGNORECASE,
)


def split_continuation(title):
    """Returns (base_title, is_continuation).

    base_title is "" for a bare marker such as "CONT...", the title without its
    marker for "Topic (cont.)", and the unchanged title when there is no marker.
    """
    if not title:
        return title, False
    stripped = title.strip()
    if _BARE_RE.match(stripped):
        return "", True
    base = _SUFFIX_RE.sub("", stripped).strip()
    if base and base != stripped:
        return base, True
    return stripped, False


def normalize_title(title) -> str:
    """Lower-cased title without any continuation marker, for comparing titles."""
    base, _ = split_continuation(title or "")
    return (base or "").strip().lower()
