"""One self-contained SQLite database per user-created task."""

import re
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from .store import Store


def safe_name(name):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")[:42].strip(" .") or "新任务"
    if name.upper().split(".", 1)[0] in {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"{prefix}{i}" for prefix in ("COM", "LPT") for i in range(10)),
    }:
        name = "_" + name
    return name


class TaskLibrary:
    def __init__(self, root):
        self.root = Path(root).resolve()

    def list(self):
        if not self.root.is_dir():
            return []
        result = []
        for folder in self.root.iterdir():
            if folder.name.startswith(".") or folder.is_symlink() or folder.is_junction():
                continue
            path = folder / "data.sqlite3"
            if not path.is_file() or path.is_symlink():
                continue
            try:
                with closing(
                    sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=0.5)
                ) as db:
                    db.row_factory = sqlite3.Row
                    tasks = db.execute(
                        "SELECT name,type,url,selector FROM tasks ORDER BY id"
                    ).fetchall()
                    if not tasks:
                        continue
                    total = db.execute("SELECT COUNT(*) FROM comments WHERE bin=0").fetchone()[0]
                    changed = db.execute("SELECT MAX(date) FROM logs").fetchone()[0]
                    item = dict(tasks[0])
                    if len(tasks) > 1:
                        item.update(
                            name=f"{folder.name} · {len(tasks)} 个历史任务", type="旧工作区"
                        )
                    result.append(
                        {**item, "folder": folder.name, "count": total, "date": changed or ""}
                    )
            except (sqlite3.Error, OSError):
                continue
        return sorted(result, key=lambda item: item["date"], reverse=True)

    def resolve(self, folder):
        if not any(item["folder"] == folder for item in self.list()):
            raise ValueError("工作区不存在或已移动，请重新选择。")
        return self.root / folder

    def write_task(self, name, kind, url, selector, write, *, force_new=False, active=None):
        self.root.mkdir(parents=True, exist_ok=True)
        if not force_new:
            matches = [
                self.root / entry["folder"]
                for entry in self.list()
                if (entry["name"], entry["type"], entry["url"], entry["selector"])
                == (name, kind, url, selector)
            ]
            if active in matches or len(matches) == 1:
                workspace = Store(active if active in matches else matches[0])
                return workspace, write(workspace)
        # Validate and import before publishing any task folder in the library.
        with TemporaryDirectory(dir=self.root, prefix=".pending-") as tmp:
            staging = Store(tmp)
            result = write(staging)
            base = safe_name(name)
            for i in range(1, 10001):
                folder = self.root / (base if i == 1 else f"{base} ({i})")
                try:
                    folder.mkdir()
                except FileExistsError:
                    continue
                staging.backup(folder)
                return Store(folder), result
        raise ValueError("同名工作区过多，请更换任务名称。")
