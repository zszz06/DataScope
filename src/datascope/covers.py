"""Read public Bilibili thumbnails without admitting remote content to the desktop page."""

import base64
import re
import ssl
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
from PySide6.QtGui import QImageReader

from .bilibili import AGENT, BV, VIDEO, video_thread


def picture_url(value):
    if not isinstance(value, str):
        return None
    try:
        parts = urlsplit(value)
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not re.fullmatch(
        r"i[0-9]+\.hdslb\.com", parts.netloc
    ):
        return None
    if not re.fullmatch(r"/bfs/[a-zA-Z0-9_/-]+\.(?:jpg|jpeg|png|webp)", parts.path, re.I):
        return None
    return f"https://{parts.netloc}{parts.path}"


def download(url):
    raw = bytearray()
    with httpx.stream(
        "GET",
        url,
        timeout=7,
        follow_redirects=False,
        verify=ssl.create_default_context(),
        headers={"User-Agent": AGENT, "Referer": "https://www.bilibili.com/"},
    ) as res:
        res.raise_for_status()
        for part in res.iter_bytes(65536):
            raw.extend(part)
            if len(raw) > 5 * 1024 * 1024:
                raise ValueError("封面过大")
    return raw


def thumbnail(raw):
    data = QBuffer()
    data.setData(QByteArray(bytes(raw)))
    data.open(QIODevice.OpenModeFlag.ReadOnly)
    reader = QImageReader(data)
    size = reader.size()
    if (
        bytes(reader.format()) not in (b"jpeg", b"png", b"webp")
        or not size.isValid()
        or size.isEmpty()
        or size.width() * size.height() > 18000000
    ):
        raise ValueError("封面格式无效")
    image = reader.read()
    if image.isNull():
        raise ValueError("封面不可读")
    image = image.scaled(
        320, 200, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
    )
    dest = QBuffer()
    dest.open(QIODevice.OpenModeFlag.WriteOnly)
    if not image.save(dest, "JPEG", 85):
        raise ValueError("封面转换失败")
    return bytes(dest.data())


def cover_data(cache: Path, bvid, pic=None):
    if not isinstance(bvid, str) or not re.fullmatch(BV, bvid):
        return ""
    try:
        path = cache / (bvid + ".jpg")
        if path.is_file() and 0 < path.stat().st_size <= 256 * 1024:
            jpg = path.read_bytes()
        else:
            url = picture_url(pic) or picture_url(video_thread(VIDEO + bvid).get("pic"))
            if not url:
                return ""
            jpg = thumbnail(download(url))
            cache.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_bytes(jpg)
            tmp.replace(path)
        return "data:image/jpeg;base64," + base64.b64encode(jpg).decode("ascii")
    except (httpx.HTTPError, OSError, ValueError):
        return ""
