import pytest
from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QImage

from datascope import covers
from datascope.app import source_link


def test_thumbnail_and_legacy_cache(tmp_path, monkeypatch):
    img = QImage(960, 540, QImage.Format.Format_RGB32)
    img.fill(0xFF785633)
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    assert img.save(buf, "PNG")
    url = "https://i1.hdslb.com/bfs/archive/abc.jpg"
    calls = []

    def get(url):
        calls.append(url)
        return bytes(buf.data())

    monkeypatch.setattr(covers, "download", get)
    monkeypatch.setattr(
        covers, "video_thread", lambda url: dict(pic="http://i1.hdslb.com/bfs/archive/abc.jpg")
    )
    bv = "BV1AbcDef123"
    result = covers.cover_data(tmp_path, bv)
    assert result.startswith("data:image/jpeg;base64,")
    assert QImage(str(tmp_path / (bv + ".jpg"))).width() == 320
    assert covers.cover_data(tmp_path, bv) == result
    assert calls == [url]
    assert not covers.cover_data(tmp_path, "../a")
    monkeypatch.setattr(covers, "download", lambda _: b"not an image")
    assert not covers.cover_data(tmp_path, "BV1AbcDef456", url)


@pytest.mark.parametrize(
    "bad",
    [
        "file:///D:/a",
        "javascript:alert(1)",
        "https://a:b@example.org/",
        "//example.org",
        "https://example.org/\n",
    ],
)
def test_reject_local_or_credential_links(bad):
    with pytest.raises(ValueError):
        source_link(bad)


def test_cover_hosts_and_source():
    assert source_link("https://example.org/demo?p=2").host() == "example.org"
    for url in (
        "https://i0.hdslb.com.example.org/bfs/archive/a.jpg",
        "https://example.org/bfs/a.png",
        "https://i0.hdslb.com/bfs/../a.jpg",
    ):
        assert not covers.picture_url(url)
