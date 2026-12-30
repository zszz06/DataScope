"""Reversible project operations confined to individual task folders."""

import hashlib
import json
import os
import sqlite3
import uuid
from contextlib import closing
from pathlib import Path

from .sources import now

TRASH = ".datascope-trash"
DATABASE = "data.sqlite3"
EXPORTS = {".csv", ".json", ".md", ".html", ".pdf", ".png", ".jpg", ".jpeg", ".svg", ".webp"}


def regular(path):
    return path.is_file() and not path.is_symlink() and path.stat().st_nlink == 1


def fingerprint(path):
    info = path.stat()
    return [info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns]


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def record_export(store, path):
    """Only client-created files saved immediately inside this project are owned."""
    path = Path(path)
    if (
        not store
        or path.parent != store.folder
        or path.suffix.lower() not in EXPORTS
        or not regular(path)
    ):
        return False
    checksum = digest(path)
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT value FROM state WHERE key='exports'").fetchone()
        files = json.loads(row[0]) if row else {}
        files[path.name] = checksum
        db.execute("INSERT OR REPLACE INTO state VALUES ('exports',?)", (json.dumps(files),))
    return True


def inspect_project(folder):
    path = folder / DATABASE
    if not regular(path) or os.path.lexists(folder / TRASH):
        raise ValueError("项目不可用或已有回收记录。")
    if any(os.path.lexists(str(path) + suffix) for suffix in ("-journal", "-shm", "-wal")):
        raise ValueError("数据库正在使用或等待恢复，请稍后再试。")
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        tasks = db.execute("SELECT name, url, freq, paused FROM tasks").fetchall()
        if len(tasks) != 1:
            raise ValueError("仅支持管理独立项目，旧版多任务工作区请先备份并分别导入。")
        name, url, freq, paused = tasks[0]
        state = {
            k: json.loads(v)
            for k, v in db.execute(
                "SELECT key,value FROM state WHERE key IN ('reports','charts','exports')"
            )
        }
        counts = {
            table: db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            for table in ("comments", "history", "observations")
        }
    # Legacy screenshots can be opted in explicitly. Never infer ownership from a suffix.
    linked, optional = {}, {}
    for file in folder.iterdir():
        if (
            file.name.startswith(".")
            or file.suffix.lower() not in EXPORTS
            or not regular(file)
            or file == Path(url)
        ):
            continue
        saved = state.get("exports", {}).get(file.name)
        if saved and saved == digest(file):
            linked[file.name] = fingerprint(file)
        elif file.suffix.lower() in {".png", ".jpg", ".jpeg", ".svg", ".webp", ".html", ".pdf"}:
            optional[file.name] = fingerprint(file)
    return dict(
        path=str(folder),
        name=name,
        monitor=bool(freq and not paused),
        **counts,
        charts=len(state.get("charts", [])),
        reports=len(state.get("reports", [])),
        linked=linked,
        optional=optional,
        identity=fingerprint(path),
    )


def transfer(pairs):
    """Roll back partial moves on a sharing violation or destination collision."""
    moved = []
    try:
        for source, target in pairs:
            if os.path.lexists(target) or not regular(source):
                raise ValueError("文件已变化或目标位置有同名文件，操作已取消。")
            source.rename(target)
            moved.append((source, target))
    except Exception:
        for source, target in reversed(moved):
            if not os.path.lexists(source):
                target.rename(source)
        raise


def recycle(folder, details, selected):
    if not isinstance(selected, list) or any(name not in details["optional"] for name in selected):
        raise ValueError("请重新选择附属文件。")
    files = sorted(set(details["linked"]).union(selected))
    trash = folder / TRASH
    trash.mkdir()
    record = trash / "receipt.meta"
    try:
        record.write_text(
            json.dumps(
                dict(
                    id=uuid.uuid4().hex,
                    name=details["name"],
                    at=now(),
                    files=files,
                    comments=details["comments"],
                    charts=details["charts"],
                    reports=details["reports"],
                ),
                ensure_ascii=False,
            ),
            encoding="utf8",
        )
        pairs = [(folder / name, trash / name) for name in files]
        transfer([*pairs, (folder / DATABASE, trash / "project.db")])
    except Exception:
        record.unlink(missing_ok=True)
        trash.rmdir()
        raise


def archived(folder):
    trash = folder / TRASH
    if not trash.is_dir() or trash.is_symlink() or trash.is_junction():
        return None
    record = trash / "receipt.meta"
    if not regular(record) or not regular(trash / "project.db"):
        return None
    data = json.loads(record.read_text(encoding="utf8"))
    files = data["files"]
    if not isinstance(files, list) or not all(
        isinstance(n, str)
        and n == Path(n).name
        and not n.startswith(".")
        and ":" not in n
        and n != "receipt.meta"
        and Path(n).suffix.lower() in EXPORTS
        for n in files
    ):
        raise ValueError("回收记录异常，未操作任何文件。")
    return data


def trash_list(library):
    if not library.root.is_dir():
        return []
    rows = []
    for folder, _ in library.folders():
        try:
            if item := archived(folder):
                rows.append(dict(item, folder=folder.relative_to(library.root).as_posix()))
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return sorted(rows, key=lambda row: row["at"], reverse=True)


def recover_or_purge(library, ident, *, purge):
    # Resolve by enumerating the current library. Never accept a path from the dialog.
    for folder, _ in library.folders():
        item = archived(folder)
        if not item or not ident or item["id"] != ident:
            continue
        trash = folder / TRASH
        record = trash / "receipt.meta"
        db_file = trash / "project.db"
        files = [trash / name for name in item["files"]]
        expected = [*files, record, db_file]
        if set(trash.iterdir()) != set(expected) or not all(regular(p) for p in expected):
            raise ValueError("回收文件发生变化，请先核对项目目录。")
        if purge:
            for path in files:
                path.unlink()
            db_file.unlink()
        else:
            # Restoring data must not silently restart old network jobs.
            with closing(sqlite3.connect(db_file.as_uri() + "?mode=rw", uri=True)) as db, db:
                db.execute("UPDATE tasks SET paused=1 WHERE freq>0")
            transfer(
                [*((file, folder / file.name) for file in files), (db_file, folder / DATABASE)]
            )
        record.unlink()
        trash.rmdir()
        if purge:
            try:
                folder.rmdir()  # Only remove the folder if completely empty.
            except OSError:
                pass
        return True
    raise ValueError("回收记录不存在或已变更。")
