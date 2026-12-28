import json
import random
from pathlib import Path

import pytest

from datascope.bilibili import supplement_roots, widen_roots
from datascope.sampling import allocation, sample
from datascope.service import Service
from datascope.sources import read_payload

BASE = [{"id": str(i), "text": f"一级评论{i}", "parent": "0"} for i in range(1, 4)]
CHILDREN = [{"id": str(i + 4), "text": f"楼中楼{i}", "parent": "1"} for i in range(118)]


@pytest.mark.parametrize(
    ("size", "share", "fill", "expected"),
    [
        (50, 50, False, (3, 3)),
        (50, 50, True, (3, 47)),
        (50, 100, True, (3, 0)),
        (50, 0, True, (0, 50)),
        (10, 30, False, (3, 7)),
        (5, 50, False, (3, 2)),
        (500, 70, True, (3, 118)),
    ],
)
def test_quotas(size, share, fill, expected):
    rows, meta = sample(BASE + CHILDREN, size, root_pct=share, fill=fill, rng=random.Random(90))
    n = sum(r["parent"] == "0" for r in rows)
    assert (n, len(rows) - n) == expected
    assert meta["sample"]["selectedRoots"] == n
    assert len({r["id"] for r in rows}) == len(rows)


def test_limits_and_duplicates():
    assert allocation(100, 60, 99, 6) == (9, 6)
    with pytest.raises(ValueError, match="无法按比例"):
        sample(CHILDREN, 50, root_pct=50)
    with pytest.raises(ValueError):
        sample(BASE, root_pct=101)
    copy = dict(BASE[0], id="500", parent="2")
    selected, meta = sample([*BASE, *CHILDREN, copy], 10, root_pct=30)
    assert len(selected) == 10 and meta["sample"]["merged"] == 1
    selected, _ = sample([*BASE, copy], 1, root_pct=0)
    assert selected[0]["id"] == "500"


def test_extra_pages(monkeypatch):
    calls = []

    def fetch(url, endpoint, params):
        order, pn = params["sort"], params["pn"]
        calls.append((order, pn))
        ids = {(0, 1): [1, 4], (0, 2): [5], (1, 1): [1, 2]}.get((order, pn), [])
        return {
            "code": 0,
            "data": {
                "page": {"num": pn, "size": 2, "count": 12},
                "replies": [
                    {"oid": 7, "type": 11, "rpid": v, "content": {"message": f"原文{v}"}}
                    for v in ids
                ],
            },
        }

    monkeypatch.setattr("datascope.bilibili._request", fetch)
    monkeypatch.setattr("datascope.bilibili.time.sleep", lambda *_: None)
    rows, info = widen_roots("url", {"oid": "7", "type": 11}, BASE)
    assert {r["id"] for r in rows} == {"1", "2", "3", "4", "5"}
    assert (0, 2) in calls and info["online"] == 5 and len(calls) <= 9


def test_offline_extra_and_nested(tmp_path):
    data = [
        {"id": 1, "text": "原有"},
        {"id": 41, "text": "额外", "replies": [{"id": 77, "text": "内嵌回复"}]},
    ]
    f = tmp_path / "同一动态.json"
    f.write_text(json.dumps(data), encoding="utf8")
    rows, n = supplement_roots(BASE, str(f), {"oid": "7"})
    assert n == 1 and rows[-1]["id"] == "41"
    assert read_payload(f.read_bytes(), "json")[-1]["parent"] == 41
    f.write_text(json.dumps([dict(data[0], oid="8")]), encoding="utf8")
    with pytest.raises(ValueError, match="不匹配"):
        supplement_roots(BASE, str(f), {"oid": "7"})


def test_recheck_layered_preview(tmp_path, monkeypatch):
    for mod in ["store", "service"]:
        monkeypatch.setattr(f"datascope.{mod}.fetch_replies", lambda *_: (BASE + CHILDREN, 500))
    s = Service(tmp_path)
    args = dict(
        name="a",
        url="https://www.bilibili.com/opus/1234",
        thread={"oid": "456", "type": 11},
        sampling=dict(rootPct=30, limit=10),
    )
    pre = s.call("web", dict(args, preview=True))
    assert s.library.list() == []
    with pytest.raises(ValueError, match="过期"):
        s.call("web", dict(args, ticket=pre["ticket"], sampling=dict(limit=10, rootPct=60)))
    s.call("web", dict(args, ticket=pre["ticket"]))
    reboot = Service(tmp_path)
    reboot.call("refresh", {"id": 0})
    capture = reboot.store.snapshot()["tasks"][0]["capture"]
    assert (capture["count"], capture["replies"]) == (10, 7)


def test_task_folders_isolation_and_reuse(tmp_path):
    root = tmp_path / "统一 根目录"
    root.mkdir()
    s = Service(tmp_path / "client")
    s.call("workspace", {"mode": "root", "path": root})
    f = tmp_path / "file.csv"
    f.write_text("id,text\n1,first", encoding="utf8")
    args = dict(path=str(f), name="a:/b")
    assert s.call("import", args)["added"] == 1
    first = s.store.folder
    assert first.parent == root and ":" not in first.name
    s.call("save", {"key": "reports", "value": [{"name": "first"}]})
    assert s.call("import", args)["added"] == 0
    assert s.store.folder == first
    s.call("import", dict(args, forceNew=True))
    second = s.store.folder
    assert second != first and second.parent == root and s.store.snapshot()["reports"] == []
    s.call("import", args)
    assert s.store.folder == second
    s.call("switchTask", {"folder": first.name})
    assert len(s.call("get", {})["library"]) == 2
    assert Service(tmp_path / "client").store.snapshot()["reports"] == [{"name": "first"}]
    with pytest.raises(ValueError):
        s.call("switchTask", {"folder": "../outside"})
    f.write_text("other\nno", encoding="utf8")
    with pytest.raises(ValueError):
        s.call("import", dict(args, name="bad"))
    assert s.store.folder == first and len(list(Path(root).iterdir())) == 2


def test_task_groups(tmp_path):
    s = Service(tmp_path / "app")
    f = tmp_path / "sample.csv"
    f.write_text("id,text\n1,first", encoding="utf8")
    args = dict(path=str(f), name="采样", group="主题甲")
    root = s.library.root
    for group in ["主题甲", "主题乙", ""]:
        assert s.call("import", dict(args, group=group))["added"] == 1
        assert s.store.folder == root / group / "采样"
    assert s.call("import", args)["added"] == 0
    assert s.store.folder == root / "主题甲" / "采样"
    s.call("import", dict(args, forceNew=True))
    assert s.store.folder.name == "采样 (2)"
    s.call("switchTask", {"folder": "主题乙/采样"})
    app = Service(tmp_path / "app")
    entries = app.call("get", {})["library"]
    assert len(entries) == 4
    assert [e["group"] for e in entries if e["active"]] == ["主题乙"]
    for group in ["采样", "../bad", "x/y", "C:bad", "CON", ".client", "x.", "..", "a" * 43]:
        with pytest.raises(ValueError, match="分组"):
            app.call("import", dict(args, group=group))
    assert app.store.folder == root / "主题乙" / "采样"
    with pytest.raises(ValueError):
        app.call("switchTask", {"folder": "主题甲/../主题乙/采样"})
    assert len(app.library.list()) == 4


def test_group_preview_does_not_create_folder(tmp_path, monkeypatch):
    monkeypatch.setattr("datascope.service.fetch", lambda *_: BASE)
    s = Service(tmp_path)
    args = dict(name="主页", selector=".comment", url="https://example.org/", freq=0, group="测试")
    preview = s.call("web", dict(args, preview=True))
    assert not (s.library.root / "测试").exists()
    s.call("web", dict(args, ticket=preview["ticket"], group="目标"))
    assert s.store.folder == s.library.root / "目标" / "主页"
    assert not (s.library.root / "测试").exists()
