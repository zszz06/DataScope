"""Public video and post comments. No login, cookie import or verification handling."""

import html as html_text
import json
import re
import ssl
import time
from collections import deque
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from bs4 import BeautifulSoup

from .sampling import Groups
from .sources import MAX_BYTES, extract_json, normalize, read_payload

API = "https://api.bilibili.com/x/v2/reply"
VIDEO = "https://www.bilibili.com/video/"
VIEW = "https://api.bilibili.com/x/web-interface/view"
SHORT = "https://b23.tv/"
BV = r"BV1[0-9A-Za-z]{9}"
AV = r"av[1-9][0-9]{0,18}"
AGENT = "DataScopeDesktop/0.9"


class AccessDenied(ValueError):
    """Stop scheduled reads when the platform requests verification or denies access."""


def bili_url(value):
    """Classify before any request. Preserve the case-sensitive BV payload."""
    value = value.strip()
    parts = urlsplit(value)
    host = (parts.hostname or "").lower().rstrip(".")
    if not parts.scheme and value[:2].lower() in ("bv", "av"):
        code = value
    elif host in {"www.bilibili.com", "m.bilibili.com", "bilibili.com", "b23.tv"}:
        if (
            parts.scheme not in {"http", "https"}
            or parts.username is not None
            or parts.port is not None
        ):
            raise ValueError("请填写标准 B 站视频或动态链接。")
        if host == "b23.tv":
            if not re.fullmatch(r"/[A-Za-z0-9]{1,32}/?", parts.path):
                raise ValueError("请粘贴视频完整链接或 BV 号。")
            return SHORT + parts.path.strip("/")
        match = re.fullmatch(r"/video/([^/]+)/?", parts.path)
        if not match:
            return opus_url(value)
        code = match[1]
    else:
        return opus_url(value)
    if code[:2].lower() in ("bv", "av"):
        code = ("BV" if code[:2].lower() == "bv" else "av") + code[2:]
    if not re.fullmatch(f"{BV}|{AV}", code):
        raise ValueError("视频编号无效，请检查 BV 号的大小写和长度，或粘贴完整视频链接。")
    return VIDEO + code


def resolve_short(url):
    # Inspect only the first Location. Never visit an arbitrary redirection target.
    if not url.startswith(SHORT) or bili_url(url) != url:
        raise ValueError("短链接无效。")
    try:
        with httpx.stream(
            "GET",
            url,
            timeout=10,
            follow_redirects=False,
            headers={"User-Agent": AGENT},
            verify=ssl.create_default_context(),
        ) as res:
            if res.is_redirect:
                target = bili_url(res.headers.get("location", ""))
                if target and target.startswith(VIDEO):
                    return target
    except httpx.HTTPError as exc:
        raise ValueError("无法读取分享链接，请粘贴 BV 号或完整视频链接。") from exc
    raise ValueError("短链接没有直接指向 B 站视频，请粘贴完整视频链接或 BV 号。")


def video_thread(url):
    """Resolve a public video to its verified BV identifier and comment thread."""
    if url.startswith(SHORT):
        url = resolve_short(url)
    if not url.startswith(VIDEO) or bili_url(url) != url:
        raise ValueError("视频地址无效。")
    code = url.removeprefix(VIDEO)
    params = {"bvid": code} if code.startswith("BV") else {"aid": code[2:]}
    payload = _request(url, VIEW, params)
    if not isinstance(payload, dict) or payload.get("code") != 0:
        raise ValueError("视频不可用或平台未提供视频信息，请检查 BV 号或稍后再试。")
    data = payload.get("data")
    if not isinstance(data, dict):
        raise ValueError("未获取到视频信息。")
    bvid, aid = str(data.get("bvid")), str(data.get("aid"))
    if (
        not re.fullmatch(BV, bvid)
        or not re.fullmatch(AV, "av" + aid)
        or code not in (bvid, "av" + aid)
    ):
        raise ValueError("视频编号与平台返回结果不匹配，已停止采集。")
    title = data.get("title")
    return {
        "type": 1,
        "oid": aid,
        "bvid": bvid,
        "pic": data.get("pic") if isinstance(data.get("pic"), str) else None,
        "title": (title.strip()[:60] if isinstance(title, str) else "") or bvid,
    }


def opus_url(url):
    parts = urlsplit(url)
    host = (parts.hostname or "").lower().rstrip(".")
    domains = ("bilibili.com", "b23.tv", "bilibili.tv")
    if not any(host == d or host.endswith("." + d) for d in domains):
        return None
    if parts.scheme not in {"http", "https"} or parts.username is not None or parts.port:
        raise ValueError("请使用标准 B 站动态链接")
    routes = {
        "www.bilibili.com": r"/opus/([1-9]\d{0,19})/?",
        "bilibili.com": r"/opus/([1-9]\d{0,19})/?",
        "t.bilibili.com": r"/([1-9]\d{0,19})/?",
    }
    match = host in routes and re.fullmatch(routes[host], parts.path)
    if not match:
        raise ValueError("请使用 B 站视频链接、BV 号、/opus/ 动态或 t.bilibili.com 动态链接。")
    return "https://www.bilibili.com/opus/" + match[1]


def thread_info(html):
    if len(html.encode()) > MAX_BYTES:
        raise ValueError("动态页面过大")
    doc = BeautifulSoup(html, "html.parser")
    title = doc.title.get_text(strip=True) if doc.title else ""
    if "验证码" in title or "验证中心" in title:
        raise ValueError("B 站要求验证。已停止读取，可改用有权使用的评论文件。")
    threads = {}
    for script in doc.find_all("script"):
        for m in re.finditer(r'"basic"\s*:\s*(?=\{)', script.string or ""):
            try:
                obj, _ = json.JSONDecoder().raw_decode(script.string[m.end() :])
            except ValueError:
                continue
            kind, oid = obj.get("comment_type"), str(obj.get("comment_id_str", ""))
            if type(kind) is int and 0 < kind < 1000 and re.fullmatch(r"[1-9]\d{0,19}", oid):
                threads[kind, oid] = {
                    "type": kind,
                    "oid": oid,
                    "title": title.split(" - 哔哩哔哩")[0][:60],
                }
    if len(threads) == 1:
        return next(iter(threads.values()))
    if threads:
        raise ValueError("页面包含多个评论区，无法确认来源，请使用原动态链接。")
    raise ValueError("未能识别此动态的评论区。请检查链接或改用评论文件。")


def root_sections(data):
    """Merge separate public sections, keeping the ordinary list first."""
    items = list(data.get("replies") or [])
    for field in ("top_replies", "hots"):
        if isinstance(data.get(field), list):
            items.extend(data[field])
    upper = data.get("upper")
    if isinstance(upper, dict) and isinstance(upper.get("top"), dict) and upper["top"].get("rpid"):
        items.append(upper["top"])
    top = data.get("top")
    if isinstance(top, dict):
        items.extend(r for r in top.values() if isinstance(r, dict) and r.get("rpid"))
    return items


def parse_replies(payload, thread, *, children=False, allow_empty=False):
    if not isinstance(payload, dict) or payload.get("code") != 0:
        raise AccessDenied("B 站暂未开放本次请求，请稍后再试或导入评论文件。")
    data = payload.get("data")
    if not isinstance(data, dict):
        raise ValueError("本次没有返回公开评论，未写入数据。")
    items = data.get("replies") if children else root_sections(data)
    if not items:
        raise ValueError("本次没有返回公开评论，未写入数据。")
    rows = {}
    for item in extract_json(items):
        if str(item.get("oid")) != thread["oid"] or item.get("type") != thread["type"]:
            raise ValueError("返回内容与目标评论区不匹配，已取消保存。")
        key = str(item.get("rpid_str") or item.get("rpid") or "")
        message = (item.get("content") or {}).get("message")
        if not key.isdecimal() or not isinstance(message, str):
            continue
        message = html_text.unescape(message)
        body = re.sub(r"(?:回复\s*)?@[^\s:：]+\s*[:：]?", " ", message).strip()
        if body and key not in rows:
            rows[key] = {
                "id": key,
                "text": body,
                "time": item.get("ctime"),
                "like": item.get("like"),
                "parent": str(item["parent"])
                if str(item.get("parent") or 0) != "0"
                else str(item.get("root") or 0),
            }
            if rows[key]["parent"] == "0" and type(item.get("rcount")) is int:
                rows[key]["replyCount"] = item["rcount"]
    if not rows and not allow_empty:
        raise ValueError("没有可保存的评论正文")
    total = (data.get("page") or {}).get("acount")
    return list(rows.values()), total if type(total) is int and total >= 0 else None


def _request(url, endpoint, params):
    if bili_url(url) != url or url.startswith(SHORT):
        raise ValueError("B 站来源地址无效")
    try:
        with httpx.stream(
            "GET",
            endpoint,
            params=params,
            timeout=15,
            follow_redirects=False,
            verify=ssl.create_default_context(),
            headers={"User-Agent": AGENT, "Referer": url},
        ) as response:
            if response.status_code in (401, 403, 412, 429):
                raise AccessDenied("B 站限制访问，请稍后手动检查。")
            response.raise_for_status()
            raw = bytearray()
            for chunk in response.iter_bytes(65536):
                raw.extend(chunk)
                if len(raw) > MAX_BYTES:
                    raise ValueError("评论页超过 8 MiB")
        payload = json.loads(raw)
    except (httpx.HTTPError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ValueError("无法读取 B 站公开数据，请检查网络或稍后再试。") from exc
    return payload


def fetch_replies(url, thread):
    params = {"type": thread["type"], "oid": thread["oid"], "pn": 1, "ps": 20, "sort": 2}
    return parse_replies(_request(url, API, params), thread)


def expand_pool(url, thread, rows, *, budget=12, reply_goal=None, fill_to=None, keep_partial=False):
    """Round-robin across available public root threads with a per-run page budget."""
    roots = [r["id"] for r in rows if r["parent"] == "0" and r.get("replyCount") != 0]
    queue = deque((root, 1) for root in roots)
    seen = {str(r["id"]): r for r in rows}
    groups = Groups()
    primary = set()
    if reply_goal is not None:
        for row in seen.values():
            item = normalize(row)
            if item:
                group = groups.add(item)
                if item["parent"] == "0":
                    primary.add(group)
    if fill_to is not None and reply_goal is not None:
        reply_goal = max(reply_goal, fill_to - len(primary))
    warning = ""
    pages = 0
    started = time.monotonic()

    def enough():
        return reply_goal is not None and len(groups.members) - len(primary) >= reply_goal

    while queue and pages < budget and time.monotonic() - started < max(30, 2 * budget):
        if enough():
            break
        root, pn = queue.popleft()
        params = {"type": thread["type"], "oid": thread["oid"], "root": root, "pn": pn, "ps": 20}
        time.sleep(0.6)
        try:
            payload = _request(url, API + "/reply", params)
            if not isinstance(payload, dict) or payload.get("code") != 0:
                raise AccessDenied("平台未返回公开回复，已停止展开。")
            data = payload.get("data") or {}
            pages += 1
            if not data.get("replies"):
                continue
            page = data.get("page") or {}
            if page.get("num") != pn or any(
                str(item.get("root")) != root for item in data["replies"]
            ):
                raise ValueError("回复分页与目标不符")
            children, _ = parse_replies(payload, thread, children=True, allow_empty=True)
        except AccessDenied as exc:
            if not keep_partial:
                raise
            warning = str(exc)
            break
        except ValueError as exc:
            raise ValueError("展开楼中楼已停止，可取消展开后重新预览。" + str(exc)) from exc
        before = len(seen)
        for r in children:
            if str(r["id"]) not in seen:
                seen[str(r["id"])] = r
                if reply_goal is not None and (item := normalize(r)):
                    groups.add(item)
        if pn * (page.get("size") or 20) < (page.get("count") or 0) and (
            pn == 1 or len(seen) > before
        ):
            queue.append((root, pn + 1))
    meta = {
        "pages": pages,
        "limited": bool(queue) and not warning and not enough(),
        "roots": len(roots),
    }
    if warning:
        meta["warning"] = warning
    return list(seen.values()), meta


def page_budget(limit, baseline):
    # Scale only for an explicit large request. Always bound time and page count.
    return min(60, max(baseline, ((limit or 0) + 19) // 20 + 2))


def widen_roots(url, thread, rows, *, budget=10):
    """Use independent page histories so a shared hot item cannot stop another sort."""
    known = {str(r["id"]): r for r in rows}
    queue = deque([(0, 1), (2, 2), (1, 1)])
    pages = 1
    empty = repeated = 0
    counts = []
    started = time.monotonic()
    initial = {r["id"] for r in rows if r["parent"] == "0"}
    visited = {0: set(), 1: set(), 2: initial.copy()}
    while queue and pages < budget and time.monotonic() - started < max(22, 2 * budget):
        order, pn = queue.popleft()
        time.sleep(0.6)
        payload = _request(
            url,
            API,
            {"type": thread["type"], "oid": thread["oid"], "pn": pn, "ps": 20, "sort": order},
        )
        if not isinstance(payload, dict) or payload.get("code") != 0:
            raise AccessDenied("平台停止提供更多一级评论，请稍后手动检查。")
        data = payload.get("data") or {}
        pages += 1
        counts.append({"sort": order, "pn": pn, "new": 0})
        if not data.get("replies"):
            empty += 1
            continue
        page = data.get("page") or {}
        if page.get("num", pn) != pn:
            repeated += 1
            continue
        more, _ = parse_replies(payload, thread, allow_empty=True)
        if not more:
            empty += 1
            continue
        counts[-1]["new"] = sum(r["parent"] == "0" and r["id"] not in known for r in more)
        for row in more:
            known.setdefault(row["id"], row)
        ids = {r["id"] for r in more if r["parent"] == "0"}
        if not ids - visited[order]:
            repeated += 1
            continue
        visited[order].update(ids)
        size = page.get("size") or 20
        count = page.get("count") or page.get("acount")
        has_next = pn * size < count if count else len(data["replies"]) >= size
        if has_next:
            queue.append((order, pn + 1))
    return list(known.values()), {
        "pages": pages,
        "limited": bool(queue),
        "initial": len(initial),
        "online": sum(r["parent"] == "0" for r in known.values()),
        "emptyPages": empty,
        "repeatPages": repeated,
        "checks": counts,
    }


def supplement_roots(rows, path, thread):
    """Use only root comments from an export explicitly selected for this source."""
    file = Path(path)
    if file.suffix.lower() not in (".csv", ".json") or not file.is_file():
        raise ValueError("请重新选择同一评论区的 CSV 或 JSON 文件。")
    if file.stat().st_size > MAX_BYTES:
        raise ValueError("一级评论文件超过 8 MiB")
    items = read_payload(file.read_bytes(), file.suffix[1:].lower())
    existing = {str(r["id"]) for r in rows}
    extra = []
    for item in items:
        if item.get("oid") is not None and str(item["oid"]) != thread["oid"]:
            raise ValueError("补充文件的评论区编号不匹配，未导入。")
        r = normalize(item)
        if not r or r["parent"] != "0" or str(item.get("root") or "0") != "0":
            continue
        key = str(r["key"] or "")
        if not key:
            raise ValueError("补充一级评论必须包含评论编号，避免重复加权。")
        if key in existing:
            continue
        existing.add(key)
        extra.append(
            {"id": key, "parent": "0", "time": r["at"], "text": r["text"], "like": r["like"]}
        )
    return [*rows, *extra], len(extra)


def collect_bili(url, thread, settings, fetch, expand_replies, *, video_fetch=None):
    if url.startswith(VIDEO) and (
        thread.get("type") != 1 or thread.get("bvid") != url.removeprefix(VIDEO)
    ):
        raise ValueError("视频与评论区信息不匹配，请重新创建任务。")
    rows, total = fetch(url, thread)
    info = {"thread": thread, "total": total}
    limit = settings.get("limit")
    pct = settings.get("rootPct")
    auto = video_fetch and url.startswith(VIDEO) and settings.get("widen") and pct != 0
    # Load primary comments before spending the request budget on nested replies.
    scan = None
    if auto:
        extra, scan = video_fetch(thread, settings, rows)
        if scan:
            info["videoPage"] = scan
        rows = [*rows, *extra]
    if settings.get("widen") and (not auto or (scan and not scan.get("roots"))):
        rows, info["rootScan"] = widen_roots(url, thread, rows, budget=page_budget(limit, 10))
    if settings.get("expand") and pct != 100:
        params = {"budget": page_budget(limit, 12)}
        if scan and scan.get("roots"):
            params["keep_partial"] = True
            if limit and pct is not None:
                target = (limit * pct + 50) // 100
                params["reply_goal"] = limit - target
                if settings.get("fill"):
                    params["fill_to"] = limit
        rows, info["expansion"] = expand_replies(url, thread, rows, **params)
    if settings.get("supplement"):
        rows, info["localRoots"] = supplement_roots(rows, settings["supplement"], thread)
    return rows, info
