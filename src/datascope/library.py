"""One self-contained SQLite database per user-created task."""

import re
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from .projects import TRASH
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

    def destination(self, group):
        if group == "":
            return self.root
        if (
            not isinstance(group, str)
            or not group
            or group != safe_name(group)
            or group != group.strip()
        ):
            raise ValueError("请使用 1 至 42 个字符的有效分组名称，不能包含路径或保留名称。")
        folder = self.root / group
        if (
            folder.is_symlink()
            or folder.is_junction()
            or folder.resolve().parent != self.root
            or (folder.exists() and not folder.is_dir())
            or (folder / "data.sqlite3").exists()
            or (folder / TRASH).exists()
        ):
            raise ValueError("分组目录不可用或已是独立工作区，请更换名称。")
        return folder

    @staticmethod
    def directories(parent):
        for child in parent.iterdir():
            if (
                not child.name.startswith(".")
                and not child.is_symlink()
                and not child.is_junction()
                and child.is_dir()
            ):
                yield child

    def folders(self):
        # One optional subject level. Never descend inside a workspace.
        for top in self.directories(self.root):
            if (top / "data.sqlite3").exists() or (top / TRASH).exists():
                yield top, ""
            else:
                try:
                    for child in self.directories(top):
                        yield child, top.name
                except OSError:
                    continue

    def list(self):
        if not self.root.is_dir():
            return []
        result = []
        for folder, group in self.folders():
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
                        {
                            **item,
                            "folder": folder.relative_to(self.root).as_posix(),
                            "group": group,
                            "count": total,
                            "date": changed or "",
                        }
                    )
            except (sqlite3.Error, OSError):
                continue
        return sorted(result, key=lambda item: item["date"], reverse=True)

    def resolve(self, folder):
        if not any(item["folder"] == folder for item in self.list()):
            raise ValueError("工作区不存在或已移动，请重新选择。")
        return self.root / folder

    def write_task(
        self, name, kind, url, selector, write, *, group="", force_new=False, active=None
    ):
        parent = self.destination(group)
        self.root.mkdir(parents=True, exist_ok=True)
        if not force_new:
            matches = [
                self.root / entry["folder"]
                for entry in self.list()
                if (self.root / entry["folder"]).parent == parent
                and (entry["name"], entry["type"], entry["url"], entry["selector"])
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
            parent.mkdir(exist_ok=True)
            for i in range(1, 10001):
                folder = parent / (base if i == 1 else f"{base} ({i})")
                try:
                    folder.mkdir()
                except FileExistsError:
                    continue
                staging.backup(folder)
                return Store(folder), result
        raise ValueError("同名工作区过多，请更换任务名称。")
