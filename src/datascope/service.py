"""Serial command handler used from the desktop worker thread."""

import json
import os
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path

import httpx

from .bilibili import expand_pool, fetch_replies, opus_url
from .sampling import options, sample
from .sources import CST, fetch, now
from .store import Store

EXAMPLES = [
    ("画面", "山谷的光影和水面非常漂亮", "调整画面亮度的选项在哪里？", "画面太亮了，看不清远处"),
    ("性能", "这次更新之后主城不掉帧了", "性能测试用的显卡是什么？", "主城还是卡顿，偶尔闪退"),
    ("音效", "音乐和环境很搭，特别喜欢", "原声音乐什么时候发布？", "对白音量太小，音乐太大"),
    ("操作", "手柄操作比之前方便", "键位可以自定义吗？", "操作延迟严重，闪避不及时"),
    ("剧情", "剧情最后的反转很精彩", "这个故事是序章之前吗？", "结尾太无聊，剧情让人失望"),
    ("角色", "角色的配色很漂亮", "建模参考了哪些设计？", "角色动作太慢，我不喜欢"),
]


def example(store):
    for i, title in enumerate(
        ["星海纪行 · 实机体验", "落日之城 · 开发者访谈", "远境计划 · 角色预告"]
    ):
        rows = []
        for d in range(30):
            for j in range(6 + (d * 7 + i * 5) % 19):
                topic = (j + d + i) % len(EXAMPLES)
                body = EXAMPLES[topic][(1, 1, 1, 2, 2, 3, 3)[(d + j * 3 + i) % 7]]
                date = datetime.now(CST).replace(
                    hour=(j * 5 + d) % 24, minute=j, second=0, microsecond=0
                ) - timedelta(days=d)
                rows.append(
                    {
                        "id": f"{d}-{j}",
                        "text": ["", "回看两遍，", "个人觉得，", "刚体验完，"][j % 4] + body,
                        "time": date.isoformat(),
                        "like": (j**2 * 3 + d * 7 + i) % 371,
                    }
                )
        store.ingest(rows, "[示例] " + title, "demo:" + str(i), "合成样本")


def suggest(prompt, options):
    endpoint = os.environ.get("DATASCOPE_AI_URL", "")
    key = os.environ.get("DATASCOPE_AI_KEY", "")
    model = os.environ.get("DATASCOPE_AI_MODEL", "")
    if not endpoint.startswith("https://") or not key or not model:
        raise ValueError("请配置 DATASCOPE_AI_URL、DATASCOPE_AI_KEY 和 DATASCOPE_AI_MODEL 后重启")
    res = httpx.post(
        endpoint,
        headers={"Authorization": "Bearer " + key},
        json={
            "model": model,
            "messages": [
                {
                    "role": "system",
                    "content": "根据用户要求选择一种图表。仅返回下列选项中的一个原文："
                    + "、".join(options),
                },
                {"role": "user", "content": prompt[:2000]},
            ],
        },
        timeout=25,
    )
    res.raise_for_status()
    choice = res.json()["choices"][0]["message"]["content"].strip()
    if choice not in options:
        raise ValueError("模型未返回支持的图表类型")
    return choice


class Service:
    def __init__(self, base):
        self.base = Path(base)
        self.base.mkdir(parents=True, exist_ok=True)
        self.cfg_path = self.base / "preferences.json"
        self.config = {
            "theme": "浅色",
            "tray": False,
            "ai": False,
            "workspace": str(self.base / "我的数据"),
        }
        if self.cfg_path.exists():
            self.config.update(json.loads(self.cfg_path.read_text(encoding="utf8")))
        self.preview = None
        self.store = None
        path = Path(self.config["workspace"])
        if not self.cfg_path.exists() or (path / "data.sqlite3").is_file():
            self.store = Store(path)

    def preferences(self):
        tmp = self.cfg_path.with_suffix(".new")
        tmp.write_text(json.dumps(self.config, ensure_ascii=False), encoding="utf8")
        tmp.replace(self.cfg_path)

    def collect(self, p):
        canonical = opus_url(p["url"])
        url = canonical or p["url"]
        selector = "" if canonical else p["selector"].strip()
        limit, mode = options(p.get("sampling") or {})
        expand = bool(canonical) and (p.get("sampling") or {}).get("expand") is True
        key = (self.store.path, url, selector, limit, mode, expand)
        if p.get("ticket"):
            cached = self.preview
            if (
                not cached
                or cached[0] != key
                or cached[1] != p["ticket"]
                or time.monotonic() > cached[2]
            ):
                raise ValueError("预览已过期，请重新预览。")
            rows, info = cached[3:]
        else:
            self.preview = None
            if canonical:
                thread = p.get("thread")
                if not thread:
                    raise ValueError("请通过桌面客户端打开动态链接")
                rows, total = fetch_replies(url, thread)
                info = {"thread": thread, "total": total}
                if expand:
                    rows, info["expansion"] = expand_pool(url, thread, rows)
            else:
                rows = fetch(url, selector)
                info = {}
            info["at"] = now()
            rows, details = sample(rows, limit, mode)
            details["sample"]["expand"] = expand
            info.update(details)
        if p.get("preview"):
            ticket = uuid.uuid4().hex
            self.preview = (key, ticket, time.monotonic() + 300, rows, info)
            return {
                "ticket": ticket,
                "count": len(rows),
                "total": info.get("total"),
                "sample": info["sample"],
                "examples": [r["text"][:180] for r in rows[:5]],
            }
        name = p.get("name", "").strip() or info.get("thread", {}).get("title") or url[:60]
        result = self.store.ingest(
            rows, name, url, "网页", selector, 0 if canonical else p["freq"], capture=info
        )
        self.preview = None
        return result

    def call(self, op, p):
        db = self.store
        if op == "settings":
            self.config.update({k: p[k] for k in ["theme", "tray", "ai"] if k in p})
            self.preferences()
            return True
        if op == "workspace":
            path = Path(p["path"])
            if p["mode"] == "backup":
                return db.backup(path / ("backup-" + datetime.now().strftime("%Y%m%d-%H%M%S")))
            if p["mode"] == "move":
                db.backup(path)
            if p["mode"] == "open" and not (path / "data.sqlite3").is_file():
                raise ValueError("所选目录中没有 data.sqlite3")
            if p["mode"] == "create" and (path / "data.sqlite3").exists():
                raise ValueError("目录已有数据库，请使用打开工作区")
            workspace = Store(path)
            workspace.snapshot()
            self.preview = None
            self.store = workspace
            self.config["workspace"] = str(workspace.folder)
            self.preferences()
            return True
        if op == "get":
            return {"config": self.config, "data": db.snapshot() if db else None}
        if not db:
            raise ValueError("工作区不可用，请重新选择")
        if op == "demo":
            example(db)
            return True
        if op == "import":
            return db.load_file(
                p["path"],
                p.get("name", ""),
                p.get("url", ""),
                p.get("selector", ""),
                p.get("sampling"),
            )
        if op == "web":
            return self.collect(p)
        if op == "mutate":
            return db.mutate(p["action"], p["ids"], p.get("value"))
        if op == "similar":
            return db.similar(p["id"])
        if op == "versions":
            return db.versions(p["id"])
        if op == "refresh":
            return db.refresh(p["id"], p.get("sampling"))
        if op == "tick":
            due = db.due()
            for task in due:
                try:
                    db.refresh(task)
                except Exception:
                    continue  # the failure is logged in SQLite
            return len(due)
        if op == "save" and p["key"] in ("charts", "reports"):
            return db.save(p["key"], p["value"])
        if op == "ai" and self.config["ai"]:
            return suggest(
                p["prompt"], ["趋势折线图", "情感环形图", "话题条形图", "关键词云", "评论柱状图"]
            )
        raise ValueError("未启用此功能")
