"""Local POS-based terms for the word cloud, independent of clustering features."""

import re
from functools import lru_cache

import jieba.posseg as posseg

from .analysis import NEG, POS, STOP

# Generic nouns, particles mislabelled as nouns, and common reaction placeholders.
IGNORE = STOP | set(
    """
什么 难道 怎么 为啥 为什么 哪个 哪些 怎么样 什么样 干嘛 难道说 这么 那么 真是 确实 其实 完全 直接
时候 时间 大家 有人 有点 别人 人家 本人 你们 咱们 对方 各位 朋友 大哥 老哥 家人 兄弟
问题 情况 东西 事情 结果 方面 地方 关系 意思 角度 程度 内容 方式 评个 所有人 顺便 很大 之类 事情 某些 本质 事实 可能 原因
很多 一点 一样 不同 所谓 总之 基本 其他 其它 部分 一种 一些 一般 明显 根本 清楚 彻底
今天 昨天 明天 今年 去年 以前 以后 最后 一会 情形 这边 那边 说法 说实话 说真的
不好意思 没关系 不好说 不知道 大大方方 比比 有些 这个人 回复 评论 评论区 楼主 楼中楼
哈哈 呵呵 嘻嘻 笑死 笑哭 狗头 表情 真的好 doge tv up up主 bilibili http https www com
""".lower().split()
)

# Common noun uses that jieba tags as verbs, and sentiment phrases tagged as nouns.
TOPICS = set(
    """
指挥 操作 选手 发挥 配合 策略 表现 剧情 反转 画面 画风 建模 优化 转场 配音
配乐 掉帧 卡顿 闪退 延迟 帧率 立绘 特效 设计 版本 更新 音效 演技 体验 赛评
团建 节奏 训练 失误 决策 直播 主播 玩法 剪辑 质量 细节 平衡性 售后 价格 性价比
""".split()
)
OPINIONS = {w.lower() for w in POS + NEG} | set(
    """
开心 昏头 失衡 离谱 合理 不合理 公平 不公平 好玩 好用 难用 优美 精美 惊喜 逆天 高效
惊艳 震撼 失望 可惜 感动 无奈 讨喜 难受 难听 好听 不行 靠谱 糟心 刺激 吸引人
完美 动听 出色 细致 有趣 无趣 好笑 无语 看好 满足 着急 沉闷 乏味 复杂 自信 难懂 紧张 别扭
差劲 不太好 不怎么样 很爽 好强 很强 太强 太菜 太弱 太难 很稳 不好 不够好 太棒了 过瘾 糟糕 不错
""".split()
)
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
def cloud_terms(text):
    """Return immutable (word, kind) pairs. Count each word once per comment."""
    words = {}
    prefix = ""
    pending = None
    for word, tag in tagged_words(NOISE.sub(" ", text.lower())):
        if pending:
            if word == "杯" and pending[1] == "noun":
                pending = (pending[0] + word, "noun")
            words.setdefault(*pending)
            if len(words) >= 120:
                break
        pending = classify(word, tag, prefix)
        prefix = (prefix + word)[-10:]
    else:
        if pending:
            words.setdefault(*pending)

    return tuple(words.items())
