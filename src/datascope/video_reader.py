"""Isolated Bilibili browser session for bounded, automatic video pagination."""

from concurrent.futures import Future, InvalidStateError

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QDialog, QLabel, QVBoxLayout

from .bilibili import VIDEO, AccessDenied, bili_url
from .video_pool import VideoPool

LOGIN = "https://passport.bilibili.com/login?gourl=https%3A%2F%2Fwww.bilibili.com%2F"

# Only collect rendered threads, never account data, cookies or hidden reply lists.
READ = """
(() => {
 document.querySelector('video')?.pause()
 const host=document.querySelector('bili-comments')
 const list=host?.shadowRoot
 if(!list?.querySelector('#contents')) {
    const anchor=list?.querySelector('#continuations .trigger')||host||document.querySelector('#comment')
    if(anchor) anchor.scrollIntoView({block:'center',behavior:'instant'})
    else if(document.readyState==='complete') window.scrollTo(0,window.innerHeight)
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


ADVANCE = """
(() => {
 const list=document.querySelector('bili-comments')?.shadowRoot
 const nodes=list?.querySelectorAll('bili-comment-thread-renderer')
 const next=list?.querySelector('#continuations .trigger') || nodes?.[nodes.length-1]
 next?.scrollIntoView({block:'center',behavior:'instant'})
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


class LoginPage(QWebEnginePage):
    def acceptNavigationRequest(self, url, kind, main):
        if not main:
            return url.scheme() in ("https", "about", "blob")
        if url.scheme() != "https":
            return False
        if url.host() == "www.bilibili.com" and url.path() in ("", "/"):
            QTimer.singleShot(0, self.dialog.accept)
            return False
        return url.host() == "passport.bilibili.com"

    def javaScriptConsoleMessage(self, *args):
        pass


class VideoSession(QObject):
    """One off-the-record profile per instance. Only the GUI thread touches WebEngine."""

    start = Signal(object, object)
    progress = Signal(str)

    def __init__(self, parent):
        super().__init__(parent)
        self.window = parent
        self.profile = None
        self.view = None
        self.stopped = False
        self.dialog = None
        self.start.connect(self.begin, Qt.ConnectionType.QueuedConnection)

    def browser(self):
        if self.profile is None:
            self.profile = QWebEngineProfile(self)
            self.profile.downloadRequested.connect(lambda d: d.cancel())
        return self.profile

    def disconnect_account(self):
        if self.view or self.dialog:
            raise ValueError("请等待采集或登录结束。")
        if self.profile:
            self.profile.deleteLater()
            self.profile = None

    def login(self, callback):
        if self.view or self.dialog:
            raise ValueError("请等待采集或登录结束。")
        dialog = self.dialog = QDialog(self.window)
        dialog.setWindowTitle("DataScope · B 站官方登录")
        dialog.resize(1070, 700)
        layout = QVBoxLayout(dialog)
        layout.addWidget(
            QLabel(
                "passport.bilibili.com　登录成功后将自动继续。仅在本次运行中保留会话，退出应用后清除。"
            )
        )
        view = QWebEngineView(dialog)
        page = LoginPage(self.browser(), view)
        page.dialog = dialog
        view.setPage(page)
        layout.addWidget(view)

        def done(result):
            self.dialog = None
            page.deleteLater()
            dialog.deleteLater()
            callback(bool(result))

        dialog.finished.connect(done)
        dialog.open()
        view.load(QUrl(LOGIN))

    def fetch(self, thread, settings, initial):
        pool = VideoPool(thread, settings, initial)
        if pool.enough():
            return [], None
        if self.stopped:
            raise ValueError("客户端已退出。")
        result = Future()
        self.start.emit(pool, result)
        try:
            for _ in range(145):
                if self.stopped:
                    result.cancel()
                    raise ValueError("客户端已退出。")
                try:
                    return result.result(timeout=1)
                except TimeoutError:
                    if result.done():
                        raise
            raise TimeoutError
        except TimeoutError as exc:
            result.cancel()
            raise ValueError("等待自动分页超时。") from exc

    @Slot(object, object)
    def begin(self, pool, result):
        if result.cancelled():
            return
        if self.stopped or self.view or self.dialog:
            result.set_exception(ValueError("登录或自动采集正在进行，请稍后重试。"))
            return
        self.pool = pool
        self.result = result
        self.progress.emit("正在自动加载一级评论…")
        view = self.view = QWebEngineView()
        view.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
        view.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        view.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        view.resize(1200, 900)
        page = VideoPage(self.browser(), view)
        page.target = VIDEO + pool.thread["bvid"]
        page.setAudioMuted(True)
        view.setPage(page)
        # Bind each callback to its own view so a late reply cannot affect a new task.
        self.reading = False
        self.loading = 0
        self.reloaded = False
        self.timer = QTimer(view)
        self.timer.timeout.connect(lambda: self.poll(view))
        self.timer.start(1500)
        deadline = QTimer(view)
        deadline.setSingleShot(True)
        deadline.timeout.connect(lambda: self.finish(view, "等待超时"))
        deadline.start(120000)
        view.show()
        view.load(QUrl(page.target + "/"))

    def poll(self, view):
        if self.view is not view or self.reading:
            return
        self.reading = True
        view.page().runJavaScript(READ, lambda raw: self.receive(view, raw))

    def receive(self, view, raw):
        if self.view is not view:
            return
        self.reading = False
        if any(word in view.title() for word in ("验证码", "验证中心", "安全验证")):
            self.finish(view, error=AccessDenied("平台需要验证，自动翻页已停止。"))
            return
        if raw == "login":
            self.finish(view, "需要登录")
            return
        if not raw:
            self.loading += 1
            if (
                self.loading == 10
                and not self.reloaded
                and not self.pool.pages
                and view.title()
                and not any(s in view.title() for s in ("验证", "错误", "限制"))
            ):
                self.reloaded = True
                view.reload()
            if self.loading >= 24:
                self.finish(view, "等待超时")
            return
        self.loading = 0
        try:
            reason = self.pool.consume(raw)
            roots, replies = self.pool.counts
            self.progress.emit(f"自动分页 · 去重后一级 {roots} 条，回复 {replies} 条")
            if reason:
                self.finish(view, reason)
            else:
                view.page().runJavaScript(ADVANCE)
        except Exception as exc:
            self.finish(view, error=exc)

    def finish(self, view, reason="", error=None):
        if self.view is not view:
            return
        self.view = None
        self.timer.stop()
        view.stop()
        view.close()
        view.page().deleteLater()
        view.deleteLater()
        try:
            if error:
                self.result.set_exception(error)
            else:
                self.result.set_result(self.pool.report(reason))
        except InvalidStateError:
            pass
        self.pool = None
        self.progress.emit("")

    def shutdown(self):
        self.stopped = True
        if self.view:
            self.finish(self.view, error=ValueError("采集已终止。"))
