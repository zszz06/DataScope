"""Local, explainable text analysis. No model download or remote execution."""

import logging
import math
import re
from collections import Counter

import jieba

from .lexicon import NEG, POS
from .wordcloud import features

jieba.setLogLevel(logging.WARNING)
LABELS = ("正面", "中性", "负面", "待判断")
FAMILIES = {
    "性能优化": "性能 优化 闪退 帧率 掉帧 卡顿 显卡 流畅 主城 崩溃",
    "画面表现": "画面 光影 分辨率 画质 色彩 清晰度",
    "操作体验": "手柄 操作 闪避 延迟 键位 震动",
    "角色设计": "角色 立绘 建模 服饰 配色",
    "剧情体验": "剧情 反转 故事 伏笔 台词",
    "音乐音效": "音效 原声 音乐 配乐 歌曲 音量",
}
for term in set(POS + NEG + ["掉帧", "帧率", "楼中楼", "性价比"]):
    jieba.add_word(term)


def sentiment(text):
    """Negation flips polarity. Mixed, ironic and unclear texts are reviewable."""
    signs = set()
    matches = re.finditer(
        "|".join(map(re.escape, sorted(POS + NEG, key=len, reverse=True))), text, re.I
    )
    for match in matches:
        sign = 1 if match[0] in POS else -1
        if re.search(r"(?:不|并不|没|没有|不是|谈不上|不太|不再|再也不)$", text[: match.start()]):
            sign = -sign
        signs.add(sign)
    if len(signs) > 1 or any(
        x in text for x in ["呵呵", "笑死", "真棒，又", "好好好", "狗头", "反讽"]
    ):
        return 3
    if not signs:
        return 3 if len(re.sub(r"\W", "", text)) < 3 else 1
    return 0 if 1 in signs else 2


def terms(text):
    """Use the same POS and noise filters as the cloud, preserving term frequency."""
    return tuple(word for word, _ in features(text))


def cosine(x, y):
    return sum(v * y.get(k, 0) for k, v in x.items())


def unit(x):
    norm = math.sqrt(sum(v * v for v in x.values())) or 1
    return {k: v / norm for k, v in x.items()}


def analyze(rows, ignored=frozenset()):
    """Calculate corpus TF-IDF, deterministic spherical k-means and MMR ranks."""
    docs = [Counter(w for w in r["tokens"] if w not in ignored) for r in rows]
    nouns = {w for r in rows for w, kind in r.get("cloudTerms", {}).items() if kind == "noun"}
    df = Counter(k for d in docs for k in d)
    weights = {k: 1 + math.log((len(rows) + 1) / (n + 1)) for k, n in df.items()}
    vec = [unit({k: (1 + math.log(n)) * weights[k] for k, n in d.items()}) for d in docs]
    labels = []

    def label(name):
        if name not in labels:
            labels.append(name)
        return labels.index(name)

    rest = []
    for i, row in enumerate(rows):
        hits = {k: sum(t in docs[i] for t in hint.split()) for k, hint in FAMILIES.items()}
        category = max(hits, key=hits.get)
        if row["topic"] or hits[category]:
            row["t"] = label(row["topic"] or category)
        elif vec[i]:
            rest.append(i)
        else:
            row["t"] = label("其他")
    # Limit the number of clusters and seed each with a distinct frequent term.
    if rest:
        counts = Counter(k for i in rest for k in vec[i])

        def priority(word):
            return counts[word] * (1.5 if word in nouns else 1)

        seeds = sorted(counts, key=priority, reverse=True)[
            : min(6, 1 + int(math.sqrt(len(rest) / 4)))
        ]
        centers = [{word: 1} for word in seeds]
        for _ in range(5):
            groups = [[] for _ in centers]
            for i in rest:
                j = max(range(len(centers)), key=lambda j, i=i: cosine(vec[i], centers[j]))
                groups[j].append(i)
            centers = [unit(Counter({})) for _ in groups]
            for j, group in enumerate(groups):
                total = Counter()
                for i in group:
                    total.update(vec[i])
                centers[j] = unit(total)
        for c, group in zip(centers, groups, strict=True):
            ranked = sorted(
                c, key=lambda word: c[word] * (1.5 if word in nouns else 1), reverse=True
            )
            # A single incidental word should not become the second half of a large topic.
            common = Counter(word for i in group for word in docs[i])
            chosen = [word for word in ranked if common[word] >= 2 or len(group) < 4][:2]
            name = " · ".join(chosen or ranked[:1]) or "其他"
            for i in group:
                rows[i]["t"] = label(name)
    groups = {}
    for i, r in enumerate(rows):
        r["rank"] = 0
        if len(r["text"]) >= 5 and vec[i]:
            groups.setdefault((r["t"], r["e"]), {}).setdefault(re.sub(r"\W", "", r["text"]), i)
    for group in groups.values():
        center = Counter()
        for i in group.values():
            center.update(vec[i])
        norm = unit(center)
        relevance = {i: cosine(vec[i], norm) for i in group.values()}
        selected = []
        for rank in range(min(3, len(relevance))):

            def score(i, selected=selected, relevance=relevance):
                novelty = max((cosine(vec[i], vec[j]) for j in selected), default=0)
                return (0.7 * relevance[i] - 0.3 * novelty, rows[i]["like"] or 0)

            best = max(relevance, key=score)
            selected.append(best)
            rows[best]["rank"] = rank + 1
            del relevance[best]
    return labels
