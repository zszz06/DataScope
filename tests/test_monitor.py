"""Scheduled collection, root visibility and session boundaries. No external network."""

import json

import pytest

from datascope import bilibili as api
from datascope.service import Service
from datascope.video_pool import VideoPool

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
    monkeypatch.setattr(api, "widen_roots", lambda u, t, r, **kw: (r, {}))
    s = setup_video(tmp_path, monkeypatch, base, limit=100, rootPct=70, fill=True, widen=True)
    db = s.store
    assert db.snapshot()["tasks"][0]["capture"]["sample"]["selectedRoots"] == 4
    counts = []

    def automatic(thread, settings, initial):
        pool = VideoPool(thread, settings, initial)
        for last in [20, 20, 40, 60, 80]:
            batch = [
                dict(oid=42, type=1, rpid=i, content={"message": f"第{i}个观点"})
                for i in range(1, last + 1)
            ]
            batch += [
                dict(oid=42, type=1, rpid=i, parent=1, content={"message": f"回复{i}"})
                for i in range(120, 136)
            ]
            reason = pool.consume(json.dumps(batch))
            if reason:
                assert reason == "达到配额" and last == 80
                counts.append(pool.counts)
                return pool.report(reason)
        pytest.fail("Quota not met")

    s.video_fetch = automatic
    s.call("refresh", dict(id=0))
    cap = db.snapshot()["tasks"][0]["capture"]
    assert cap["videoPage"] == dict(roots=76, replies=10, pages=4, reason="达到配额")
    assert (cap["count"], cap["replies"]) == (100, 30)
    assert cap["sample"]["raw"] == 115
    db.mutate("pause", [0], False)
    assert s.call("tick", {}) == 1
    assert counts == [(80, 35)] * 2
    for reason in ("等待超时", "没有更多可见评论"):
        s.video_fetch = lambda *_, reason=reason: (
            [],
            dict(roots=0, replies=0, pages=0, reason=reason),
        )
        previous = db.snapshot()["tasks"][0]["capture"]
        db.mutate("pause", [0], False)
        assert s.call("tick", {}) == 1
        snapshot = db.snapshot()
        assert snapshot["observations"][0]["error"]
        assert snapshot["tasks"][0]["capture"] == previous
        assert not snapshot["tasks"][0]["paused"]
    s.video_fetch = lambda *_: ([], dict(roots=0, replies=0, reason="需要登录"))
    db.mutate("pause", [0], False)
    assert s.call("tick", {}) == 1
    task = db.snapshot()["tasks"][0]
    assert task["paused"] and task["capture"]["count"] == 100


def test_automatic_dedupe_and_idle():
    pool = VideoPool(THREAD, dict(limit=2, rootPct=100, mode="order"), [])
    r = dict(oid=42, type=1, rpid=1, content={"message": "同一评论"})
    batch = json.dumps([r, dict(r, rpid=2)])
    assert pool.consume(batch) is None and pool.counts == (1, 0)
    for _ in range(11):
        assert pool.consume(batch) is None
    assert pool.consume(batch) == "连续等待未加载新评论"
    with pytest.raises(ValueError, match="不匹配"):
        pool.consume(json.dumps([dict(r, oid=52)]))


def test_preview_and_save_use_one_automatic_pool(tmp_path, monkeypatch):
    s = Service(tmp_path)
    calls = []
    monkeypatch.setattr("datascope.service.video_thread", lambda url: THREAD)
    monkeypatch.setattr("datascope.service.fetch_replies", lambda *_: (roots(1, 5), 666))
    monkeypatch.setattr(api, "widen_roots", lambda u, t, r, **kw: (r, {}))

    def auto(*args):
        calls.append(1)
        return roots(5, 85), dict(roots=80, replies=0, pages=4)

    s.video_fetch = auto
    p = dict(url=BV, sampling=dict(limit=70, rootPct=100, widen=True))
    preview = s.call("web", dict(p, preview=True))
    assert preview["count"] == 70 and preview["videoPage"]["pages"] == 4
    assert s.call("web", dict(p, ticket=preview["ticket"]))["added"] == 70
    assert calls == [1]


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


def test_large_video_recovers_after_stalled_first_batch(monkeypatch):
    monkeypatch.setattr(api.time, "sleep", lambda _: None)
    order = []
    settings = dict(limit=300, rootPct=70, widen=True, expand=True, fill=True)

    def automatic(thread, options, initial):
        order.append("video")
        pool = VideoPool(thread, options, initial)
        for n in [21] * 7 + list(range(41, 242, 20)):
            batch = [
                dict(oid=42, type=1, rpid=i, rcount=20, content={"message": f"第{i}个观点"})
                for i in range(1, n + 1)
            ]
            reason = pool.consume(json.dumps(batch))
            if reason:
                assert pool.counts == (241, 0)
                return pool.report(reason)
        pytest.fail("Missing handoff to replies")

    def replies(url, endpoint, params):
        assert endpoint.endswith("/reply")
        order.append("expand")
        root = int(params["root"])
        items = [
            dict(
                oid=42,
                type=1,
                rpid=root * 1000 + i,
                root=root,
                content={"message": f"答复{root}-{i}"},
            )
            for i in range(20)
        ]
        return dict(code=0, data=dict(replies=items, page=dict(num=1)))

    monkeypatch.setattr(api, "_request", replies)
    rows, info = api.collect_bili(
        URL,
        THREAD,
        settings,
        lambda *_: (roots(1, 5), 1432),
        api.expand_pool,
        video_fetch=automatic,
    )
    assert order == ["video"] + ["expand"] * 5
    assert info["videoPage"]["pages"] == 12
    assert len(rows) == 341
    from datascope.sampling import sample

    selected, details = sample(rows, 300, root_pct=70, fill=True)
    assert len(selected) == 300
    assert (details["sample"]["selectedRoots"], details["sample"]["selectedReplies"]) == (210, 90)


def test_blocked_reply_page_keeps_validated_roots_and_pauses(tmp_path, monkeypatch):
    s = setup_video(tmp_path, monkeypatch, roots(1, 5))
    s.video_fetch = lambda *_: (roots(5, 15), dict(roots=10, pages=1))
    monkeypatch.setattr(api.time, "sleep", lambda _: None)
    monkeypatch.setattr(api, "_request", lambda *_: dict(code=-352))
    settings = dict(limit=10, rootPct=70, widen=True, expand=True, fill=True)
    s.call("refresh", dict(id=0, sampling=settings))
    task = s.store.snapshot()["tasks"][0]
    assert task["paused"] and task["capture"]["expansion"]["warning"]
    assert task["capture"]["sample"]["selectedRoots"] == 10
    s.video_fetch = lambda *_: (roots(5, 7), dict(roots=2, pages=1, reason="连续等待未加载新评论"))
    with pytest.raises(ValueError, match="保留上批"):
        s.call("refresh", dict(id=0))
    assert s.store.snapshot()["tasks"][0]["capture"] == task["capture"]
