"""Bounded automatic pagination over rendered video threads."""

import json

from .bilibili import parse_replies
from .sampling import Groups
from .sources import MAX_BYTES, normalize


class VideoPool:
    """Track unique text groups across pages before calculating layer deficits."""

    def __init__(self, thread, settings, initial):
        self.thread = thread
        self.seen = set()
        self.groups = Groups()
        self.roots = set()
        self.children = set()
        self.extra = []
        self.pages = 0
        self.stale = 0
        self.limit = settings.get("limit")
        self.pct = settings.get("rootPct")
        self.can_expand = False
        self.expand = settings.get("expand", False)
        self.buffer = settings.get("mode", "random") == "random"
        self.max_pages = min(60, max(10, ((self.limit or 1000) + 14) // 15 + 3))
        for row in initial:
            self.add(row)

    def add(self, row):
        if row["id"] in self.seen:
            return
        item = normalize(row)
        if not item:
            return
        self.seen.add(row["id"])
        index = self.groups.add(item)
        if item["parent"] == "0":
            self.roots.add(index)
            self.can_expand |= row.get("replyCount") != 0
        else:
            self.children.add(index)

    @property
    def counts(self):
        return len(self.roots), len(self.children - self.roots)

    def enough(self, buffer=False):
        if self.limit is None:
            return False
        n = self.limit
        if self.pct is None:
            return len(self.groups.members) >= n
        roots = (n * self.pct + 50) // 100
        replies = n - roots
        # Offer the sampler a wider range of primary comments when possible.
        margin = min(20, (roots + 9) // 10) if buffer and self.buffer else 0
        a, b = self.counts
        if a < roots + margin:
            return False
        # Read further replies from thread pages once primary coverage is sufficient.
        return b >= replies or (buffer and self.expand and self.can_expand and roots > 0)

    def consume(self, raw):
        if not isinstance(raw, str) or len(raw.encode()) > MAX_BYTES:
            raise ValueError("视频评论批次异常，已停止。")
        batch = json.loads(raw)
        if not isinstance(batch, list):
            raise ValueError("视频评论列表格式已变化。")
        before = len(self.seen)
        if batch:
            rows, _ = parse_replies(
                {"code": 0, "data": {"replies": batch}}, self.thread, allow_empty=True
            )
            for r in rows:
                if r["id"] in self.seen:
                    continue
                if len(self.seen) >= 20000:
                    return "候选上限"
                self.add(r)
                self.extra.append(r)
        if len(self.seen) > before:
            self.pages += 1
            self.stale = 0
        else:
            self.stale += 1
        if self.enough(buffer=True):
            return "达到配额" if self.enough() else "一级已足，继续展开回复"
        if self.pages >= self.max_pages:
            return "分页上限"
        if self.stale >= 12:
            return "连续等待未加载新评论"
        return None

    def report(self, reason):
        roots = sum(r["parent"] == "0" for r in self.extra)
        return self.extra, dict(
            roots=roots, replies=len(self.extra) - roots, pages=self.pages, reason=reason
        )
