import re

WORDS_PER_MINUTE = 200
MIN_READ_SECONDS = 5
MAX_READ_SECONDS = 60

PAGE_NUMBER_RE = re.compile(r"^(page\s*)?\d{1,4}(\s*(of|/)\s*\d{1,4})?$", re.IGNORECASE)

# Abbreviations whose trailing "." must never be read as a sentence end.
_ABBREVIATIONS = {
    "dr", "mr", "mrs", "ms", "prof", "sr", "jr", "st", "vs", "etc", "eg",
    "ie", "fig", "al", "approx", "cf", "ca", "no", "vol", "pp",
}


def count_words(text: str) -> int:
    return len(text.split()) if text else 0


def estimate_read_seconds(word_count: int) -> int:
    seconds = (word_count / WORDS_PER_MINUTE) * 60
    return int(round(min(MAX_READ_SECONDS, max(MIN_READ_SECONDS, seconds))))


def truncate_words(text: str, max_words: int) -> str:
    words = text.strip().split()
    if len(words) <= max_words:
        return text.strip().rstrip(":;,")
    return " ".join(words[:max_words]).rstrip(".,:;") + "…"


def is_noise_text(text: str) -> bool:
    """Standalone page numbers or lines that are mostly symbols/punctuation."""
    stripped = text.strip()
    if not stripped:
        return True
    if PAGE_NUMBER_RE.match(stripped):
        return True
    letters = sum(1 for ch in stripped if ch.isalnum())
    return letters / len(stripped) < 0.3


def split_sentences(text: str) -> list:
    """Split text into sentences without breaking on abbreviations ("Dr.", "e.g."),
    initials ("J. R. R. Tolkien"), or decimal numbers ("3.14")."""
    text = text.strip()
    if not text:
        return []

    sentences = []
    start = 0
    n = len(text)
    i = 0
    while i < n:
        ch = text[i]
        if ch in ".!?":
            if ch == "." and 0 < i < n - 1 and text[i - 1].isdigit() and text[i + 1].isdigit():
                i += 1
                continue

            word_match = re.search(r"([A-Za-z]+)$", text[start:i])
            preceding_word = word_match.group(1).lower() if word_match else ""
            is_abbreviation = ch == "." and (preceding_word in _ABBREVIATIONS or len(preceding_word) == 1)

            at_end = i + 1 >= n
            followed_by_space = not at_end and text[i + 1].isspace()

            if not is_abbreviation and (at_end or followed_by_space):
                end = i + 1
                while end < n and text[end] in "\"')]":
                    end += 1
                sentence = text[start:end].strip()
                if sentence:
                    sentences.append(sentence)
                while end < n and text[end].isspace():
                    end += 1
                start = end
                i = end
                continue
        i += 1

    remainder = text[start:].strip()
    if remainder:
        sentences.append(remainder)
    return sentences


def is_readable_text(text: str) -> bool:
    """Guards against showing students cards built from garbled/binary-ish text."""
    stripped = text.strip()
    if len(stripped) < 20:
        return True  # too little signal either way; let downstream empty checks handle it
    printable = sum(1 for ch in stripped if ch.isprintable() or ch.isspace())
    letters = sum(1 for ch in stripped if ch.isalpha())
    non_space = sum(1 for ch in stripped if not ch.isspace())
    if printable / len(stripped) < 0.85:
        return False
    if non_space and letters / non_space < 0.15:
        return False
    return True
