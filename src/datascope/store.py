"""Transactional SQLite workspace with a durable update history."""

import hashlib
import json
import sqlite3
import time
from collections import Counter
from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path

from .analysis import LABELS, analyze, sentiment, terms
from .bilibili import AccessDenied, collect_bili, expand_pool, fetch_replies
from .projects import TRASH
from .sampling import options, sample, strata, weight
from .sources import CST, fetch, normalize, now, read_payload
from .wordcloud import cloud_terms

INTERVALS = (0, 30, 60, 360, 1440)

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY, name TEXT, type TEXT, url TEXT, selector TEXT,
    freq INTEGER, paused INTEGER DEFAULT 0, due REAL, UNIQUE(type,url,selector));
CREATE TABLE IF NOT EXISTS comments(id INTEGER PRIMARY KEY AUTOINCREMENT,src INTEGER REFERENCES tasks(id),
    external TEXT, text TEXT, at TEXT, first_seen TEXT, likes INTEGER, parent TEXT,
    topic TEXT, emotion INTEGER, override INTEGER, star INTEGER DEFAULT 0, bin INTEGER DEFAULT 0,
    UNIQUE(src,external));
CREATE INDEX IF NOT EXISTS published ON comments(at);
CREATE TABLE IF NOT EXISTS similar(
    comment_id INTEGER PRIMARY KEY REFERENCES comments(id) ON DELETE CASCADE,
    copies INTEGER NOT NULL, evidence TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS history(id INTEGER REFERENCES comments(id) ON DELETE CASCADE,
    at TEXT, body TEXT, likes INTEGER);
CREATE INDEX IF NOT EXISTS versions ON history(id);
CREATE TABLE IF NOT EXISTS logs(task INTEGER, msg TEXT,date TEXT);
CREATE TABLE IF NOT EXISTS observations(
    task INTEGER REFERENCES tasks(id), at TEXT, origin TEXT, total INTEGER,
    roots INTEGER, replies INTEGER, added INTEGER, updated INTEGER, error TEXT, missed INTEGER);
CREATE TABLE IF NOT EXISTS captures(task INTEGER PRIMARY KEY REFERENCES tasks(id), info TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS state(key TEXT PRIMARY KEY, value TEXT);
PRAGMA user_version=1;
"""


class Store:
    def __init__(self, folder):
        self.folder = Path(folder).expanduser().resolve()
        self.folder.mkdir(exist_ok=True, parents=True)
        self.path = self.folder / "data.sqlite3"
        if (self.folder / TRASH).exists():
            raise ValueError("项目已移入回收站，请先还原。")
        with self.connect(create=True) as db:
            if db.execute("pragma user_version").fetchone()[0] > 1:
                raise ValueError("数据库版本过高")
            db.executescript(SCHEMA)
            # Keep the latest successful pre-upgrade capture as a comparison baseline.
            db.execute("""INSERT INTO observations(task,at,origin,total,roots,replies,added,updated,missed)
                SELECT task, json_extract(info,'$.at'), '历史批次',json_extract(info,'$.total'),
                    json_extract(info,'$.count')-json_extract(info,'$.replies'),
                    json_extract(info,'$.replies'),json_extract(info,'$.added'),
                    json_extract(info,'$.updated'),0
                FROM captures JOIN tasks ON tasks.id=captures.task
                WHERE type='网页' AND json_valid(info) AND json_extract(info,'$.at') IS NOT NULL
                AND NOT EXISTS (SELECT 1 FROM observations WHERE observations.task=captures.task)""")

    @contextmanager
    def connect(self, *, create=False):
        # A stale window must never recreate a project deleted by another instance.
        uri = self.path.as_uri() + ("?mode=rwc" if create else "?mode=rw")
        with closing(sqlite3.connect(uri, uri=True, timeout=12)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            yield db

    def backup(self, target):
        path = Path(target) / "data.sqlite3"
        path.parent.mkdir(exist_ok=True, parents=True)
        path.touch(exist_ok=False)
        try:
            with self.connect() as db, closing(sqlite3.connect(path)) as dest:
                db.backup(dest)
                if dest.execute("pragma integrity_check").fetchone()[0] != "ok":
                    raise ValueError("备份完整性检查失败")
        except Exception:
            path.unlink(missing_ok=True)
            raise
        return str(path.parent)

    def ingest(
        self,
        items,
        name,
        url,
        kind="文件导入",
        selector="",
        freq=0,
        *,
        capture=None,
        origin="手动",
        missed=0,
        refreshing=False,
    ):
        stamp = now()
        rows = [row for item in items if (row := normalize(item))]
        if not rows:
            raise ValueError("未找到评论正文，请检查数据字段或 CSS 选择器")
        if len(rows) > 20000:
            raise ValueError("单批最多 20000 条，请分批导入")
        if type(freq) is not int or freq not in INTERVALS:
            raise ValueError("采集间隔不合法")
        if not name.strip():
            raise ValueError("请填写任务名称")
        capture = dict(capture or {})
        extras = capture.pop("_extras", None)
        if extras is not None and len(extras) != len(rows):
            raise ValueError("相似评论与采集结果不匹配")
        added = updated = 0
        copies = Counter()
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            task = db.execute(
                "SELECT id FROM tasks WHERE type=? AND url=? AND selector=?", (kind, url, selector)
            ).fetchone()
            if task:
                ident = task[0]
                db.execute(
                    "UPDATE tasks SET due=?+60*freq WHERE id=?"
                    if refreshing
                    else "UPDATE tasks SET freq=?,due=?,paused=0 WHERE id=?",
                    (time.time(), ident) if refreshing else (freq, time.time() + 60 * freq, ident),
                )
            else:
                ident = db.execute("SELECT COALESCE(MAX(id)+1,0) FROM tasks").fetchone()[0]
                db.execute(
                    "INSERT INTO tasks VALUES(?,?,?,?,?,?,0,?)",
                    (ident, name, kind, url, selector, freq, time.time() + 60 * freq),
                )
            received = {}
            for index, r in enumerate(rows):
                text = r["text"]
                tag = r["key"]
                if tag is None:
                    digest = hashlib.sha256(
                        json.dumps([text, r["at"], r["parent"]]).encode()
                    ).hexdigest()
                    copies[digest] += 1
                    tag = f"hash:{digest}:{copies[digest]}"
                tag = str(tag)
                if kind == "网页" and tag in received:
                    raise ValueError(
                        "网页中的记录标识重复，请选择带唯一 id 或 data-id 的正文元素。"
                    )
                received[tag] = r["parent"] != "0"
                prev = db.execute(
                    "SELECT * FROM comments WHERE src=? AND external=?", (ident, tag)
                ).fetchone()
                e = LABELS.index(r["emotion"]) if r["emotion"] in LABELS else sentiment(text)
                if not prev:
                    inserted = db.execute(
                        """INSERT INTO comments(src,external,text,at,first_seen,likes,parent,topic,emotion)
                       VALUES (?,?,?,?,?,?,?,?,?)""",
                        (ident, tag, text, r["at"], stamp, r["like"], r["parent"], r["topic"], e),
                    )
                    added += 1
                elif (prev["text"], prev["likes"], prev["at"], prev["topic"], prev["emotion"]) != (
                    text,
                    r["like"],
                    r["at"],
                    r["topic"],
                    e,
                ):
                    db.execute(
                        "INSERT INTO history VALUES(?,?,?,?)",
                        (prev["id"], stamp, prev["text"], prev["likes"]),
                    )
                    db.execute(
                        """UPDATE comments SET override=CASE WHEN text=? THEN override ELSE NULL END,
                    text=?,likes=?,at=?,topic=?,emotion=?,parent=? WHERE id=?""",
                        (text, text, r["like"], r["at"], r["topic"], e, r["parent"], prev["id"]),
                    )
                    updated += 1
                if extras is not None:
                    cid = prev["id"] if prev else inserted.lastrowid
                    evidence = extras[index]
                    if evidence:
                        db.execute(
                            "INSERT OR REPLACE INTO similar VALUES(?,?,?)",
                            (cid, 1 + len(evidence), json.dumps(evidence, ensure_ascii=False)),
                        )
                    else:
                        db.execute("DELETE FROM similar WHERE comment_id=?", (cid,))
            msg = f"新增 {added} 条，更新 {updated} 条"
            if kind == "网页" or extras is not None:
                keys = [
                    r["id"]
                    for r in db.execute("SELECT id,external FROM comments WHERE src=?", (ident,))
                    if r["external"] in received
                ]
                info = {
                    "at": stamp,
                    **capture,
                    "ids": keys,
                    "count": len(keys),
                    "replies": sum(received.values()),
                    "added": added,
                    "updated": updated,
                }
                db.execute("INSERT OR REPLACE INTO captures VALUES(?,?)", (ident, json.dumps(info)))
                if kind == "网页":
                    db.execute(
                        "INSERT INTO observations VALUES(?,?,?,?,?,?,?,?,?,?)",
                        (
                            ident,
                            stamp,
                            origin,
                            info.get("total"),
                            len(keys) - info["replies"],
                            info["replies"],
                            added,
                            updated,
                            None,
                            missed,
                        ),
                    )
                msg = f"采集 {len(keys)} 条，" + msg
                if warning := info.get("expansion", {}).get("warning"):
                    msg += "。" + warning
                    if db.execute(
                        "UPDATE tasks SET paused=1 WHERE id=? AND freq>0", (ident,)
                    ).rowcount:
                        msg += "（监控已暂停）"
                if "sample" in info:
                    stats = info["sample"]
                    msg += f"，另合并 {stats['merged']} 条相似评论"
                    if stats.get("limit"):
                        msg += f"，目标 {stats['limit']} 条，去重后可选 {stats['unique']} 组"
                    if stats.get("rootPct") is not None:
                        msg += f"，一级 {stats['selectedRoots']} 条，楼中楼 {stats['selectedReplies']} 条"
            if origin != "手动":
                msg = origin + " · " + msg
            db.execute("INSERT INTO logs VALUES(?,?,?)", (ident, msg, stamp))
        return {"id": ident, "message": msg, "added": added, "updated": updated}

    def load_file(self, path, name="", url="", selector="", sampling=None):
        p = Path(path)
        if p.stat().st_size > 8 * 1024**2:
            raise ValueError("文件不得超过 8 MiB")
        ext = p.suffix.lower()[1:]
        if ext not in ["html", "json", "csv"]:
            raise ValueError("支持 CSV、JSON 和 HTML 文件")
        kind = "B 站评论" if url else "文件导入"
        items = read_payload(p.read_bytes(), ext, selector)
        capture = None
        if sampling is not None:
            pct, fill = strata(sampling)
            items, capture = sample(items, *options(sampling), root_pct=pct, fill=fill)
            kind = "抽样导入"
        return self.ingest(
            items, name or p.stem, url or str(p.resolve()), kind, selector, capture=capture
        )

    def mutate(self, action, ids, value=None):
        with self.connect() as db:
            if action in {"star", "bin", "override"}:
                if value not in range(4 if action == "override" else 2):
                    raise ValueError("无效标记")
                db.executemany(
                    f"UPDATE comments SET {action}=? WHERE id=?", [(value, i) for i in ids]
                )
            elif action == "purge":
                db.executemany("DELETE FROM comments WHERE bin=1 AND id=?", [(i,) for i in ids])
            elif action == "interval":
                if type(value) is not int or value not in INTERVALS:
                    raise ValueError("采集间隔不合法")
                if not db.execute(
                    "UPDATE tasks SET freq=?,due=?,paused=0 WHERE id=? AND type='网页'",
                    (value, time.time() + 60 * value, ids[0]),
                ).rowcount:
                    raise ValueError("请选择在线任务")
            elif action == "pause":
                db.execute(
                    "UPDATE tasks SET paused=?, due=? WHERE id=?", (int(value), time.time(), ids[0])
                )
            elif action == "rename" and value.strip():
                db.execute("UPDATE tasks SET name=? WHERE id=?", (value, ids[0]))
            else:
                raise ValueError("不支持该操作")

    def refresh(self, ident, sampling=None, *, video_fetch=None, scheduled=False, missed=0):
        with self.connect() as db:
            task = db.execute("SELECT * FROM tasks WHERE id=? AND type='网页'", (ident,)).fetchone()
            previous = db.execute("SELECT info FROM captures WHERE task=?", (ident,)).fetchone()
        if not task:
            raise ValueError("请选择网页任务")
        origin = "定时" if scheduled else "手动"
        try:
            old = json.loads(previous[0]) if previous else {}
            thread = old.get("thread")
            settings = old.get("sample", {}) if sampling is None else sampling
            limit, mode = options(settings)
            pct, fill = strata(settings)
            if thread:
                data, info = collect_bili(
                    task["url"],
                    thread,
                    settings,
                    fetch_replies,
                    expand_pool,
                    video_fetch=video_fetch,
                )
            else:
                data = fetch(task["url"], task["selector"])
                info = {}
            scan = info.get("videoPage") or {}
            # A failed page load is not a new observation of a smaller discussion.
            if scan.get("reason") == "等待超时":
                raise ValueError("自动分页超时，保留上批数据。")
            if old.get("videoPage", {}).get("roots"):
                if scan.get("reason") == "需要登录":
                    raise AccessDenied("登录会话已失效，请点击“登录并自动采集”。")
                if scan.get("reason") == "没有更多可见评论" and not scan.get("pages"):
                    raise ValueError("未读到新分页，保留上批数据。")
            warning = info.get("expansion", {}).get("warning")
            try:
                data, details = sample(data, limit, mode, root_pct=pct, fill=fill)
            except ValueError as exc:
                if warning:
                    raise AccessDenied(warning + str(exc)) from exc
                raise
            if scan.get("reason") == "连续等待未加载新评论" and sampling is None:
                stats = details["sample"]
                last = old.get("sample", {})
                if stats.get("selectedRoots", 0) < last.get("selectedRoots", 0):
                    if warning:
                        raise AccessDenied(warning + "一级评论少于上批，已保留上批数据。")
                    raise ValueError("自动翻页中断，一级评论少于上批，已保留上批数据。")
            if thread:
                details["sample"].update(
                    {k: settings.get(k) for k in ("expand", "widen", "supplement")}
                )
            info.update(details)
            return self.ingest(
                data,
                task["name"],
                task["url"],
                "网页",
                task["selector"],
                task["freq"],
                capture=info,
                origin=origin,
                missed=missed,
                refreshing=True,
            )
        except Exception as exc:
            stop = isinstance(exc, AccessDenied) and bool(task["freq"])
            error = str(exc)[:180] + ("（监控已暂停）" if stop else "")
            with self.connect() as db:
                db.execute(
                    "UPDATE tasks SET due=?,paused=max(paused,?) WHERE id=?",
                    (time.time() + max(task["freq"] * 60, 1800), int(stop), ident),
                )
                db.execute(
                    "INSERT INTO observations(task,at,origin,error,missed) VALUES(?,?,?,?,?)",
                    (ident, now(), origin, error, missed),
                )
                db.execute("INSERT INTO logs VALUES(?,?,?)", (ident, "采集失败：" + error, now()))
            raise

    def run_due(self, video_fetch=None):
        runs = 0
        for ident in self.due():
            # A second desktop window may point to the same SQLite database.
            with self.connect() as db:
                db.execute("BEGIN IMMEDIATE")
                clock = time.time()
                task = db.execute(
                    "SELECT freq,due FROM tasks WHERE id=? AND freq>0 AND paused=0 AND due<=?",
                    (ident, clock),
                ).fetchone()
                if not task:
                    continue
                missed = int((clock - task["due"]) // (task["freq"] * 60))
                db.execute("UPDATE tasks SET due=? WHERE id=?", (clock + task["freq"] * 60, ident))
            runs += 1
            try:
                self.refresh(ident, scheduled=True, missed=missed, video_fetch=video_fetch)
            except Exception:
                continue  # failure logged by refresh, keep processing other due tasks
        return runs

    def due(self):
        with self.connect() as db:
            return [
                r[0]
                for r in db.execute(
                    "SELECT id FROM tasks WHERE type='网页' AND freq>0 AND paused=0 AND due<=?",
                    (time.time(),),
                )
            ]

    def save(self, key, value):
        with self.connect() as db:
            db.execute(
                "INSERT OR REPLACE INTO state VALUES(?,?)",
                (key, json.dumps(value, ensure_ascii=False)),
            )

    @staticmethod
    def batch_revision(db):
        return db.execute("SELECT coalesce(max(rowid),0) FROM observations").fetchone()[0]

    def revision(self):
        with self.connect() as db:
            return self.batch_revision(db)

    def snapshot(self):
        with self.connect() as db:
            db.execute("BEGIN")
            revision = self.batch_revision(db)
            tasks = [dict(t) for t in db.execute("SELECT * FROM tasks ORDER BY id")]
            captures = {
                r[0]: json.loads(r[1]) for r in db.execute("SELECT task,info FROM captures")
            }
            for task in tasks:
                task["capture"] = captures.get(task["id"])
                task["status"] = (
                    ("已暂停" if task["paused"] else "监控中") if task["freq"] else "已完成"
                )
                task["minutes"] = task["freq"]
                task["freq"] = f"每 {task['freq']} 分钟" if task["freq"] else "单次"
            logs = [dict(r) for r in db.execute("SELECT * FROM logs ORDER BY rowid DESC LIMIT 100")]
            observations = [
                dict(r)
                for r in db.execute("SELECT * FROM observations ORDER BY rowid DESC LIMIT 100")
            ]
            copies = dict(db.execute("SELECT comment_id,copies FROM similar"))
            records = db.execute("""SELECT id,src,text,at,first_seen,likes AS 'like',topic,parent,
                   external, coalesce(override,emotion) AS e,star,bin FROM comments ORDER BY id""").fetchall()
            state = {r[0]: json.loads(r[1]) for r in db.execute("SELECT * FROM state")}
        rows = []
        for record in records:
            r = dict(record)
            r["copies"] = copies.get(r["id"], 1)
            r["weight"] = weight(r["copies"])
            r["tokens"] = list(terms(r["text"]))
            r["cloudTerms"] = dict(cloud_terms(r["text"])) if not r["bin"] else {}
            r["reply"] = r["parent"] != "0"
            rows.append(r)
        labels = analyze([r for r in rows if not r["bin"]], set(state.get("cloudIgnore", [])))
        for r in rows:
            r.setdefault("t", len(labels))
        ref = datetime.now(CST).date()
        dates = [datetime.fromisoformat(r["at"]).date() for r in rows if r["at"] and not r["bin"]]
        ref = max(dates, default=ref)
        for r in rows:
            dt = datetime.fromisoformat(r["at"] or r["first_seen"])
            r.update(
                d=(dt.date() - ref).days if r["at"] else None,
                h=dt.hour,
                stamp=dt.strftime("%Y-%m-%d %H:%M") if r["at"] else "时间未知",
            )
        return {
            "name": tasks[0]["name"] if len(tasks) == 1 else self.folder.name,
            "path": str(self.folder),
            "tasks": tasks,
            "db": rows,
            "logs": logs,
            "observations": observations,
            "revision": revision,
            "labels": labels,
            "date": ref.isoformat(),
            "cloudIgnore": state.get("cloudIgnore", []),
            "reports": state.get("reports", []),
            "charts": state.get("charts", []),
        }

    def similar(self, ident):
        with self.connect() as db:
            row = db.execute("SELECT evidence FROM similar WHERE comment_id=?", (ident,)).fetchone()
            return json.loads(row[0]) if row else []

    def versions(self, ident):
        with self.connect() as db:
            return [
                dict(r)
                for r in db.execute(
                    "SELECT * FROM history WHERE id=? ORDER BY rowid DESC LIMIT 30", (ident,)
                )
            ]
