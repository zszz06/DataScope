"""Shared POS-based features for topic clustering and keyword clouds."""

import re
from functools import lru_cache

import jieba.posseg as posseg

from .lexicon import IGNORE, OPINIONS, TOPICS

# Recognize modifiers only next to an evaluation, not across a clause boundary.
NEGATION = re.compile(
    r"(?:并不是|并不|并非|不是|不够|不算|不太|没有|没那么|谈不上|不|没)(?:很|太|够|怎么|那么|特别|非常)?$"
)
NOISE = re.compile(r"https?://\S+|@[\w.-]+|\[[^\[\]\n]{1,32}\]|【(?:doge|笑哭|捂脸)】", re.I)
WORD = re.compile(r"[\u4e00-\u9fffA-Za-z0-9·]+")
SHORT_ADJ = set("强弱稳差好菜烂贵慢快难爽棒美卡")
DEGREE = set("太很真挺超好")


def classify(word, tag, prefix):
    if not WORD.fullmatch(word) or len(word) > 18 or word in IGNORE or word.isnumeric():
        return None
    if re.fullmatch(r"(.)\1{2,}", word):
        return None
    if len(word) == 1 and word in SHORT_ADJ:
        modifier = re.search(r"(?:特别|非常|有点|不够|不太|不|没|太|很|真|挺|超|好)$", prefix)
        if modifier:
            lead = modifier[0]
            before = NEGATION.search(prefix[: -len(lead)])
            return (before[0] if before else "") + lead + word, "opinion"
    if len(word) == 1:
        return None
    if tag == "title" or word in TOPICS:
        return word, "noun"
    # "太精彩" and "精彩" refer to the same descriptor.
    if len(word) > 2 and word[0] in DEGREE and word[1:] in OPINIONS:
        prefix += word[0]
        word = word[1:]
    if (
        word in OPINIONS
        or tag in {"a", "an", "ad"}
        or (len(word) == 2 and word[0] in DEGREE and word[1] in SHORT_ADJ)
    ):
        if len(word) > 1 and word[0] in DEGREE and NEGATION.search(prefix + word[0]):
            prefix += word[0]
            word = word[1:]
        neg = NEGATION.search(prefix)
        return (neg[0] if neg else "") + word, "opinion"
    if (
        tag.startswith("n")
        or tag == "vn"
        or (tag == "eng" and re.fullmatch(r"[a-z][a-z0-9]{1,11}", word))
    ):
        return word, "noun"
    return None


PHRASE = re.compile(r"《([\w·]{2,18})》|(好用|赛评)")


def tagged_words(text):
    """Protect quoted work titles and phrases often cut into single characters."""
    start = 0
    for match in PHRASE.finditer(text):
        yield from posseg.cut(text[start : match.start()], HMM=False)
        if match[1]:
            yield "《", "x"
            yield match[1], "title"
            yield "》", "x"
        else:
            yield match[2], "x"
        start = match.end()
    yield from posseg.cut(text[start:], HMM=False)


@lru_cache(maxsize=24000)
def features(text):
    """Cache the tagged stream once for both consumers."""
    words = []
    prefix = ""
    pending = None
    for word, tag in tagged_words(NOISE.sub(" ", text.lower())):
        if pending:
            if word == "杯" and pending[1] == "noun":
                pending = (pending[0] + word, "noun")
            words.append(pending)
            if len(words) >= 120:
                break
        pending = classify(word, tag, prefix)
        prefix = (prefix + word)[-10:]
    else:
        if pending:
            words.append(pending)

    return tuple(words)


def cloud_terms(text):
    """Count each word once per comment."""
    return tuple(dict(features(text)).items())
