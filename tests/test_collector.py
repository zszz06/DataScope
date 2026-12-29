"""Collector limits and reuse of one authorized, immutable candidate set."""

import pytest

from datascope import bilibili as api
from datascope.service import Service

URL = "https://www.bilibili.com/opus/123"
THREAD = {"type": 11, "oid": "12", "title": "示例"}


def reply(i, **fields):
    return dict(rpid=i, oid=12, type=11, content={"message": f"评论{i}"}, **fields)


def test_extra_sections_and_reply_isolation():
    main, hot, pin = reply(1), reply(2), reply(3)
    payload = {
        "code": 0,
        "data": {
            "replies": [main],
            "top_replies": [pin],
            "hots": [main, hot],
            "upper": {"top": pin},
            "top": {"admin": pin},
        },
    }
    rows, _ = api.parse_replies(payload, THREAD)
    assert [r["id"] for r in rows] == ["1", "3", "2"]
    rows, _ = api.parse_replies(payload, THREAD, children=True)
    assert [r["id"] for r in rows] == ["1"]
    payload["data"]["replies"] = None
    assert len(api.parse_replies(payload, THREAD)[0]) == 3
    payload["data"]["top_replies"] = [dict(pin, oid=99)]
    with pytest.raises(ValueError, match="不匹配"):
        api.parse_replies(payload, THREAD)


def test_sort_history_and_stop(monkeypatch):
    calls = []

    def fetch(url, endpoint, p):
        key = (p["sort"], p["pn"])
        calls.append(key)
        ids = {(0, 1): [1], (0, 2): [2], (0, 3): [3], (0, 4): [3], (1, 1): [2]}.get(key, [])
        return {
            "code": 0,
            "data": {
                "page": {"num": p["pn"], "size": 1, "count": 60},
                "replies": [reply(i) for i in ids],
            },
        }

    monkeypatch.setattr(api, "_request", fetch)
    monkeypatch.setattr(api.time, "sleep", lambda _: None)
    rows, scan = api.widen_roots(URL, THREAD, [{"id": "1", "parent": "0"}])
    assert {r["id"] for r in rows} == {"1", "2", "3"}
    assert scan["repeatPages"] == 1 and scan["emptyPages"] == 2
    assert (0, 5) not in calls and not scan["limited"]
    assert api.page_budget(1001, 10) == 53
    assert api.page_budget(20000, 12) == 60 and api.page_budget(None, 12) == 12


@pytest.mark.parametrize("goal", [100, 1001])
def test_short_pool_toggle_save_and_logs(tmp_path, monkeypatch, goal):
    rows = [
        dict(id=str(i), text=f"不同内容{i}", parent="0" if i <= 3 else "1") for i in range(1, 66)
    ]
    calls = []

    def fetch(*_):
        calls.append(1)
        return rows, 375

    monkeypatch.setattr("datascope.service.fetch_replies", fetch)
    svc = Service(tmp_path)
    settings = dict(rootPct=70, limit=goal, fill=False)
    args = dict(url=URL, thread=THREAD, sampling=settings, preview=True)
    strict = svc.call("web", args)
    assert strict["count"] == 4
    initial_expiry = svc.preview.expires
    args.update(ticket=strict["ticket"], sampling=dict(settings, fill=True))
    with pytest.raises(ValueError, match="过期"):
        svc.call("web", dict(args, sampling=dict(settings, widen=True)))
    fill = svc.call("web", args)
    assert fill["reused"] and fill["count"] == 65
    assert svc.preview.expires == initial_expiry
    assert (fill["sample"]["selectedRoots"], fill["sample"]["selectedReplies"]) == (3, 62)
    with pytest.raises(ValueError, match="过期"):
        svc.call("web", dict(args, preview=False))
    svc.call("web", dict(args, ticket=fill["ticket"], preview=False))
    state = svc.store.snapshot()
    assert len(calls) == 1 and len(state["db"]) == 65
    assert state["tasks"][0]["capture"]["sample"]["limit"] == goal
    assert f"目标 {goal} 条" in state["logs"][0]["msg"]
    assert svc.preview is None


def test_empty_after_filter_does_not_lose_other_threads(monkeypatch):
    def fetch(url, endpoint, p):
        item = reply(10, root=int(p["root"]), parent=int(p["root"]))
        if p["root"] == "1":
            item["content"]["message"] = "@示例用户"
        else:
            item["rpid"] = 11
        return {"code": 0, "data": {"page": {"num": 1, "count": 1, "size": 20}, "replies": [item]}}

    monkeypatch.setattr(api, "_request", fetch)
    monkeypatch.setattr(api.time, "sleep", lambda _: None)
    items = [{"id": str(i), "parent": "0", "replyCount": int(i != 3)} for i in range(1, 4)]
    rows, info = api.expand_pool(URL, THREAD, items)
    assert info["pages"] == 2
    assert [r["id"] for r in rows] == ["1", "2", "3", "11"]
