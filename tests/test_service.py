import pytest

from datascope.service import Service, example
from datascope.sources import fetch


def test_restart_and_workspace(tmp_path):
    base = tmp_path / "App"
    service = Service(base)
    example(service.store)
    data = service.call("get", {})["data"]
    assert len(data["tasks"]) == 3 and len(data["db"]) > 100
    service.call("save", {"key": "reports", "value": [{"name": "报告"}]})
    target = tmp_path / "迁移 Data"
    service.call("workspace", {"mode": "move", "path": str(target)})
    again = Service(base)
    assert again.store.path == target / "data.sqlite3"
    assert again.call("get", {})["data"]["reports"][0]["name"] == "报告"
    assert (base / "我的数据" / "data.sqlite3").is_file()
    with pytest.raises(FileExistsError):
        again.call("workspace", {"mode": "move", "path": str(target)})


def test_missing_path(tmp_path):
    api = Service(tmp_path)
    api.call("workspace", {"mode": "create", "path": str(tmp_path / "other")})
    api.store.path.rename(tmp_path / "away")
    assert Service(tmp_path).call("get", {})["data"] is None
    assert not api.store.path.exists()


def test_ai_disabled(tmp_path):
    with pytest.raises(ValueError):
        Service(tmp_path).call("ai", {"prompt": "词云"})


@pytest.mark.parametrize(
    "url", ["file:///a", "https://www.bilibili.com/video/example", "https://b23.tv/abc"]
)
def test_sources(url):
    with pytest.raises(ValueError):
        fetch(url, "p")
