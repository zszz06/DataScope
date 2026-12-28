"""Readers for authorized comment exports and public HTML."""

import csv
import io
import json
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

import httpx
from bs4 import BeautifulSoup

CST = timezone(timedelta(hours=8))
MAX_BYTES = 8 * 1024 * 1024


def now():
    return datetime.now(CST).isoformat(timespec="seconds")


def timestamp(value):
    if value is None or value == "":
        return None
    if re.fullmatch(r"\d{10}|\d{13}", str(value)):
        dt = datetime.fromtimestamp(int(value) / (1000 if len(str(value)) == 13 else 1), CST)
    else:
        dt = datetime.fromisoformat(str(value).replace("/", "-"))
    if not dt.tzinfo:
        dt = dt.replace(tzinfo=CST)
    return dt.astimezone(CST).isoformat(timespec="seconds")


def extract_json(obj, parent=None):
    if isinstance(obj, dict):
        obj = obj.get("data", obj)
        if isinstance(obj, dict):
            obj = obj.get("replies") or obj.get("comments") or obj.get("items") or [obj]
    if not isinstance(obj, list):
        raise ValueError("需要评论数组或带 data.replies 的 JSON")
    for item in obj:
        if not isinstance(item, dict):
            raise ValueError("评论应为 JSON 对象")
        if parent and not any(
            str(item.get(k) or "0") != "0" for k in ("parent", "父评论", "parent_id", "root")
        ):
            item = dict(item, parent=parent)
        yield item
        if item.get("replies"):
            ident = next(
                (
                    item.get(k)
                    for k in ("rpid_str", "rpid", "id", "评论编号", "comment_id")
                    if item.get(k)
                ),
                None,
            )
            yield from extract_json(item["replies"], ident or parent or "nested")


def read_payload(raw, kind, selector=""):
    if len(raw) > MAX_BYTES:
        raise ValueError("单次文件不得超过 8 MiB")
    if kind == "html":
        doc = BeautifulSoup(raw, "html.parser")
        if not selector.strip():
            raise ValueError("请输入评论正文的 CSS 选择器")
        return [
            {
                "text": n.get_text(" ", strip=True),
                "id": n.get("data-id") or n.get("id"),
                "time": n.get("datetime"),
            }
            for n in doc.select(selector)
        ]
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("gb18030")
    if kind == "csv":
        return list(csv.DictReader(io.StringIO(text)))
    return list(extract_json(json.loads(text)))


def normalize(item):
    def field(*keys):
        return next(
            (item[k] for k in keys if k in item and item[k] is not None and item[k] != ""), None
        )

    msg = field("评论", "正文", "text", "message", "content", "评论内容")
    if isinstance(msg, dict):
        msg = msg.get("message")
    if not isinstance(msg, str) or not msg.strip():
        return None
    if len(msg) > 10000:
        raise ValueError("评论正文超过 10000 字")
    likes = field("点赞", "like", "likes", "点赞数", "like_count")
    likes = int(str(likes).replace(",", "")) if likes is not None else None
    if likes is not None and not 0 <= likes < 10**12:
        raise ValueError("点赞数无效")
    return dict(
        text=msg.strip(),
        key=field("评论编号", "rpid_str", "rpid", "comment_id", "id"),
        at=timestamp(field("时间", "发表时间", "ctime", "time", "published_at", "发布时间")),
        like=likes,
        topic=str(field("主题", "topic") or "")[:40],
        emotion=field("情感", "sentiment"),
        parent=next(
            (
                str(item[k])
                for k in ("父评论", "parent", "parent_id", "root")
                if str(item.get(k) or "0") != "0"
            ),
            "0",
        ),
    )


def fetch(url, selector):
    parts = urlsplit(url)
    host = (parts.hostname or "").lower().rstrip(".")
    if not host or parts.scheme not in {"http", "https"} or parts.username or parts.password:
        raise ValueError("请填写有效 HTTP(S) 网页地址")
    if any(host == h or host.endswith("." + h) for h in ["bilibili.com", "b23.tv", "bilibili.tv"]):
        raise ValueError("请通过新建采集中的网页链接读取 B 站视频或动态，或使用评论文件。")
    with httpx.stream(
        "GET",
        url,
        headers={"User-Agent": "DataScopeDesktop/0.1"},
        timeout=12,
        follow_redirects=False,
    ) as resp:
        resp.raise_for_status()
        data = bytearray()
        for chunk in resp.iter_bytes(65536):
            data.extend(chunk)
            if len(data) > MAX_BYTES:
                raise ValueError("网页超过 8 MiB")
    return read_payload(bytes(data), "html", selector)
