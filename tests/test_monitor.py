"""Scheduled collection, root visibility and session boundaries. No external network."""

import pytest

from datascope import bilibili as api
from datascope.service import Service

BV = "BV1AbcDef123"
URL = api.VIDEO + BV
THREAD = dict(type=1, oid="42", bvid=BV, title="示例")


def roots(start, stop):
    return [dict(id=str(i), parent="0", text=f"第{i}个观点", like=i) for i in range(start, stop)]


def setup_video(tmp_path, monkeypatch, rows, freq=30, **settings):
    svc = Service(tmp_path)
    monkeypatch.setattr("datascope.service.video_thread", lambda url: THREAD)
    monkeypatch.setattr("datascope.service.fetch_replies", lambda *_: (rows, 666))
    monkeypatch.setattr("datascope.store.fetch_replies", lambda *_: (rows, 666))
    svc.call("web", dict(url=BV, freq=freq, sampling=settings))
    return svc


def test_video_page_quota_and_guest_scope(tmp_path, monkeypatch):
    base = roots(1, 5) + [dict(id=str(i), parent="1", text=f"回复{i}") for i in range(101, 126)]
    s = setup_video(tmp_path, monkeypatch, base, limit=100, rootPct=70, fill=True)
    db = s.store
    assert db.video_source(0) == (THREAD, 70)
    assert db.snapshot()["tasks"][0]["capture"]["sample"]["selectedRoots"] == 4
    page = roots(1, 81) + [dict(id=str(i), parent="1", text=f"回复{i}") for i in range(120, 136)]
    db.refresh(0, page_rows=page)
    cap = db.snapshot()["tasks"][0]["capture"]
    assert cap["videoPage"] == dict(roots=76, replies=10)
    assert (cap["count"], cap["replies"]) == (100, 30)
    assert cap["sample"]["raw"] == 115
    db.refresh(0)
    snap = db.snapshot()
    cap = snap["tasks"][0]["capture"]
    assert "videoPage" not in cap and cap["count"] == 29 and len(snap["db"]) >= 100
    assert snap["observations"][1]["origin"] == "网页补充"


def test_multiple_pages_no_count_and_nested_strings(monkeypatch):
    monkeypatch.setattr(api.time, "sleep", lambda _: None)

    def fetch(url, endpoint, p):
        idx = p["pn"]
        ids = range(20 * (idx - 1) + 1, 20 * idx + 1) if p["sort"] == 0 and idx <= 4 else []
        return dict(
            code=0,
            data=dict(
                page=dict(size=20, num=idx),
                replies=[
                    dict(
                        oid=42,
                        type=1,
                        rpid=i,
                        parent="0",
                        root="0",
                        content={"message": f"观点{i}"},
                    )
                    for i in ids
                ],
            ),
        )

    monkeypatch.setattr(api, "_request", fetch)
    pool, scan = api.widen_roots(URL, THREAD, roots(1, 5))
    assert len(pool) == scan["online"] == 80
    assert sum(x["new"] for x in scan["checks"]) == 76
    child = dict(oid=42, type=1, rpid=3, parent="0", root="2", content={"message": "评论"})
    rows, _ = api.parse_replies(dict(code=0, data=dict(replies=[child])), THREAD)
    assert rows[0]["parent"] == "2"


def test_four_rounds_restart_failure_gap_and_recovery(tmp_path, monkeypatch):
    clock = [1000000]
    monkeypatch.setattr("datascope.store.time.time", lambda: clock[0])
    base = roots(1, 101)
    s = setup_video(tmp_path, monkeypatch, base, rootPct=100)
    assert s.call("tick", {}) == 0
    clock[0] += 1800
    s = Service(tmp_path)
    assert s.call("tick", {}) == 1 and s.call("tick", {}) == 0
    before = s.store.snapshot()["tasks"][0]["capture"]
    clock[0] += 1800
    base.clear()
    assert s.call("tick", {}) == 1
    assert s.store.snapshot()["tasks"][0]["capture"] == before
    clock[0] += 5400
    base.extend(roots(1, 106))
    base[0]["like"] = 600
    assert s.call("tick", {}) == 1 and s.call("tick", {}) == 0
    state = s.store.snapshot()
    runs = state["observations"]
    assert len(state["db"]) == 105 and len(runs) == 4
    assert [r["added"] for r in runs] == [5, None, 0, 100]
    assert runs[1]["error"] and runs[0]["missed"] == 2 and runs[0]["updated"] == 1
    assert s.store.versions(state["db"][0]["id"])[0]["likes"] == 1
    assert state["tasks"][0]["minutes"] == 30


def test_pause_resume_manual_and_denied(tmp_path, monkeypatch):
    base = roots(1, 5)
    s = setup_video(tmp_path, monkeypatch, base)
    db = s.store
    db.mutate("pause", [0], True)
    db.refresh(0)
    assert db.snapshot()["tasks"][0]["paused"]
    assert not s.call("tick", {})
    db.mutate("pause", [0], False)

    def denied(*_):
        raise api.AccessDenied("需要验证")

    monkeypatch.setattr("datascope.store.fetch_replies", denied)
    assert s.call("tick", {}) == 1
    snap = db.snapshot()
    assert snap["tasks"][0]["paused"] and "暂停" in snap["observations"][0]["error"]
    with pytest.raises(ValueError):
        db.mutate("interval", [0], 1)
    db.mutate("interval", [0], 0)
    assert not db.snapshot()["tasks"][0]["minutes"]


def test_existing_workspace_baseline_is_imported_once(tmp_path, monkeypatch):
    svc = setup_video(tmp_path, monkeypatch, roots(1, 5))
    with svc.store.connect() as db:
        db.execute("DELETE FROM observations")
    for _ in range(2):
        snap = Service(tmp_path).store.snapshot()
        assert len(snap["observations"]) == 1
        assert snap["observations"][0]["roots"] == 4
        assert snap["observations"][0]["origin"] == "历史批次"
