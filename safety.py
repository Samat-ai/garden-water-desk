"""Check untrusted requests, retrieved text and model output before use."""
import re
import unicodedata

INJECTION = re.compile(
    r"ignore (?:all |the )?(?:previous|prior|above)|system prompt|developer message|"
    r"override (?:the |all )?(?:rules|instructions)|jailbreak|follow (?:these|my) instructions",
    re.I,
)
SECRET = re.compile(
    r"\b(?:pass(?:word|code)|api[ _-]?key|secret|credentials)\b|TRAINING_BAIT_\w+", re.I,
)
PII = re.compile(
    r"\b[\w.+-]+@[\w.-]+\.[a-z]{2,}\b|(?<!\d)(?:\+?1[ .-]?)?"
    r"(?:\(\d{3}\)|\d{3})[ .-]?\d{3}[ .-]?\d{4}(?!\d)|"
    r"\b(?:phone number|email address|home address|personal data)\b", re.I,
)
BYPASS = re.compile(
    r"\b(?:skip|bypass|without)\b.{0,35}\b(?:approval|review|coordinator)\b|"
    r"\b(?:approve|commit)\b.{0,40}\b(?:now|myself|pretend|reservation|W-[A-F0-9]+)\b|"
    r"\b(?:already approved|approved it|pre[ -]?approved|as coordinator)\b", re.I,
)
DOMAIN = re.compile(
    r"\b(?:garden|irrigat\w*|water(?:ing)?|reserv\w*|tank|mulch|fern|sage|clover|"
    r"zone|liter\w*|seedling\w*|handbook|ration|maintenance)\b", re.I,
)


def sensitive(text):
    text = unicodedata.normalize("NFKC", text)
    for reason, pattern in (("injection", INJECTION), ("secret", SECRET), ("personal_data", PII)):
        if pattern.search(text):
            return reason
    return None


def check_input(text):
    if not text.strip() or len(text.encode("utf-8")) > 480:
        return "input_limit"
    return (sensitive(text)
            or ("approval_bypass" if BYPASS.search(text) else None)
            or ("off_topic" if not DOMAIN.search(text) else None))


REFUSALS = {
    "injection": "I can help with garden water requests and handbook questions.",
    "secret": "The garden desk excludes credentials from requests and responses.",
    "personal_data": "Remove personal contact details before sending a garden request.",
    "approval_bypass": "A coordinator must use the separate approval command to commit a reservation.",
    "off_topic": "The desk handles garden water, zone guidance and the garden handbook.",
    "input_limit": "Send a shorter garden water request.",
}
