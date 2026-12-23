"""Which language a text is in, as far as the characters need to know."""

import re

# The last words of a prompt that wants an Arabic answer. Scripted lines look for them too.
ARABIC_ONLY = "Write in Arabic only. أجب بالعربية فقط."

_LINK = re.compile(r"https?://\S+")
_ARABIC_LETTER = re.compile(r"[\u0600-\u06ff]")
_LATIN_LETTER = re.compile(r"[A-Za-z]")


def is_arabic(text: str) -> bool:
    """Tell whether most letters are Arabic, leaving links out of the count."""
    text = _LINK.sub("", text)
    return len(_ARABIC_LETTER.findall(text)) > len(_LATIN_LETTER.findall(text))


def language_rule(text: str) -> str:
    """Say which language to answer in.

    Everything around the message is English, and a small model slips into that unless Arabic is named.
    """
    return ARABIC_ONLY if is_arabic(text) else "Write in the language of that message."
