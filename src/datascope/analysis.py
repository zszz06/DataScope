"""Local, explainable text analysis. No model download or remote execution."""

import logging
import math
import re
from collections import Counter
from functools import lru_cache

import jieba

jieba.setLogLevel(logging.WARNING)
LABELS = ("正面", "中性", "负面", "待判断")
POS = "喜欢 满意 推荐 很好 不错 优秀 精彩 惊艳 流畅 稳定 清晰 细腻 友好 方便 好看 舒服 进步 完美 好评 赞 漂亮 很棒 太棒 很赞 解决了 丝滑 给力 支持 期待 不掉帧 不卡".split()
NEG = "失望 不满 太差 很差 糟糕 讨厌 差评 浪费 难用 难看 无聊 反感 崩溃 闪退 卡顿 掉帧 太慢 太贵 难受 噪音 太大 延迟 严重 坑 拉胯 恶心 坏了 失败 一星 BUG".split()
STOP = set(
    "这个 那个 真的 没有 怎么 感觉 还是 就是 这样 可以 视频 觉得 比较 什么 非常 比如 不知道 已经 但是 UP 他们 我们 这次 之前 个人 更新 终于 一下 自己 一个 现在 还有 一直 的 是".split()
)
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


@lru_cache(maxsize=24000)
def terms(text):
    return tuple(
        w
        for w in jieba.cut(text.lower(), HMM=False)
        if len(w) > 1 and w not in STOP and re.fullmatch(r"[\w]+", w) and not w.isnumeric()
    )[:120]


def cosine(x, y):
    return sum(v * y.get(k, 0) for k, v in x.items())


def unit(x):
    norm = math.sqrt(sum(v * v for v in x.values())) or 1
    return {k: v / norm for k, v in x.items()}


def analyze(rows):
    """Calculate corpus TF-IDF, deterministic spherical k-means and MMR ranks."""
    docs = [Counter(r["tokens"]) for r in rows]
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
        hits = {k: sum(t in row["text"] for t in hint.split()) for k, hint in FAMILIES.items()}
        category = max(hits, key=hits.get)
        if row["topic"] or hits[category]:
            row["t"] = label(row["topic"] or category)
        elif vec[i]:
            rest.append(i)
        else:
            row["t"] = label("其他")
    # Limit the number of clusters and seed each with a distinct frequent term.
    if rest:
        centers = [
            {w: 1}
            for w, _ in Counter(k for i in rest for k in vec[i]).most_common(
                min(6, 1 + int(math.sqrt(len(rest) / 4)))
            )
        ]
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
            for i in group:
                rows[i]["t"] = label(" · ".join(sorted(c, key=c.get, reverse=True)[:2]) or "其他")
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
