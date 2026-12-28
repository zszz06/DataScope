import json
import random

import pytest

from datascope.sampling import sample, weight
from datascope.service import Service

ROWS = [
    {"id": 1, "text": "这款服饰的配色真的很好看！", "like": 15},
    {"id": 2, "text": "这款服饰的配色真的很好看", "like": 20},
    {"id": 3, "text": "这款服饰的配色真的是很好看"},
    {"id": 4, "text": "这款服饰的配色真的很好看呀"},
    {"id": 5, "text": "这款服饰的配色真的不好看"},
    {"id": 6, "text": "希望能优化性能"},
]


def test_merge_before_selection_and_polarity():
    rows, info = sample(ROWS + [ROWS[0]], 2, "order")
    assert [r["id"] for r in rows] == [1, 5]
    assert info["sample"] == dict(limit=2, mode="order", raw=6, unique=3, merged=3)
    assert len(info["_extras"][0]) == 3 and not info["_extras"][1]
    assert [weight(n) for n in (1, 2, 4, 8, 16, 20000)] == [1, 1.5, 2, 2.5, 3, 3]


def test_oversized_and_uniform_group_draw():
    rows, info = sample(ROWS, 500)
    assert len(rows) == info["sample"]["unique"] == 3
    assert info["sample"]["limit"] == 500
    for seed in range(20):
        chosen, _ = sample(ROWS, 2, rng=random.Random(seed))
        assert [r["id"] for r in chosen] == random.Random(seed).sample([1, 5, 6], 2)


@pytest.mark.parametrize("limit", [True, 0, -1, 20001, "3", 1.2])
def test_invalid_count(limit):
    with pytest.raises(ValueError):
        sample(ROWS, limit)


def test_protected_contrasts_and_source_ids():
    rows, _ = sample(
        [
            {"text": "建议把活动奖励改为每周100个"},
            {"text": "建议把活动奖励改为每周110个"},
            {"text": "这次的更新非常值得期待"},
            {"text": "这次的更新非常不值得期待"},
        ]
    )
    assert len(rows) == 4
    with pytest.raises(ValueError):
        sample([{"id": 1, "text": "甲"}, {"id": "1", "text": "乙"}])


def test_persist_reuse_settings_and_purge(tmp_path, monkeypatch):
    monkeypatch.setattr("datascope.service.fetch", lambda *_: ROWS)
    monkeypatch.setattr("datascope.store.fetch", lambda *_: ROWS)
    s = Service(tmp_path)
    args = dict(
        url="https://example.org/",
        selector=".comment",
        freq=30,
        sampling={"mode": "order", "limit": 2},
    )
    pre = s.call("web", dict(args, preview=True))
    assert pre["sample"]["merged"] == 3 and len(pre["examples"]) == 2
    with pytest.raises(ValueError, match="过期"):
        s.call("web", dict(args, ticket=pre["ticket"], sampling={"limit": 1}))
    assert s.call("web", dict(args, ticket=pre["ticket"]))["added"] == 2
    s = Service(tmp_path)
    assert s.call("refresh", {"id": 0})["added"] == 0
    state = s.store.snapshot()
    assert len(state["db"]) == 2 and state["tasks"][0]["capture"]["sample"]["mode"] == "order"
    row = state["db"][0]
    assert row["copies"] == 4 and row["weight"] == 2 and row["like"] == 15
    assert len(s.call("similar", {"id": row["id"]})) == 3
    s.call("refresh", {"id": 0, "sampling": {"limit": 1}})
    assert s.store.snapshot()["tasks"][0]["capture"]["count"] == 1
    s.store.mutate("bin", [row["id"]], 1)
    s.store.mutate("purge", [row["id"]])
    assert s.store.similar(row["id"]) == []


def test_file_opt_in_and_preview_identity(tmp_path, monkeypatch):
    file = tmp_path / "input.json"
    file.write_text(json.dumps(ROWS))
    s = Service(tmp_path)
    assert s.call("import", dict(path=str(file)))["added"] == 6
    assert s.call("import", dict(path=str(file), sampling={"limit": 90}))["added"] == 3
    monkeypatch.setattr("datascope.service.fetch", lambda *_: ROWS)
    args = dict(url="https://example.org/", selector=".comment", freq=0, sampling={"limit": 2})
    pre = s.call("web", dict(args, preview=True))
    res = s.call("web", dict(args, ticket=pre["ticket"]))
    saved = [r for r in s.store.snapshot()["db"] if r["src"] == res["id"]]
    assert [r["text"] for r in saved] == pre["examples"]
