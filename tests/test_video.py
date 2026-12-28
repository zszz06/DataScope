"""Video lookups and comments use synthetic fixtures, with no network in CI."""

from contextlib import nullcontext

import httpx
import pytest

from datascope import bilibili as bili
from datascope.service import Service

BV = "BV1AbcDef123"
URL = bili.VIDEO + BV
META = {"code": 0, "data": {"bvid": BV, "aid": 321, "title": "视频样例"}}


@pytest.mark.parametrize(
    "value",
    [
        BV,
        " bv1AbcDef123 ",
        URL,
        URL + "/?p=2#reply",
        "https://m.bilibili.com/video/" + BV,
        "http://bilibili.com/video/" + BV,
    ],
)
def test_video_input(value):
    assert bili.bili_url(value) == URL


@pytest.mark.parametrize(
    "value",
    [
        "BV123",
        "av0",
        URL + "/extra",
        "https://www.bilibili.com/video/123",
        "https://user@www.bilibili.com/video/" + BV,
        "https://www.bilibili.com:8000/video/" + BV,
    ],
)
def test_invalid_video_input(value):
    with pytest.raises(ValueError):
        bili.bili_url(value)


def test_short_video_link(monkeypatch):
    target = URL + "?tracking=ignored"

    def redirect(method, url, **opts):
        assert url == "https://b23.tv/demo" and not opts["follow_redirects"]
        return nullcontext(httpx.Response(302, headers={"Location": target}))

    monkeypatch.setattr(httpx, "stream", redirect)
    short = bili.bili_url("https://b23.tv/demo?track=1")
    assert bili.resolve_short(short) == URL
    for dest in ["https://example.org/video/" + BV, "https://b23.tv/again"]:
        target = dest
        with pytest.raises(ValueError):
            bili.resolve_short(short)


@pytest.mark.parametrize(
    "payload",
    [
        {"code": -352},
        {"code": 0, "data": None},
        {"code": 0, "data": {"bvid": BV, "aid": 0}},
        {"code": 0, "data": {"bvid": "BV1ZZZZZZZZZ", "aid": 321}},
    ],
)
def test_no_usable_video_metadata(tmp_path, monkeypatch, payload):
    def request(url, endpoint, params):
        assert endpoint == bili.VIEW
        return payload

    monkeypatch.setattr(bili, "_request", request)
    service = Service(tmp_path)
    with pytest.raises(ValueError):
        service.call("web", {"url": BV})
    assert service.library.list() == []


def test_video_layers_evidence_and_refresh(tmp_path, monkeypatch):
    def reply(key, body, parent=0):
        return dict(
            type=1, oid=321, rpid=key, parent=parent, root=parent, content={"message": body}
        )

    replies = [
        dict(reply(1, "画面很漂亮"), replies=[reply(11, "我同意", 1), reply(12, "音效不错", 1)]),
        reply(2, "画面很漂亮！"),
        reply(3, "剧情很精彩"),
    ]
    calls = []

    def request(url, endpoint, params):
        calls.append(endpoint)
        if endpoint == bili.VIEW:
            assert params in ({"bvid": BV}, {"aid": "321"})
            return META
        assert (
            url == URL and endpoint == bili.API and params["type"] == 1 and params["oid"] == "321"
        )
        return {"code": 0, "data": {"page": {"acount": 200}, "replies": replies}}

    monkeypatch.setattr(bili, "_request", request)
    svc = Service(tmp_path)
    args = dict(
        url="https://www.bilibili.com/video/av321/?p=2",
        group="游戏",
        sampling=dict(limit=4, rootPct=50, mode="random"),
    )
    preview = svc.call("web", dict(args, preview=True))
    assert preview["thread"]["bvid"] == BV and preview["count"] == 4 and not svc.library.list()
    with pytest.raises(ValueError, match="过期"):
        svc.call("web", dict(args, ticket=preview["ticket"], url="BV1ZZZZZZZZZ"))
    svc.call("web", dict(args, ticket=preview["ticket"]))
    assert calls == [bili.VIEW, bili.API]
    svc = Service(tmp_path)
    folder = svc.store.folder
    state = svc.store.snapshot()
    task = state["tasks"][0]
    assert task["url"] == URL and task["name"] == "视频样例"
    assert task["capture"]["sample"]["merged"] == 1
    assert task["capture"]["replies"] == 2
    assert sorted(r["weight"] for r in state["db"]) == [1, 1, 1, 1.5]
    assert svc.call("refresh", {"id": 0})["added"] == 0
    assert calls == [bili.VIEW, bili.API, bili.API]
    assert svc.call("web", dict(args, url=BV))["added"] == 0
    assert svc.store.folder == folder and len(svc.library.list()) == 1
    replies[0]["type"] = 11
    with pytest.raises(ValueError, match="不匹配"):
        svc.call("refresh", {"id": 0})
    assert len(svc.store.snapshot()["db"]) == 4


def test_video_entities():
    reply = dict(type=1, oid=321, rpid=42, content={"message": "甲-&gt;乙 &amp; 丙"})
    rows, _ = bili.parse_replies(
        {"code": 0, "data": {"replies": [reply]}}, {"type": 1, "oid": "321"}
    )
    assert rows[0]["text"] == "甲->乙 & 丙"
