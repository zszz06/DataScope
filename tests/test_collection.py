import pytest

from datascope.bilibili import opus_url, parse_replies, thread_info
from datascope.service import Service

URL = "https://www.bilibili.com/opus/123456"
THREAD = {"type": 11, "oid": "789", "title": "动态标题"}


def test_canonical_and_thread():
    assert opus_url(URL + "?from=test#x") == opus_url("https://t.bilibili.com/123456/") == URL
    assert opus_url("https://example.org/opus/123456") is None
    html = '<title>动态标题 - 哔哩哔哩</title><script>var d={"basic":{"comment_id_str":"789","comment_type":11}}</script>'
    assert thread_info(html) == THREAD
    with pytest.raises(ValueError, match="多个"):
        thread_info(html + html.replace("789", "790"))
    with pytest.raises(ValueError, match="验证"):
        thread_info("<title>验证码</title>")
    with pytest.raises(ValueError):
        opus_url("https://example.org@www.bilibili.com/opus/123456")


def test_reply_scope_and_privacy():
    item = {
        "type": 11,
        "oid": 789,
        "rpid": 12,
        "like": 29,
        "content": {"message": "原评"},
        "member": {"mid": 10},
    }
    child = dict(item, rpid=13, parent=12, content={"message": "回复 @用户: 好看"})
    payload = {
        "code": 0,
        "data": {"replies": [dict(item, replies=[child, child])], "page": {"acount": 200}},
    }
    rows, total = parse_replies(payload, THREAD)
    assert total == 200 and len(rows) == 2
    assert "member" not in rows[0]
    assert rows[1]["parent"] == "12" and rows[1]["text"] == "好看"
    with pytest.raises(ValueError, match="不匹配"):
        parse_replies(payload, dict(THREAD, oid="790"))


@pytest.mark.parametrize(
    "payload",
    [{"code": -352}, {"code": 0, "data": {"replies": None}}, {"code": 0, "data": {"replies": []}}],
)
def test_no_public_data(payload):
    with pytest.raises(ValueError):
        parse_replies(payload, THREAD)


def test_capture_restart_refresh_and_error(tmp_path, monkeypatch):
    s = Service(tmp_path)
    rows = [{"id": "10", "text": "首条", "like": 3}, {"id": "11", "text": "回复", "parent": "10"}]
    monkeypatch.setattr("datascope.service.fetch_replies", lambda *_: (rows, 250))
    p = {"url": URL + "?tracking=abc", "thread": THREAD, "freq": 60}
    before = s.call("web", dict(p, preview=True))
    assert before["count"] == 2 and before["total"] == 250 and not s.store.snapshot()["db"]
    monkeypatch.setattr(
        "datascope.service.fetch_replies", lambda *_: pytest.fail("duplicate request")
    )
    assert s.call("web", {"url": URL, "ticket": before["ticket"]})["added"] == 2
    s = Service(tmp_path)
    task = s.store.snapshot()["tasks"][0]
    assert task["name"] == THREAD["title"] and task["minutes"] == 0
    assert task["capture"]["count"] == 2 and task["capture"]["replies"] == 1
    assert task["url"] == URL
    monkeypatch.setattr("datascope.store.fetch_replies", lambda *_: ([dict(rows[0], like=6)], 251))
    res = s.call("refresh", {"id": 0})
    assert res["updated"] == 1 and res["added"] == 0
    state = s.store.snapshot()
    saved = state["tasks"][0]["capture"]
    assert len(state["db"]) == 2 and saved["count"] == 1 and saved["total"] == 251
    assert saved["ids"] == [state["db"][0]["id"]]
    monkeypatch.setattr("datascope.store.fetch_replies", lambda *_: ([], None))
    with pytest.raises(ValueError):
        s.call("refresh", {"id": 0})
    assert s.store.snapshot()["tasks"][0]["capture"] == saved


def test_static_preview_expiry_and_scope(tmp_path, monkeypatch):
    s = Service(tmp_path)
    p = {"url": "https://example.org/", "selector": ".comment", "freq": 30}
    monkeypatch.setattr("datascope.service.fetch", lambda *_: [{"text": "  "}, {"text": "正文"}])
    pre = s.call("web", dict(p, preview=True))
    assert pre["count"] == 1 and pre["examples"] == ["正文"]
    with pytest.raises(ValueError, match="过期"):
        s.call("web", dict(p, selector=".other", ticket=pre["ticket"]))
    with monkeypatch.context() as clock:
        clock.setattr("datascope.service.time.monotonic", lambda: 10**12)
        with pytest.raises(ValueError, match="过期"):
            s.call("web", dict(p, ticket=pre["ticket"]))
    s.call("web", p)
    task = s.store.snapshot()["tasks"][0]
    assert task["minutes"] == 30 and task["capture"]["added"] == 1
    s.call("workspace", {"mode": "create", "path": str(tmp_path / "fresh")})
    with pytest.raises(ValueError, match="过期"):
        s.call("web", dict(p, ticket=pre["ticket"]))


def test_reply_pages_round_robin_and_overlap(monkeypatch):
    from datascope.bilibili import expand_pool

    calls = []

    def request(url, api, p):
        root, pn = p["root"], p["pn"]
        calls.append((root, pn))
        child = dict(
            oid=789,
            type=11,
            rpid=int(root) * 100 + pn,
            root=int(root),
            parent=int(root),
            content={"message": "测试正文"},
        )
        return {"code": 0, "data": {"replies": [child], "page": {"num": pn, "count": 2, "size": 1}}}

    monkeypatch.setattr("datascope.bilibili._request", request)
    monkeypatch.setattr("datascope.bilibili.time.sleep", lambda seconds: None)
    rows = [{"id": "1", "parent": "0"}, {"id": "2", "parent": "0"}, {"id": "101", "parent": "1"}]
    pool, meta = expand_pool(URL, THREAD, rows)
    assert calls == [("1", 1), ("2", 1), ("1", 2), ("2", 2)]
    assert len(pool) == 6 and meta == dict(pages=4, limited=False, roots=2)
    monkeypatch.setattr("datascope.bilibili._request", lambda *_: {"code": -352})
    with pytest.raises(ValueError, match="停止"):
        expand_pool(URL, THREAD, rows)


def test_expand_choice_reused_on_refresh(monkeypatch, tmp_path):
    s = Service(tmp_path)
    main = [{"id": "1", "parent": "0", "text": "原评"}]

    def expand(url, thread, rows, *, budget):
        return [*rows, {"id": "2", "parent": "1", "text": "公开回复"}], {"pages": 1}

    for mod in ("service", "store"):
        monkeypatch.setattr(f"datascope.{mod}.fetch_replies", lambda *_: (main, 90))
        monkeypatch.setattr(f"datascope.{mod}.expand_pool", expand)
    s.call("web", dict(url=URL, thread=THREAD, sampling={"expand": True, "limit": 2}))
    s.call("refresh", {"id": 0})
    assert s.store.snapshot()["tasks"][0]["capture"]["count"] == 2
    s.call("refresh", {"id": 0, "sampling": {"expand": False}})
    assert s.store.snapshot()["tasks"][0]["capture"]["count"] == 1
