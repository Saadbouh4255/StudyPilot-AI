"""Response-language resolution for conversational AI features.

Policy (2026-12-15): the language of the student's LATEST meaningful
message determines the response language. An explicit request in the
message ("answer in English", "réponds en français", "أجب بالعربية")
wins. Ambiguous/short messages fall back to the last detected user
language in the conversation, then to the interface (profile) language.
Course-material language and earlier assistant turns never override.
Detection is local and free (no provider call): code blocks, inline
code and URLs are stripped first so programming content cannot skew it.
Generated artifacts (quiz, analysis, DNA, plans) do NOT use this module;
they keep the explicitly selected/interface language.
"""
import re
import unicodedata

ARABIC_RE = re.compile(r"[\u0600-\u06FF]")
_FENCE_RE = re.compile(r"```.*?```", re.S)
_INLINE_CODE_RE = re.compile(r"`[^`]*`")
_URL_RE = re.compile(r"https?://\S+|www\.\S+")

_EN_STOP = {
    "the", "is", "are", "was", "were", "what", "why", "how", "when", "where",
    "which", "explain", "please", "does", "do", "can", "could", "should",
    "and", "or", "of", "to", "in", "on", "for", "with", "this", "that",
    "it", "its", "they", "them", "their", "you", "your", "me", "my", "we",
    "about", "between", "because", "without", "through", "under", "over",
    "thanks", "thank", "hello", "hi",
}
_FR_STOP = {
    "le", "la", "les", "est", "sont", "quoi", "pourquoi", "comment", "quand",
    "où", "quel", "quelle", "explique", "expliquer", "merci", "bonjour",
    "et", "ou", "de", "des", "au", "aux", "sur", "avec", "ce", "cette",
    "il", "ils", "vous", "votre", "tes", "mon", "ma", "nous", "entre",
    "parce", "sans", "sous", "chez", "oui", "non", "salut",
}
_EXPLICIT_PATTERNS = [
    ("en", re.compile(r"\b(?:in|using|with)\s+english\b|\b(?:answer|respond|reply|explain|write)\b[^.!?\n]{0,40}\benglish\b", re.I)),
    ("fr", re.compile(r"\b(?:in|using|with)\s+french\b|\b(?:answer|respond|reply|explain|write)\b[^.!?\n]{0,40}\bfrench\b", re.I)),
    ("ar", re.compile(r"\b(?:in|using|with)\s+arabic\b|\b(?:answer|respond|reply|explain|write)\b[^.!?\n]{0,40}\barabic\b", re.I)),
    ("en", re.compile(r"\ben\s+(?:anglais)\b|\b(?:réponds|répondre|explique|écris)\b[^.!?\n]{0,40}\banglais\b", re.I)),
    ("fr", re.compile(r"\ben\s+français\b|\b(?:réponds|répondre|explique|écris)\b[^.!?\n]{0,40}\bfrançais\b", re.I)),
    ("ar", re.compile(r"\ben\s+arabe\b|\b(?:réponds|répondre|explique|écris)\b[^.!?\n]{0,40}\barabe\b", re.I)),
    ("ar", re.compile(r"بالعربية")),
    ("fr", re.compile(r"بالفرنسية")),
    ("en", re.compile(r"بالإنجليزية")),
]


def _strip_code(text):
    text = _FENCE_RE.sub(" ", text or "")
    text = _INLINE_CODE_RE.sub(" ", text)
    return _URL_RE.sub(" ", text)


def _fold(word):
    decomposed = unicodedata.normalize("NFKD", word)
    lowered = "".join(c for c in decomposed if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z']", "", lowered)


def detect_message_language(text):
    """Detect en/fr/ar from a single message; None when ambiguous/short."""
    if not text or not str(text).strip():
        return None
    cleaned = _strip_code(str(text))
    tokens = cleaned.split()
    if not tokens:
        return None
    arabic_tokens = sum(1 for tok in tokens if ARABIC_RE.search(tok))
    latin_tokens = [t for t in tokens if re.search(r"[A-Za-zÀ-ÖØ-öø-ÿ]", t)]
    if arabic_tokens >= 2 and arabic_tokens * 2 >= len(latin_tokens):
        return "ar"
    words = [_fold(t) for t in latin_tokens]
    # Compare on folded forms only (accents stripped on both sides).
    en_folded = {_fold(w) for w in _EN_STOP}
    fr_folded = {_fold(w) for w in _FR_STOP}
    en_score = sum(1 for w in words if w in en_folded)
    fr_score = sum(1 for w in words if w in fr_folded)
    if en_score == 0 and fr_score == 0:
        return None
    if en_score == fr_score:
        return None
    top, other = (en_score, fr_score) if en_score > fr_score else (fr_score, en_score)
    if top < 2 and top - other < 1:
        return None
    if top - other < 1:
        return None
    return "en" if en_score > fr_score else "fr"


def explicit_language_request(text):
    """Language explicitly requested inside the message, or None."""
    if not text:
        return None
    best = None
    best_pos = None
    for lang, pattern in _EXPLICIT_PATTERNS:
        match = pattern.search(str(text))
        if match and (best_pos is None or match.start() < best_pos):
            best, best_pos = lang, match.start()
    return best


def resolve_conversation_language(details, history=None, interface_language="en"):
    """Latest user message wins; explicit request > detection > history
    (user turns, newest first) > interface language."""
    interface = interface_language if interface_language in ("en", "fr", "ar") else "en"
    explicit = explicit_language_request(details)
    if explicit:
        return explicit
    detected = detect_message_language(details)
    if detected:
        return detected
    for entry in reversed(history or []):
        if isinstance(entry, dict) and entry.get("role") == "user":
            content = entry.get("content") or ""
            explicit = explicit_language_request(content)
            if explicit:
                return explicit
            detected = detect_message_language(content)
            if detected:
                return detected
    return interface
