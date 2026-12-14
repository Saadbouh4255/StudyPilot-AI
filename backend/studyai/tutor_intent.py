"""Tutor intent handling before any course retrieval.

Two deterministic, zero-cost checks run before the tutor spends tokens:

1. **Social intent** — greetings, how-are-you, thanks and goodbyes in
   English, French or Arabic receive a short natural localized reply with
   no model call, no course retrieval and no citations. (Previously,
   "hello" in a Python course retrieved "Hello World" passages and forced
   a programming explanation.)
2. **Course relevance** — when a course-scoped tutor question shares no
   vocabulary with that course (details + recent history), the request is
   treated as global instead of forcing the course context.

Anything with real content ("Hello, explain gravity") is not social and
flows through the normal retrieval pipeline unchanged.
"""

import re

from .workflows import _support_tokens

_PHRASES = {
    "greeting": [
        ("السلام", "عليكم"), ("صباح", "الخير"), ("مساء", "الخير"),
        ("hello",), ("hi",), ("hey",), ("hiya",), ("howdy",),
        ("good", "morning"), ("good", "afternoon"), ("good", "evening"),
        ("bonjour",), ("bonsoir",), ("salut",), ("coucou",),
        ("مرحبا",), ("اهلا",), ("أهلا",), ("سلام",),
    ],
    "how": [
        ("how", "are", "you"), ("how", "is", "it", "going"), ("how", "s", "it", "going"),
        ("comment", "ça", "va"), ("comment", "vas", "tu"), ("comment", "allez", "vous"),
        ("كيف", "حالك"), ("كيفك",), ("كيف", "حالكم"),
    ],
    "thanks": [
        ("thank", "you"), ("thanks",), ("merci",),
        ("شكرا",), ("شكراً",),
    ],
    "bye": [
        ("goodbye",), ("bye",), ("au", "revoir"), ("à", "bientôt"), ("a", "bientot"),
        ("مع", "السلامة"), ("إلى", "اللقاء"), ("الى", "اللقاء"),
    ],
}

# Words allowed to remain after removing social phrases (address forms and
# pleasantries). Any other leftover word means the message carries a real
# request and must go through the normal pipeline.
_FILLER = {
    "there", "today", "everyone", "everybody", "all", "friend", "friends",
    "sir", "madam", "miss", "monsieur", "madame", "professeur", "professor",
    "please", "just", "saying", "wanted", "to", "say", "very", "much", "so",
    "well", "great", "fine", "good", "morning", "afternoon", "evening",
    "ورحمة", "الله", "وبركاته", "يا", "جماعة", "دكتور",
    "beaucoup", "s", "il", "vous", "plaît", "plait",
}

_FR_MARKERS = {
    "bonjour", "bonsoir", "salut", "coucou", "merci", "comment", "ça",
    "revoir", "bienvenue", "aujourd'hui",
}

_REPLIES = {
    "en": {
        "greeting": "Hello! How can I help you today?",
        "how": "Hello! I'm doing well, thanks — how can I help you today?",
        "thanks": "You're welcome! Is there anything else I can help you with?",
        "bye": "Goodbye! Good luck with your studies.",
    },
    "fr": {
        "greeting": "Bonjour ! Comment puis-je vous aider aujourd’hui ?",
        "how": "Bonjour ! Je vais bien, merci — comment puis-je vous aider ?",
        "thanks": "Avec plaisir ! Autre chose ?",
        "bye": "Au revoir ! Bon courage pour vos études.",
    },
    "ar": {
        "greeting": "مرحباً! كيف يمكنني مساعدتك اليوم؟",
        "how": "مرحباً! أنا بخير، شكراً — كيف يمكنني مساعدتك؟",
        "thanks": "العفو! هل تحتاج إلى مساعدة أخرى؟",
        "bye": "إلى اللقاء! حظاً موفقاً في دراستك.",
    },
}


def _normalize(text):
    lowered = (text or "").casefold()
    lowered = re.sub(r"[.!?…,،؛;:()\[\]\"'\-؟]", " ", lowered)
    # Apostrophes inside words (how's, l'aide) become token splits above is
    # too aggressive for French elisions; restore common ones as splits is
    # fine because filler/phrase matching works on split tokens.
    return [tok for tok in re.split(r"\s+", lowered) if tok]


def _find_phrases(tokens, phrases):
    """Remove matched phrase token spans; return (found, remaining)."""
    remaining = list(tokens)
    found = False
    for phrase in phrases:
        n = len(phrase)
        i = 0
        while i <= len(remaining) - n:
            if remaining[i:i + n] == list(phrase):
                found = True
                del remaining[i:i + n]
            else:
                i += 1
    return found, remaining


def detect_social_language(text):
    if re.search(r"[\u0600-\u06FF]", text or ""):
        return "ar"
    tokens = set(_normalize(text))
    if tokens & _FR_MARKERS:
        return "fr"
    return "en"


def detect_social_reply(text):
    """Return a localized social reply if the message is purely social
    (greeting / how-are-you / thanks / goodbye), else None."""
    if not isinstance(text, str) or not text.strip():
        return None
    tokens = _normalize(text)
    if not tokens or len(tokens) > 10:
        return None
    found = {}
    remaining = tokens
    for kind in ("greeting", "how", "thanks", "bye"):
        hit, remaining = _find_phrases(remaining, _PHRASES[kind])
        found[kind] = hit
    if not any(found.values()):
        return None
    if any(tok not in _FILLER for tok in remaining):
        return None  # carries a real request: normal pipeline
    if found["thanks"] and not found["greeting"] and not found["how"]:
        kind = "thanks"
    elif found["bye"] and not found["greeting"] and not found["how"]:
        kind = "bye"
    elif found["how"]:
        kind = "how"
    else:
        kind = "greeting"
    return _REPLIES[detect_social_language(text)][kind]


# Meta/question words carry no topic: "Explain", "Pourquoi ?", "اشرح"
# ask about the current context, so they must never make a request
# "unrelated" to the selected course.
_META_TOKENS = {
    "explain", "explique", "explaining", "describe", "décris", "tell",
    "summary", "résumé", "resume", "summarize", "summarise",
    "pourquoi", "comment", "what", "which", "when", "where",
    "اشرح", "فسر", "لماذا", "كيف",
}


_COURSE_SELF_PHRASES = (
    "this course", "the course", "ce cours", "le cours", "هذا المقرر", "المقرر",
)


def is_course_relevant(details, history, course_content):
    """True when the request (or recent conversation) shares vocabulary
    with the course. Ambiguous short follow-ups stay relevant."""
    lowered_details = (details or "").casefold()
    if any(phrase in lowered_details for phrase in _COURSE_SELF_PHRASES):
        return True  # meta-questions about the course itself ("What is this course about?")
    tokens = _support_tokens(details or "") - _META_TOKENS
    for entry in (history or [])[-4:]:
        if isinstance(entry, dict) and isinstance(entry.get("content"), str):
            tokens |= _support_tokens(entry["content"])
    if not tokens:
        return True
    if tokens & _support_tokens(course_content or ""):
        return True
    # Inflected forms: a 6+ char token stem appearing in the content counts.
    lowered = (course_content or "").casefold()
    return any(len(tok) >= 6 and tok[:6] in lowered for tok in tokens)
