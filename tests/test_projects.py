"""Project management with disposable workspaces only."""

import json
import sqlite3
from pathlib import Path

import pytest

from datascope.projects import TRASH, record_export
from datascope.service import Service
from datascope.store import Store


def setup(tmp_path, monkeypatch):
    service = Service(tmp_path / "app")
    monkeypatch.setattr("datascope.service.fetch", lambda *_: [{"id": 1, "text": "测试内容"}])
    service.call(
        "web",
        dict(name="同名", url="https://example.org/", selector="article", freq=360, group="甲"),
    )
    service.call("save", dict(key="charts", value=[{"name": "柱状图"}]))
    service.call("save", dict(key="reports", value=[{"name": "报告"}]))
    return service


def info(s):
    return s.call("projectInfo", dict(folder="甲/同名"))


def test_project_recycle_restart_missing_files_and_restore(tmp_path, monkeypatch):
    s = setup(tmp_path, monkeypatch)
    old = s.store
    folder = old.folder
    for name in ("图表.html", "月报.pdf", "原评.csv", "词云.png", "数据.json", "报告.md"):
        file = folder / name
        file.write_bytes(b"test")
        assert record_export(old, file)
    for name in (".client", "子目录"):
        (folder / name).mkdir()
        (folder / name / "保留.png").write_bytes(b"test")
    external = tmp_path / "project.html"
    external.write_bytes(b"keep")
    assert not record_export(old, external)
    (folder / "旧截图.png").write_bytes(b"old")
    (folder / "其他.png").write_bytes(b"user")
    (folder / "月报.pdf").write_bytes(b"changed")
    p = info(s)
    assert p["monitor"] and p["comments"] == p["charts"] == p["reports"] == 1
    assert len(p["linked"]) == 5
    assert set(p["optional"]) == {"旧截图.png", "其他.png", "月报.pdf"}
    s.call("removeProject", dict(ticket=p["ticket"], files=["旧截图.png"]))
    assert not s.library.list() and not old.path.exists()
    assert not s.store.snapshot()["db"]
    assert all(not (folder / name).exists() for name in p["linked"] + ["旧截图.png"])
    with pytest.raises(sqlite3.OperationalError):
        old.snapshot()
    with pytest.raises(ValueError):
        Store(folder)
    s = Service(s.base)
    assert not s.call("tick", {}) and s.store.folder != folder
    [entry] = s.call("projectTrash", {})
    assert len(entry["files"]) == 6 and entry["folder"] == "甲/同名"
    clash = folder / "旧截图.png"
    clash.write_bytes(b"collision")
    with pytest.raises(ValueError, match="同名"):
        s.call("restoreProject", entry)
    assert clash.read_bytes() == b"collision" and not old.path.exists()
    clash.unlink()
    s.call("restoreProject", entry)
    assert not s.call("projectTrash", {})
    s.call("switchTask", entry)
    state = s.store.snapshot()
    assert state["tasks"][0]["paused"] and state["tasks"][0]["minutes"] == 360
    assert len(state["charts"]) == len(state["reports"]) == len(state["db"]) == 1
    assert clash.read_bytes() == b"old" and (folder / "图表.html").read_bytes() == b"test"
    s.call("removeProject", info(s))
    [entry] = s.call("projectTrash", {})
    s.call("purgeProject", entry)
    assert not (folder / TRASH).exists() and not s.call("projectTrash", {})
    assert all(not (folder / name).exists() for name in p["linked"])
    assert (folder / "月报.pdf").read_bytes() == b"changed"
    assert (folder / "其他.png").read_bytes() == b"user" and external.read_bytes() == b"keep"
    assert (folder / ".client" / "保留.png").exists() and (folder / "子目录" / "保留.png").exists()


def test_project_isolation_and_import_source(tmp_path, monkeypatch):
    s = setup(tmp_path, monkeypatch)
    src = tmp_path / "source.csv"
    src.write_text("id,text\n1,keep", encoding="utf8")
    s.call("import", dict(name="同名", group="甲", path=str(src), forceNew=True))
    current = s.store
    s.call("removeProject", info(s))
    assert s.store is current and s.store.path.exists()
    [other] = s.library.list()
    assert other["folder"] == "甲/同名 (2)"
    [entry] = s.call("projectTrash", {})
    s.call("purgeProject", entry)
    assert s.store.path.exists() and src.exists()
    assert not (s.library.root / "甲" / "同名").exists()
    with pytest.raises(ValueError):
        s.call("purgeProject", entry)


def test_changed_project_and_out_of_bounds_fail_closed(tmp_path, monkeypatch):
    s = setup(tmp_path, monkeypatch)
    old = s.store
    for folder in ("../甲/同名", "甲", "", str(old.folder)):
        with pytest.raises(ValueError):
            s.call("projectInfo", dict(folder=folder))
    p = info(s)
    old.save("reports", [])
    with pytest.raises(ValueError, match="变化"):
        s.call("removeProject", p)
    with pytest.raises(ValueError, match="确认"):
        s.call("removeProject", p)
    with pytest.raises(ValueError, match="附属文件"):
        s.call("removeProject", dict(ticket=info(s)["ticket"], files=["../test.png"]))
    assert s.store is old and Service(s.base).store.path == old.path
    s.call("removeProject", info(s))
    [entry] = s.call("projectTrash", {})
    receipt = old.folder / TRASH / "receipt.meta"
    record = json.loads(receipt.read_text(encoding="utf8"))
    record["files"] = ["../other.png"]
    receipt.write_text(json.dumps(record), encoding="utf8")
    with pytest.raises(ValueError):
        s.call("purgeProject", entry)
    assert (old.folder / TRASH / "project.db").is_file()


def test_locked_database_rolls_back_exports(tmp_path, monkeypatch):
    s = setup(tmp_path, monkeypatch)
    old = s.store
    chart = old.folder / "图表.html"
    chart.write_bytes(b"chart")
    record_export(old, chart)
    move = Path.rename

    def locked(self, target):
        if self == old.path:
            raise PermissionError("busy")
        return move(self, target)

    monkeypatch.setattr(Path, "rename", locked)
    with pytest.raises(PermissionError):
        s.call("removeProject", info(s))
    assert s.store is old and old.path.exists()
    assert chart.read_bytes() == b"chart" and not (old.folder / TRASH).exists()
    assert Service(s.base).store.path == old.path


def setup_pair(tmp_path, monkeypatch):
    s = setup(tmp_path, monkeypatch)
    one = s.store
    chart = one.folder / "图表.html"
    chart.write_bytes(b"chart")
    assert record_export(one, chart)
    s.call("web", dict(name="同名", url="https://example.org/2", group="乙", selector="article"))
    return s, one, s.store


def batch(s):
    return s.call("projectInfo", dict(folders=["甲/同名", "乙/同名"]))


def test_batch_recycle_revalidate_and_restore(tmp_path, monkeypatch):
    s, one, two = setup_pair(tmp_path, monkeypatch)
    for folders in ([], ["甲/同名"] * 2, ["甲/同名", "../错误"]):
        with pytest.raises(ValueError):
            s.call("projectInfo", dict(folders=folders))
    p = batch(s)
    two.save("reports", [])
    with pytest.raises(ValueError, match="变化"):
        s.call("removeProject", p)
    assert one.path.exists() and two.path.exists()
    optional = two.folder / "保留.png"
    optional.write_bytes(b"keep")
    s.call("removeProject", batch(s))
    assert not s.library.list() and optional.exists()
    entries = s.call("projectTrash", {})
    assert len(entries) == 2
    for entry in entries:
        s.call("restoreProject", entry)
    assert one.path.exists() and two.path.exists()
    assert (one.folder / "图表.html").read_bytes() == b"chart"
    assert not info(s)["monitor"]


def test_move_rename_and_profile(tmp_path, monkeypatch):
    s, one, two = setup_pair(tmp_path, monkeypatch)
    profile = two.folder / ".client"
    profile.mkdir()
    (profile / "settings").write_text("keep")
    source = two.folder / "input.csv"
    source.write_text("original")
    with two.connect() as db:
        db.execute("UPDATE tasks SET url=?", (str(source),))
    for changes in ({"name": " "}, {"name": "a" * 121}, {"group": "../escape"}):
        with pytest.raises(ValueError):
            s.call("editProjects", dict(ticket=info(s)["ticket"], **changes))
    p = batch(s)
    assert s.call("editProjects", dict(ticket=p["ticket"], group="新组")) == 2
    assert (profile / "settings").read_text() == "keep"
    assert not one.path.exists() and not two.path.exists()
    assert (s.library.root / "新组/同名/图表.html").read_bytes() == b"chart"
    assert s.store.folder == s.library.root / "新组/同名 (2)"
    assert s.store.snapshot()["tasks"][0]["url"] == str(s.store.folder / source.name)
    p = s.call("projectInfo", dict(folder="新组/同名 (2)"))
    s.call("editProjects", dict(ticket=p["ticket"], name=" 新标题 ", group=""))
    reopened = Service(s.base)
    assert reopened.store.folder == s.library.root / "同名 (2)"
    assert reopened.store.snapshot()["name"] == "新标题"
    assert (reopened.store.folder / source.name).read_text() == "original"
    assert s.call("projectInfo", dict(folder="新组/同名"))["monitor"]


@pytest.mark.parametrize("operation", ["removeProject", "editProjects"])
def test_batch_lock_rollback(tmp_path, monkeypatch, operation):
    s, one, two = setup_pair(tmp_path, monkeypatch)
    move = Path.rename

    def locked(self, target):
        if self in (two.folder, two.path):
            raise PermissionError("busy")
        return move(self, target)

    monkeypatch.setattr(Path, "rename", locked)
    with pytest.raises(PermissionError):
        s.call(operation, dict(ticket=batch(s)["ticket"], group="新建"))
    assert not (s.library.root / "新建").exists()
    assert s.store is two and Service(s.base).store.path == two.path
    assert info(s)["monitor"] and info(s)["linked"] == ["图表.html"]
    assert not s.call("projectTrash", {})


def test_failed_preference_write_reverts_edit(tmp_path, monkeypatch):
    s = setup(tmp_path, monkeypatch)
    old = s.store
    (old.folder / ".client").mkdir()

    def busy():
        raise PermissionError("busy")

    monkeypatch.setattr(s, "preferences", busy)
    with pytest.raises(PermissionError):
        s.call("editProjects", dict(ticket=info(s)["ticket"], name="新名", group="新分组"))
    assert s.store is old and info(s)["name"] == "同名"
    assert Service(s.base).store.path == old.path
    assert not (s.library.root / "新分组").exists()
