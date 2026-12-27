import pytest

from datascope.analysis import sentiment
from datascope.sources import read_payload, timestamp
from datascope.store import Store


@pytest.mark.parametrize(
    ("txt", "score"),
    [
        ("这次不掉帧了", 0),
        ("不喜欢", 2),
        ("音乐什么时候上线", 1),
        ("真棒，又闪退了", 3),
        ("画面不错但是剧情太差", 3),
    ],
)
def test_polarity(txt, score):
    assert sentiment(txt) == score


def test_repeat_and_version(tmp_path):
    db = Store(tmp_path / "中文 空格")
    args = ("测试", "BVx")
    r = {"rpid": 1, "message": "主城掉帧", "like": 6}
    assert db.ingest([r], *args)["added"] == 1
    assert db.ingest([r], *args)["added"] == 0
    db.mutate("override", [1], 1)
    assert db.ingest([dict(r, like=15)], *args)["updated"] == 1
    assert db.snapshot()["db"][0]["e"] == 1
    assert db.versions(1)[0]["likes"] == 6
    db.backup(tmp_path / "备份")
    with pytest.raises(FileExistsError):
        db.backup(tmp_path / "备份")
    db.mutate("bin", [1], 1)
    db.mutate("purge", [1])
    assert not db.snapshot()["db"]
    assert Store(tmp_path / "备份").snapshot()["db"][0]["like"] == 15


def test_nested_json(tmp_path):
    payload = b'{"data":{"replies":[{"rpid":1,"content":{"message":"A"},"replies":[{"rpid":2,"message":"B","parent":1}]}]}}'
    db = Store(tmp_path)
    assert db.ingest(read_payload(payload, "json"), "sample", "BV1")["added"] == 2
    assert db.snapshot()["db"][1]["reply"]


def test_html(tmp_path):
    db = Store(tmp_path)
    rows = read_payload(b'<p class="msg">hello</p><p>skip</p>', "html", ".msg")
    assert db.ingest(rows, "a", "example")["added"] == 1
    assert db.snapshot()["db"][0]["d"] is None
    with pytest.raises(ValueError):
        db.ingest([], "a", "b")


def test_import_copies(tmp_path):
    file = tmp_path / "样例.csv"
    file.write_text(
        "评论,时间\n这个画面太好看了,2026-01-03\n这个画面太好看了,2026-01-03", encoding="gb18030"
    )
    db = Store(tmp_path)
    assert db.load_file(file)["added"] == 2
    assert db.load_file(file)["added"] == 0
    assert timestamp("2026-01-01T16:00:00Z").startswith("2026-01-02")
    assert db.snapshot()["db"][0]["rank"] == 1


def test_monitor_failure(tmp_path, monkeypatch):
    import datascope.store

    db = Store(tmp_path)
    db.ingest([{"message": "hello"}], "test", "https://example.com", "网页", ".c", 30)
    monkeypatch.setattr(datascope.store, "fetch", lambda *args: [])
    with pytest.raises(ValueError):
        db.refresh(0)
    assert "失败" in db.snapshot()["logs"][0]["msg"]
    assert len(db.snapshot()["db"]) == 1
