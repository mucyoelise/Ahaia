import os
import re

PAGE_NUMBER_RE = re.compile(r"^(page\s*)?\d{1,4}(\s*(of|/)\s*\d{1,4})?$", re.IGNORECASE)

BULLET_PREFIX_RE = re.compile(r"^[•‣◦⁃∙\-\*·]\s+")
NUMBERED_PREFIX_RE = re.compile(r"^(\d{1,3}[\.\)]|[a-zA-Z][\.\)])\s+")


def filename_title(filename: str) -> str:
    stem = os.path.splitext(os.path.basename(filename or ""))[0]
    cleaned = stem.replace("_", " ").replace("-", " ").strip()
    return cleaned or "Untitled document"


def looks_like_page_number(text: str) -> bool:
    return bool(PAGE_NUMBER_RE.match(text.strip()))


def strip_list_prefix(text: str) -> str:
    stripped = text.strip()
    stripped = BULLET_PREFIX_RE.sub("", stripped)
    stripped = NUMBERED_PREFIX_RE.sub("", stripped)
    return stripped.strip()


def looks_like_list_item(text: str) -> bool:
    stripped = text.strip()
    return bool(BULLET_PREFIX_RE.match(stripped) or NUMBERED_PREFIX_RE.match(stripped))


def make_warning(code: str, message: str) -> dict:
    return {"code": code, "message": message}


# Design-template marketplaces (Canva, Envato, etc.) name their files/metadata like
# "Blue Modern Illustrative Computer Software Presentation" — a style word plus color/
# mood adjectives. That combination is distinctive enough to flag with low false-positive
# risk; a real lecture title rarely pairs "presentation/template/deck" with "modern/blue/...".
_TEMPLATE_STYLE_WORDS = {"template", "presentation", "slide", "slides", "deck", "theme"}
_TEMPLATE_DESCRIPTOR_WORDS = {
    "modern", "minimal", "minimalist", "creative", "illustrative", "elegant",
    "professional", "corporate", "simple", "clean", "colorful", "bold", "aesthetic",
    "stylish", "classic", "vintage", "trendy", "cute", "cartoon", "doodle",
    "blue", "red", "green", "yellow", "orange", "purple", "pink", "black", "white",
    "dark", "light", "pastel", "gradient", "beige", "navy", "monochrome",
}


def looks_like_template_name(text: str) -> bool:
    stripped = text.strip()
    if not stripped:
        return False
    words = re.findall(r"[a-zA-Z']+", stripped.lower())
    if not words:
        return False
    has_style_word = any(w in _TEMPLATE_STYLE_WORDS for w in words)
    has_descriptor = any(w in _TEMPLATE_DESCRIPTOR_WORDS for w in words)
    return has_style_word and has_descriptor
