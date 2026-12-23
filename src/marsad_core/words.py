"""Everyday words, in Arabic and English, that tell what a message means to a character.

The lists are short on purpose. A missed word costs little, a wrong one changes a relationship.
Arabic in this file is spelled the way _clauses() leaves it: plain alef, ه for ة and ي for ى.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterator

_LINK = re.compile(r"https?://\S+")
# Short vowels, the long stroke, invisible direction marks and Discord's bold and italics.
_IGNORED = re.compile("[\u0610-\u061a\u0640\u064b-\u065f\u0670\u06d6-\u06ed\u200b-\u200f\u202a-\u202e\u2066-\u2069*_~]")
_SAME_LETTER = str.maketrans("أإآٱةىیک’‘ʼ", "ااااهييك'''")
_STRETCHED = re.compile(r"([^\W\d])\1{2,}")  # soooo, شكرررا
_CLAUSE = re.compile(r"([\w' ]+)([^\w' ]*)")


def _clauses(text: str) -> Iterator[tuple[str, bool]]:
    """Split text at its punctuation, in one spelling, and say of each part whether it is a question."""
    text = unicodedata.normalize("NFKC", _LINK.sub(" ", text)).lower()
    text = _STRETCHED.sub(r"\1", _IGNORED.sub("", text).translate(_SAME_LETTER))
    for words, mark in _CLAUSE.findall(text):
        if words.strip():
            yield " ".join(words.split()), "?" in mark or "؟" in mark


def _whole(*patterns: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![\w'])(?:{'|'.join(patterns)})(?![\w'])")


def _arabic(words: str, endings: str = "", *, before: str = "(?:[وف]?(?:[بلك]?(?:ال)?|لل))") -> str:
    """Match any of these words with what Arabic attaches to them."""
    return f"{before}(?:{words})(?:{endings})?"


_AND = "[وف]?"
_FORMS = "ه|ا|ين|ون|ات"  # feminine, accusative and plural
_OWNERS = "ي|ك|ه|ها|نا|كم|كن|هم|هن"
_OBJECTS = f"ني|{_OWNERS}|ج"

# How far back to look for a "not". The limit also keeps a long message of repeated words cheap.
_WORDS_BEFORE = 8
# What may stand between "not" and the word it turns around. "I don't think that you are" may come
# in once: a repeat inside a repeat would try every way to divide the words, which takes forever.
_FILLERS = (
    r"(?: (?:very|really|so|that|all|a|an|the|too|even|such|at|be|been|being|quite|exactly|ever|have|any"
    r"|مره|جدا|كثير|حيل|وايد|كلش|ابد|ابدا|اصلا|والله|كان|كانت|كنت|كنتي|يكن|تكن|اكن|انت|انتي|هو|هي|شي|عندي|عندنا))*"
)
_BETWEEN = rf"{_FILLERS}(?: (?:think|believe|اعتقد|اظن|احس|اشوف)(?: [\w']+){{1,3}}{_FILLERS})?"
_NOT_EN = r"not|never|cannot|(?:do|does|did|is|are|was|were|have|has|had|wo|would|ca|could|should|ai)n'?t"
_NOT_AR = "ما|مو|مب|موب|مهب|مهوب|مش|لم|لن|ليس|ليست|لست|غير|ماهو|ماهي|ماني|مانت|مانتي"
# لا before anything but a verb is usually a plain "no", as in "لا والله احبك", so nothing may stand between.
_NEGATED = re.compile(rf"(?<![\w'])(?:(?:{_NOT_EN}|{_AND}(?:{_NOT_AR})){_BETWEEN}|{_AND}لا)$")
# "I'm great" is no praise and "أنا غبي" is no insult. عبد اللطيف is a name.
_NOT_ABOUT_YOU = re.compile(
    rf"(?<![\w'])(?:(?:i'm|im|i am|i was|i feel|feeling|{_AND}(?:انا|اني|احس)){_BETWEEN}|عبد|سؤال)$")


def _cancelled(clause: str, start: int, *cancelled_by: re.Pattern[str]) -> bool:
    """Tell whether the few words before start take away the meaning of what stands there."""
    before = " ".join(clause[:start].split()[-_WORDS_BEFORE:])
    return any(cancel.search(before) for cancel in cancelled_by)


class _Cue:
    """Words that count, unless what stands right before them takes their meaning away."""

    def __init__(self, words: re.Pattern[str], *cancelled_by: re.Pattern[str]):
        self.words, self.cancelled_by = words, cancelled_by

    def found_in(self, clause: str) -> bool:
        return any(not _cancelled(clause, match.start(), *self.cancelled_by)
                   for match in self.words.finditer(clause))


_MEMORABLE = (
    # Likes and dislikes are worth knowing either way: "ما أحب القهوة" says as much as "أحب القهوة".
    _Cue(_whole(
        "love", "hate", r"(?<!i )(?:do not|don't|dont) forget",
        _arabic("احب|اكره", _OBJECTS, before=_AND),
        _arabic("لا ?تنس", "ي|ين|ون|و|وا|ه|ا(?:ني|ه|ها|هم|نا)", before=_AND),
    )),
    _Cue(_whole(
        "remember", "remind (?:me|us)", "important", "promised?", "birthday", "anniversary", "wedding",
        "appointments?", "exams?", "deadline", "travell?ing", "travel", "flight",
        # تذكره is left out, because it is also a ticket, and المهم, because it mostly means "anyway".
        _arabic("تذكر", "ي|ين|ون|وا|ني", before=_AND), _arabic("ذكر(?:ي|و)?(?:ني|نا)", before=_AND),
        _arabic("مهم", _FORMS, before=_AND),
        _arabic("وعد|وعود|موعد|مواعيد|اختبار|اختبارات|امتحان|امتحانات", _OWNERS),
        _arabic("ا?وعد(?:ت|تي)?", _OBJECTS, before=_AND),
        _arabic("(?:عيد|يوم) ميلاد", _OWNERS),
        _arabic("سفر|سفري|سفرتي|رحله|رحلتي|رحلتنا|عرسي|زواجي"),
        _arabic("مسافر", _FORMS), _arabic("ب?[ان]?سافر", before=_AND),
    ), _NEGATED),
)

_KIND = (
    # These hold a "not" of their own.
    _Cue(_whole("(?:can't|cant|cannot) thank you", "(?:can't|cant|couldn't|couldnt) agree more")),
    _Cue(_whole(_arabic("ما قصر(?:ت|تي|تو|توا)", before=_AND)), _NOT_ABOUT_YOU),
    _Cue(_whole(
        "(?:thanks|thank you|thx)(?! for nothing)", "appreciate (?:it|that|this|you|your)", "(?<!you )agreed?",
        "love (?:you|your|it|this|that)", "well done", "good job", "you're right", "you are right",
        _arabic("شكرا|الف شكر|يسلمو|يسلموا|كفو|احسنت|احسنتي|احسنتم", before=_AND),
        _arabic("[ان]شكر", "ك|كم|كن|ج", before=_AND), _arabic("مشكور|ممتن", _FORMS, before=_AND),
        _arabic("(?:يعطي|عطا)(?:ك|كم|ج) (?:الله )?(?:العافيه|الف عافيه)", before=_AND),
        _arabic("(?:جزا|يجزا|يجزي)(?:ك|كم|ج) (?:الله )?(?:الف )?خيرا?", before=_AND),
        _arabic("كثر (?:الله )?خيرك", before=_AND),
        # "متى تسلم المشروع" is about handing something in, and "أمي تسلم عليك" passes on a greeting.
        "^(?:والله )?تسلم(?:ين|ون)?(?:$|(?= (?:يا|لي|والله|حبيبي|حبيبتي|ايدك|يدك|يدينك)(?: |$)))",
        _arabic("احب(?:ك|كم|كن|ج)", before=_AND), _arabic("ا?تفق|متفق", before=_AND), "مع(?:ا)?ك حق",
    ), _NEGATED),
    _Cue(_whole(
        "(?<!what )kind(?! of)", "great", "wonderful", "awesome", "amazing",
        "(?:you're|you are) (?:so |very |really )?(?:nice|sweet|lovely)", "nice of you",
        _arabic("(?<!يا )لطيف|رائع|ممتاز|مبدع", _FORMS),  # يا لطيف is a sigh
    ), _NEGATED, _NOT_ABOUT_YOU),
)

_HOSTILE = (
    _Cue(_whole(_arabic("ما ?لك دخل|وش دخلك|طز فيك", before=_AND))),
    _Cue(_whole(
        "hate you", "shut up", "^get lost",
        _arabic("اكره(?:ك|كم|كن|ج)", before=_AND), _arabic("(?:اسكت|انقلع|اخرس)", "ي|و|وا", before=_AND),
    ), _NEGATED),
    _Cue(_whole(
        "stupid(?! question)", "idiot", "moron", "liar",
        _arabic("غبي|كذاب|تافه|سخيف|وقح|حقير", _FORMS), "اغبياء",
        "(?:يا|انت|انتي) (?:حمار|حماره|كلب|كلبه)",  # otherwise just animals
    ), _NEGATED, _NOT_ABOUT_YOU),
)


def is_memorable(text: str) -> bool:
    return _found(_MEMORABLE, text)


def is_kind(text: str) -> bool:
    return _found(_KIND, text)


def is_hostile(text: str) -> bool:
    return _found(_HOSTILE, text)


def _found(cues: tuple[_Cue, ...], text: str) -> bool:
    return any(cue.found_in(clause) for clause, _ in _clauses(text) for cue in cues)


# Somebody feels bad only if they say it of themselves: "فيلم حزين" and "are you tired?" are something
# else. So the feeling must follow "I am", with nothing but these words between. In Arabic it may also
# open the sentence, because "أنا" is often left out. A "not" is no such word, so it ends the match.
_SOFTENERS_EN = (
    "(?:(?:so|very|really|just|still|a bit|a little|a little bit|kinda|kind of|pretty|quite|extremely|super"
    "|honestly|today|also|always|too|feeling) ){0,6}"
)
_SOFTENERS_AR = (
    f"(?:{_AND}(?:مره|جدا|شوي|شويه|اليوم|هاليومين|صراحه|بصراحه|والله|حيل|وايد|كثير|كلش|الحين|للاسف|لسا|لسه|بس"
    "|صرت|صاير|صايره|دايم|دايما|نفسي|حالي|انا|اني|انني|احس|حاس|حاسس|حاسه|اشعر) ){0,6}"
)
_I_EN = "(?:i'm|im|i am|i feel|(?:i've|ive|i have) been|^feeling|^(?=so (?:tired|exhausted)))"
_I_AR = f"{_AND}(?:انا|اني|انني|لاني|لانني|احس|حاس|حاسس|حاسه|اشعر|نفسيتي|حالتي|قلبي)"
_I_FEEL_AR = f"{_AND}(?:احس|حاس|حاسس|حاسه|اشعر|فيني)"
_HER = "(?! (?:ام|اخت|خالت|عمت|جدت|بنت|زوجت)(?:ي|ه|ها|نا)(?: |$))"  # "تعبت أمي" is about her


def _feeling(english: str, adjectives: str, after_i: str, nouns: str, phrases: str = "") -> tuple[re.Pattern[str], ...]:
    """Patterns for one feeling: those that name the speaker, and those that leave it to the reader."""
    named = [f"{_I_EN} ?{_SOFTENERS_EN}(?:{english})",
             f"{_I_AR} {_SOFTENERS_AR}(?:{adjectives}|(?:{after_i})(?:ه|ا)?)",
             f"{_I_FEEL_AR} {_SOFTENERS_AR}ب?(?:ال)?(?:{nouns})"]
    if phrases:
        named.append(f"{_AND}(?:{phrases})")
    return _whole(*named), _whole(f"^{_SOFTENERS_AR}{_AND}(?:{adjectives})")


_FEELINGS = {
    "sad": _feeling(
        "sad|unhappy|depressed|heartbroken|miserable|upset",
        "(?:حزين|متضايق|مكتئب)(?:ه|ا)?|زعلان(?:ه)?(?! (?:مني|علي))", "محبط", "حزن|ضيق|ضيقه|اكتئاب",
        "ضايق صدري|ضاق صدري|صدري ضايق|ضايق خلقي"
        # "I'm down" alone mostly means "count me in".
        f"|{_I_EN} ?{_SOFTENERS_EN}(?:(?<=feel )|(?<=feeling )){_SOFTENERS_EN}down"),
    "tired": _feeling(
        "tired(?! of)|exhausted|worn out|burnt out|burned out|drained",
        f"(?:تعبان|مرهق|منهك|هلكان)(?:ه|ا)?|تعبت{_HER}", "متعب", "تعب|ارهاق"),
    "worried": _feeling(
        "worried|anxious|stressed|stressed out|nervous",
        "(?:قلقان|متوتر|مهموم|خايف)(?:ه|ا)?", "قلق|خائف", "قلق|توتر"),
}
# "When I'm tired I drink tea" and "he says I'm sad" are not news about how the speaker feels.
_NOT_NOW = _whole(
    "if", "when", "whenever", "unless", "you", "he", "she", "they", "think", "says", "said",
    f"{_AND}(?:اذا|لو|لما|هل|قال|قالت|يقول|تقول|يقولون|تظن|تحسب|تحس|تتوقع|يحسب)")


def feeling_of(text: str) -> str:
    """Return "sad", "tired" or "worried" when someone says that they are, and "" otherwise."""
    for clause, asked in _clauses(text):
        for name, (named, bare) in _FEELINGS.items():
            for match in named.finditer(clause):
                # "أنا تعبان وش أسوي؟" asks about something else, "أنا زعلان؟" asks about the feeling.
                if not (_NOT_NOW.search(clause, 0, match.start()) or _cancelled(clause, match.start(), _NEGATED)
                        or (asked and match.end() == len(clause))):
                    return name
            if not asked and bare.search(clause):
                return name
    return ""
