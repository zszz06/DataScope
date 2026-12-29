"""One-shot, user-controlled import from the video page. No desktop bridge or saved profile."""

import json

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from .bilibili import VIDEO, bili_url, parse_replies
from .sources import MAX_BYTES

# Only collect rendered threads, never account data, cookies or hidden reply lists.
READ = """
(() => {
 const list=document.querySelector('bili-comments')?.shadowRoot
 if(!list) return ''
 if(!list.querySelector('#contents')) {
    if(!window.__dsScrolled){
        document.querySelector('bili-comments').scrollIntoView({block:'start'})
        window.__dsScrolled=true
    }
    return ''
 }
 if(list.querySelector('#limit-mask')?.getClientRects().length) return 'login'
 const nodes=[...list.querySelectorAll('bili-comment-thread-renderer')]
 function comment(el) {
    const d=el.data
    if((!el.getClientRects().length && !el.shadowRoot?.querySelector('#comment')?.getClientRects().length) || !d?.content?.message) return null
    return {type:d.type,oid:String(d.oid_str||d.oid),rpid_str:d.rpid_str,
      root:String(d.root_str||d.root||0),parent:String(d.parent_str||d.parent||0),
      ctime:d.ctime,like:d.like,content:{message:d.content.message}}
 }
 const results=[]
 for(const el of nodes.slice(-1500)){
    const item=comment(el)
    if(!item || !item.rpid_str || item.root!=='0' || item.parent!=='0') continue
    const sub=el.shadowRoot?.querySelector('bili-comment-replies-renderer')?.shadowRoot
    item.replies=[...sub?.querySelectorAll('bili-comment-reply-renderer')||[]]
        .map(comment).filter(r=>r?.rpid_str && r.root===item.rpid_str)
    results.push(item)
 }
 return JSON.stringify(results)
})()
"""


class VideoPage(QWebEnginePage):
    def acceptNavigationRequest(self, url, kind, main):
        if not main:
            return url.scheme() in ("https", "about", "blob")
        try:
            return url.scheme() == "https" and bili_url(url.toString()) == self.target
        except ValueError:
            return False

    def javaScriptConsoleMessage(self, *args):
        pass


class VideoReader(QDialog):
    def __init__(self, parent, thread, goal):
        super().__init__(parent)
        self.thread = thread
        self.rows = {}
        self.goal = goal
        self.reading = False
        self.setWindowTitle("DataScope · 从 B 站视频页补充一级评论")
        self.resize(1120, 760)
        layout = QVBoxLayout(self)
        tip = QLabel(
            f"www.bilibili.com/video/{thread['bvid']}　请在下方官方页面登录后，滚动到评论区。仅本次使用，关闭即清除会话。"
        )
        tip.setWordWrap(True)
        layout.addWidget(tip)
        self.profile = QWebEngineProfile(self)
        self.profile.downloadRequested.connect(lambda download: download.cancel())
        self.view = QWebEngineView(self)
        page = VideoPage(self.profile, self.view)
        page.target = VIDEO + thread["bvid"]
        page.setAudioMuted(True)
        self.view.setPage(page)
        layout.addWidget(self.view)
        bar = QHBoxLayout()
        self.status = QLabel("等待页面加载。请只在有权采集时使用。")
        self.status.setWordWrap(True)
        bar.addWidget(self.status, 1)
        locate = QPushButton("定位评论区")
        locate.clicked.connect(
            lambda: self.view.page().runJavaScript(
                "document.querySelector('bili-comments')?.scrollIntoView({block:'start'})"
            )
        )
        bar.addWidget(locate)
        reload = QPushButton("刷新网页")
        reload.clicked.connect(self.view.reload)
        bar.addWidget(reload)
        self.save = QPushButton("合并并重新采样")
        self.save.setEnabled(False)
        self.save.clicked.connect(self.accept)
        bar.addWidget(self.save)
        cancel = QPushButton("取消")
        cancel.clicked.connect(self.reject)
        bar.addWidget(cancel)
        layout.addLayout(bar)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.read)
        self.timer.start(1600)
        self.finished.connect(lambda _: self.timer.stop())
        self.view.load(QUrl(page.target + "/"))
        self.view.loadFinished.connect(
            lambda _: self.view.page().runJavaScript(
                "document.querySelector('video')?.pause();document.querySelector('bili-comments')?.scrollIntoView()"
            )
        )

    def read(self):
        if not self.reading:
            self.reading = True
            self.view.page().runJavaScript(READ, self.receive)

    def receive(self, raw):
        self.reading = False
        if not self.isVisible() or not raw:
            return
        if raw == "login":
            self.status.setText("当前页面限制游客查看。请在网页中登录。若已登录，请点刷新网页。")
            return
        try:
            if not isinstance(raw, str) or len(raw.encode()) > MAX_BYTES:
                raise ValueError("本页数据量过大，请缩小范围。")
            items = json.loads(raw)
            if not items:
                self.status.setText("请向下滚动，等待评论加载。")
                return
            data = {"code": 0, "data": {"replies": items}}
            rows, _ = parse_replies(data, self.thread, allow_empty=True)
            self.rows.update((r["id"], r) for r in rows)
            if len(self.rows) > 10000:
                raise ValueError("已超出单次读取范围，请重新打开。")
        except (ValueError, TypeError, AttributeError):
            self.timer.stop()
            self.save.setEnabled(False)
            self.status.setText("评论内容不匹配或超出范围，已停止读取。请取消后重试。")
            return
        n = sum(r["parent"] == "0" for r in self.rows.values())
        self.save.setEnabled(bool(n))
        target = f"目标 {self.goal} 条，" if self.goal else ""
        self.status.setText(
            f"已读取一级 {n} 条，随附回复 {len(self.rows) - n} 条。{target}建议多加载一些供去重抽样。"
        )
