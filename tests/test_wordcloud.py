"""The local cloud uses its own term selection, without changing source comments."""

import pytest

from datascope.service import Service
from datascope.wordcloud import cloud_terms


def test_drop_filler_and_emotes():
    assert not cloud_terms("什么？为什么？难道这个真的有什么问题吗？哈哈哈哈 [doge] [笑哭] 23333")
    assert not cloud_terms("https://example.org/abc @示例用户 [热词系列_知识增加] doge")
    words = dict(cloud_terms("难道这个比赛的指挥很厉害吗？比赛，比赛[doge]"))
    assert words["比赛"] == words["指挥"] == "noun"
    assert words["厉害"] == "opinion"
    assert {"难道", "什么", "doge"}.isdisjoint(words)


def test_titles_and_repetitions():
    pairs = cloud_terms("《明日方舟》师徒杯赛评很精彩！精彩，精彩，精彩！")
    assert pairs.count(("精彩", "opinion")) == 1
    assert dict(pairs)["明日方舟"] == "noun"
    assert dict(pairs)["师徒杯"] == "noun"


@pytest.mark.parametrize(
    "phrase", ["不稳定", "不够流畅", "并不好看", "不满意", "不太稳定", "不好用"]
)
def test_preserve_negated_opinions(phrase):
    assert cloud_terms(phrase) == ((phrase, "opinion"),)
    assert dict(cloud_terms("不，精彩"))["精彩"] == "opinion"


def test_cloud_ignore_scope(tmp_path):
    first = Service(tmp_path / "first")
    text = "画面精美，但操作不够流畅。[doge]"
    first.store.ingest([{"text": text}], "任务", "test")
    first.call("save", {"key": "cloudIgnore", "value": ["画面", "画面", "FPS"]})
    data = Service(tmp_path / "first").store.snapshot()
    assert data["cloudIgnore"] == ["画面", "fps"]
    row = data["db"][0]
    assert row["text"] == text
    assert row["cloudTerms"]["画面"] == "noun"
    assert row["cloudTerms"]["精美"] == row["cloudTerms"]["不够流畅"] == "opinion"
    assert Service(tmp_path / "second").store.snapshot()["cloudIgnore"] == []
    with pytest.raises(ValueError):
        first.call("save", {"key": "cloudIgnore", "value": "画面"})
    first.call("save", {"key": "cloudIgnore", "value": []})
    assert not first.store.snapshot()["cloudIgnore"]


def test_topic_filters_and_negation(tmp_path):
    from datascope.analysis import terms

    assert not terms("不是 这么 就是 怎么 真的 难道 怎么会 [doge]")
    assert terms("不是很好看") == ("不是很好看",)
    s = Service(tmp_path / "app")
    text = "不是 这么 指挥 [doge]"
    s.store.ingest([{"text": text}], "任务", "test")
    before = s.store.snapshot()
    assert before["labels"] == ["指挥"]
    s.call("save", {"key": "cloudIgnore", "value": ["指挥"]})
    after = Service(s.base).store.snapshot()
    assert after["labels"] == ["其他"]
    assert after["db"][0]["text"] == text
    assert before["db"][0]["e"] == after["db"][0]["e"]
    s.call("save", {"key": "cloudIgnore", "value": []})
    assert s.store.snapshot()["labels"] == ["指挥"]
