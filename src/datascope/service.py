"""Serial command handler used from the desktop worker thread."""

import json
import os
import time
import uuid
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

import httpx

from . import __version__
from .bilibili import SHORT, VIDEO, bili_url, collect_bili, expand_pool, fetch_replies, video_thread
from .library import TaskLibrary
from .projects import (
    inspect_project,
    move_plan,
    recover_or_purge,
    recycle,
    relocate,
    rollback_recycle,
    trash_list,
    update_project,
)
from .sampling import options, sample, strata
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


@dataclass
class Preview:
    source: tuple
    choice: tuple
    ticket: str
    expires: float
    candidates: list
    metadata: dict
    rows: list
    info: dict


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
        self.video_fetch = None
        self.project_preview = None
        path = Path(self.config["workspace"])
        default_root = (
            path.parent
            if self.base.name == ".client" and self.base.parent == path
            else self.base / "任务工作区"
        )
        self.config.setdefault("taskRoot", str(default_root.resolve()))
        if not self.cfg_path.exists() or (path / "data.sqlite3").is_file():
            self.store = Store(path)

    def preferences(self):
        tmp = self.cfg_path.with_suffix(".new")
        tmp.write_text(json.dumps(self.config, ensure_ascii=False), encoding="utf8")
        tmp.replace(self.cfg_path)

    @property
    def library(self):
        return TaskLibrary(self.config["taskRoot"])

    def activate(self, store):
        old = self.config["workspace"]
        self.config["workspace"] = str(store.folder)
        try:
            self.preferences()
        except Exception:
            self.config["workspace"] = old
            raise
        self.store = store
        self.preview = None

    def collect(self, p):
        group = p.get("group", "")
        self.library.destination(group)
        canonical = bili_url(p["url"])
        url = canonical or p["url"]
        selector = "" if canonical else p["selector"].strip()
        settings = p.get("sampling") or {}
        limit, mode = options(settings)
        pct, fill = strata(settings)
        source_key = (
            self.store.path,
            url,
            selector,
            settings.get("expand"),
            settings.get("widen"),
            settings.get("supplement"),
        )
        choice = (limit, mode, pct, fill)
        cached = self.preview
        if p.get("ticket"):
            if (
                not cached
                or cached.source != source_key
                or cached.ticket != p["ticket"]
                or time.monotonic() > cached.expires
                or (not p.get("preview") and choice != cached.choice)
            ):
                raise ValueError("预览已过期，请重新预览。")
            candidates, metadata = cached.candidates, cached.metadata
            rows, info = cached.rows, cached.info
            expires = cached.expires
        else:
            self.preview = None
            if canonical:
                if url.startswith((VIDEO, SHORT)):
                    thread = video_thread(url)
                    url = VIDEO + thread["bvid"]
                else:
                    thread = p.get("thread")
                if not thread:
                    raise ValueError("请通过桌面客户端打开动态链接")
                rows, info = collect_bili(
                    url, thread, settings, fetch_replies, expand_pool, video_fetch=self.video_fetch
                )
            else:
                rows = fetch(url, selector)
                info = {}
            info["at"] = now()
            candidates, metadata = rows, info
            expires = time.monotonic() + 300
        if not p.get("ticket") or p.get("preview"):
            info = metadata.copy()
            rows, details = sample(candidates, limit, mode, root_pct=pct, fill=fill)
            if canonical:
                details["sample"].update(
                    {k: settings.get(k) for k in ("expand", "widen", "supplement")}
                )
            info.update(details)
        if p.get("preview"):
            ticket = uuid.uuid4().hex
            self.preview = Preview(
                source_key, choice, ticket, expires, candidates, metadata, rows, info
            )
            return {
                "ticket": ticket,
                "count": len(rows),
                "total": info.get("total"),
                "thread": info.get("thread"),
                "sample": info["sample"],
                "rootScan": info.get("rootScan"),
                "videoPage": info.get("videoPage"),
                "warning": info.get("expansion", {}).get("warning"),
                "reused": bool(p.get("ticket")),
                "examples": [r["text"][:180] for r in rows[:5]],
            }
        source = info.get("thread", {})
        if source.get("bvid"):
            url = VIDEO + source["bvid"]
        name = p.get("name", "").strip() or source.get("title") or url[:60]
        workspace, result = self.library.write_task(
            name,
            "网页",
            url,
            selector,
            lambda db: db.ingest(rows, name, url, "网页", selector, p.get("freq", 0), capture=info),
            force_new=p.get("forceNew", False),
            group=group,
            active=self.store.folder,
        )
        self.activate(workspace)
        return result

    def project_info(self, params):
        self.project_preview = None
        folders = params.get("folders", [params.get("folder")])
        if (
            not isinstance(folders, list)
            or not folders
            or not all(isinstance(f, str) for f in folders)
            or len(folders) != len(set(folders))
        ):
            raise ValueError("请选择有效且不重复的项目。")
        library = self.library
        known = {item["folder"] for item in library.list()}
        if not set(folders) <= known:
            raise ValueError("项目不存在或已移动，请刷新后重试。")
        details = {library.root / f: inspect_project(library.root / f) for f in folders}
        ticket = uuid.uuid4().hex
        self.project_preview = (ticket, details)
        items = [
            dict(data, folder=key, linked=sorted(data["linked"]), optional=sorted(data["optional"]))
            for key, data in zip(folders, details.values(), strict=True)
        ]
        return (
            dict(ticket=ticket, items=items)
            if "folders" in params
            else dict(items[0], ticket=ticket)
        )

    def confirm_projects(self, p):
        preview, self.project_preview = self.project_preview, None
        if not preview or preview[0] != p.get("ticket"):
            raise ValueError("请重新确认需要操作的项目。")
        entries = preview[1]
        library = self.library
        valid = {library.root / item["folder"] for item in library.list()}
        for folder, previous in entries.items():
            if folder not in valid or previous != inspect_project(folder):
                raise ValueError("项目内容发生变化，请重新确认。")
        return entries

    def remove_project(self, p):
        entries = self.confirm_projects(p)
        if len(entries) > 1 and p.get("files"):
            raise ValueError("批量删除只处理已关联文件。")
        active = self.store and self.store.folder in entries
        home = Store(self.base / "项目主页") if active else None
        selected = p.get("files", [])
        with ExitStack() as undo:
            for folder, info in entries.items():
                recycle(folder, info, selected)
                undo.callback(rollback_recycle, folder, set(info["linked"]).union(selected))
            if active:
                self.activate(home)
            undo.pop_all()
        self.preview = None
        return True

    def edit_projects(self, p):
        entries = self.confirm_projects(p)
        name = p.get("name")
        if name is not None:
            if not isinstance(name, str) or not 1 <= len(name.strip()) <= 120 or len(entries) != 1:
                raise ValueError("请输入 1 至 120 个字符的项目名称。")
            name = name.strip()
        paths = {}
        if "group" in p:
            parent = self.library.destination(p["group"])
            paths = move_plan(parent, entries)
        with ExitStack() as undo:
            if paths and not parent.exists():
                parent.mkdir()
                undo.callback(parent.rmdir)
            for source, info in entries.items():
                target = paths.get(source, source)
                if source != target:
                    relocate(source, target)
                    undo.callback(relocate, target, source)
                if source != target or name:
                    update_project(target, source, name or info["name"])
                    undo.callback(update_project, target, source, info["name"], reverse=True)
            if self.store and self.store.folder in paths:
                self.activate(Store(paths[self.store.folder]))
            undo.pop_all()
        self.preview = None
        return len(paths)

    def call(self, op, p):
        db = self.store
        if self.preview and time.monotonic() > self.preview.expires:
            self.preview = None
        if op == "settings":
            self.config.update({k: p[k] for k in ["theme", "tray", "ai"] if k in p})
            self.preferences()
            return True
        if op == "projectInfo":
            return self.project_info(p)
        if op == "editProjects":
            return self.edit_projects(p)
        if op == "removeProject":
            return self.remove_project(p)
        if op == "projectTrash":
            return trash_list(self.library)
        if op in ("restoreProject", "purgeProject"):
            return recover_or_purge(self.library, p["id"], purge=op == "purgeProject")
        if op == "switchTask":
            workspace = Store(self.library.resolve(p["folder"]))
            workspace.snapshot()
            self.activate(workspace)
            return True
        if op == "workspace":
            path = Path(p["path"])
            if p["mode"] == "root":
                if not path.is_dir():
                    raise ValueError("请选择已有文件夹作为任务总目录。")
                self.config["taskRoot"] = str(path.resolve())
                self.preview = None
                self.preferences()
                return True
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
            entries = self.library.list()
            for entry in entries:
                entry["active"] = (
                    db is not None and db.folder == self.library.root / entry["folder"]
                )
            return {
                "config": {**self.config, "version": __version__},
                "data": db.snapshot() if db else None,
                "library": entries,
            }
        if not db:
            raise ValueError("工作区不可用，请重新选择")
        if op == "demo":
            if self.library.root in db.folder.parents:
                db = Store(self.base / "示例工作区")
                self.activate(db)
            example(db)
            return True
        if op == "import":
            path = Path(p["path"])
            name = p.get("name") or path.stem
            url = p.get("url", "")
            selector = p.get("selector", "")
            sampling = p.get("sampling")
            kind = "抽样导入" if sampling is not None else ("B 站评论" if url else "文件导入")
            workspace, result = self.library.write_task(
                name,
                kind,
                url or str(path.resolve()),
                selector,
                lambda dest: dest.load_file(path, name, url, selector, sampling),
                force_new=p.get("forceNew", False),
                group=p.get("group", ""),
                active=self.store.folder,
            )
            self.activate(workspace)
            return result
        if op == "web":
            return self.collect(p)
        if op == "mutate":
            return db.mutate(p["action"], p["ids"], p.get("value"))
        if op == "similar":
            return db.similar(p["id"])
        if op == "versions":
            return db.versions(p["id"])
        if op == "refresh":
            return db.refresh(p["id"], p.get("sampling"), video_fetch=self.video_fetch)
        if op == "revision":
            return db.revision()
        if op == "tick":
            return db.run_due(self.video_fetch)
        if op == "save" and p["key"] == "cloudIgnore":
            words = p.get("value")
            if (
                not isinstance(words, list)
                or len(words) > 500
                or any(not isinstance(w, str) or not 1 <= len(w.strip()) <= 32 for w in words)
            ):
                raise ValueError("最多可忽略 500 个词，每个词限 32 个字符。")
            return db.save("cloudIgnore", list(dict.fromkeys(w.strip().lower() for w in words)))
        if op == "save" and p["key"] in ("charts", "reports"):
            return db.save(p["key"], p["value"])
        if op == "ai" and self.config["ai"]:
            return suggest(
                p["prompt"], ["趋势折线图", "情感环形图", "话题条形图", "关键词云", "评论柱状图"]
            )
        raise ValueError("未启用此功能")
