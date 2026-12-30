"""Group similar expressions before drawing a sample, independent of popularity."""

import math
import random
import re
import unicodedata
from collections import defaultdict
from difflib import SequenceMatcher

from .analysis import sentiment
from .sources import normalize

GUARDS = re.compile(
    r"不是|没有|不会|不要|不能|不|没|无|别|未|否|反对|支持|讨厌|喜欢|差|好|坏|难看|[0-9]+|[?]|[^\w\s]",
    re.I,
)


def options(params):
    limit = params.get("limit")
    mode = params.get("mode", "random")
    if limit is not None and (type(limit) is not int or not 1 <= limit <= 20000):
        raise ValueError("采集数量须为 1 到 20,000 的整数，留空表示全部。")
    if mode not in ("random", "order"):
        raise ValueError("请选择随机抽样或按来源顺序。")
    return limit, mode


def weight(n):
    return round(min(3, 1 + 0.5 * math.log2(max(1, n))), 3)


def signature(text):
    text = unicodedata.normalize("NFKC", text).casefold()
    key = re.sub(r"[\s,，。.!！、~～…:;“”‘’\"']+", "", text)
    if len(key) >= 6:
        key = re.sub("[啊呀啦哇呢]+$", "", key)
    return key or text.strip()


class Groups:
    """Match against representatives only, avoiding chains of weak matches."""

    def __init__(self):
        self.exact = {}
        self.blocks = defaultdict(list)
        self.keys = []
        self.members = []

    def add(self, row):
        key = signature(row["text"])
        group = self.exact.get(key)
        if group is None:
            # Keep short slogans and very long texts exact-only. Bound fuzzy comparisons.
            if 8 <= len(key) <= 300:
                guard = (tuple(GUARDS.findall(key)), sentiment(key))
                blocks = [(guard, key[:3]), (guard, key[-3:])]
                candidates = dict.fromkeys(i for block in blocks for i in self.blocks[block][-32:])
                best = 0.90
                for i in candidates:
                    ref = self.keys[i]
                    if min(len(key), len(ref)) < 0.84 * max(len(key), len(ref)):
                        continue
                    matcher = SequenceMatcher(None, key, ref, autojunk=False)
                    if matcher.quick_ratio() >= best and (score := matcher.ratio()) >= best:
                        best, group = score, i
                if group is None:
                    for block in set(blocks):
                        self.blocks[block].append(len(self.keys))
            if group is None:
                group = len(self.keys)
                self.keys.append(key)
                self.members.append([])
            self.exact[key] = group
        self.members[group].append(row)
        return group


def strata(settings):
    pct = settings.get("rootPct")
    if pct is not None and (type(pct) is not int or not 0 <= pct <= 100):
        raise ValueError("一级评论占比须为 0 至 100 的整数。")
    fill = settings.get("fill", False)
    if not isinstance(fill, bool):
        raise ValueError("请确认配额不足时的处理方式。")
    return pct, fill


def allocation(n, pct, roots, replies, fill=False):
    """Round once, then shrink proportionally or explicitly allow a transfer."""
    target = (n * pct + 50) // 100
    a, b = min(target, roots), min(n - target, replies)
    if pct in (0, 100) or a + b == n:
        return a, b
    if fill:
        a = min(roots, n - b)
        return a, min(replies, n - a)
    if not roots or not replies:
        return 0, 0
    divisor = math.gcd(pct, 100)
    left, right = pct // divisor, (100 - pct) // divisor
    scale = min(roots // left, replies // right, n // (left + right))
    if scale:
        return scale * left, scale * right
    # A whole ratio unit will not fit. Use the nearest feasible integer split.
    for k in range(min(n, roots + replies), 1, -1):
        x = (k * pct + 50) // 100
        if 0 < x < k and x <= roots and k - x <= replies:
            return x, k - x
    return 0, 0


def draw(pool, limit, mode, rng, root_pct, fill):
    def pick(seq, n):
        return rng.sample(seq, n) if mode == "random" and n < len(seq) else seq[:n]

    if root_pct is None:
        return pick(pool, min(limit or len(pool), len(pool))), {}
    strata({"rootPct": root_pct, "fill": fill})
    roots = []
    replies = []
    for group in pool:
        main = [r for r in group if r["parent"] == "0"]
        sub = [r for r in group if r["parent"] != "0"]
        # A cross-level duplicate occupies one slot. Prefer the primary post.
        if main and (root_pct != 0 or not sub):
            roots.append(main if root_pct == 100 else group)
        elif sub:
            replies.append(sub)
    goal = limit or len(pool)
    n, m = allocation(goal, root_pct, len(roots), len(replies), fill)
    if not n + m:
        raise ValueError(
            f"无法按比例抽样。可用一级 {len(roots)} 条、楼中楼 {len(replies)} 条，请调整比例或补充来源。"
        )
    target = (goal * root_pct + 50) // 100
    return pick(roots, n) + pick(replies, m), {
        "rootPct": root_pct,
        "fill": fill,
        "availableRoots": len(roots),
        "availableReplies": len(replies),
        "targetRoots": target,
        "targetReplies": goal - target,
        "selectedRoots": n,
        "selectedReplies": m,
    }


def sample(items, limit=None, mode="random", *, rng=None, root_pct=None, fill=False):
    options({"limit": limit, "mode": mode})
    groups = Groups()
    by_id = {}
    valid = 0
    for item in items:
        row = normalize(item)
        if not row:
            continue
        if row["key"] is not None:
            key = str(row["key"])
            if key in by_id:
                if by_id[key] != row["text"]:
                    raise ValueError("多个不同正文使用了同一评论编号，请检查来源。")
                continue
            by_id[key] = row["text"]
        valid += 1
        if valid > 20000:
            raise ValueError("候选超过 20,000 条，请缩小采集范围。")
        groups.add(row)
    if not valid:
        raise ValueError("未匹配到正文，请检查选择器或数据来源。")
    pool = groups.members
    selected, split = draw(pool, limit, mode, rng or random, root_pct, fill)
    rows = []
    extras = []
    for group in selected:
        # A fixed representative keeps the same source ID on repeated, reordered reads.
        rep = min(group, key=lambda r: (r["parent"] != "0", str(r["key"] or ""), r["text"]))
        rows.append(
            dict(
                text=rep["text"],
                id=rep["key"],
                time=rep["at"],
                like=rep["like"],
                parent=rep["parent"],
                topic=rep["topic"],
                sentiment=rep["emotion"],
            )
        )
        extras.append(
            [
                {
                    "text": r["text"],
                    "id": r["key"],
                    "at": r["at"],
                    "like": r["like"],
                    "parent": r["parent"],
                }
                for r in group
                if r is not rep
            ]
        )
    info = {
        **split,
        "limit": limit,
        "mode": mode,
        "raw": valid,
        "unique": len(pool),
        "merged": sum(len(group) for group in extras),
    }
    return rows, {"sample": info, "_extras": extras}
