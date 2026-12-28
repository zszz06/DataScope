"""Read only the canonical opus HTML in a separate, script-free Qt profile."""

from PySide6.QtCore import QObject, QTimer, QUrl
from PySide6.QtWebEngineCore import (
    QWebEnginePage,
    QWebEngineProfile,
    QWebEngineSettings,
    QWebEngineUrlRequestInterceptor,
)

from .bilibili import thread_info


class DocumentOnly(QWebEngineUrlRequestInterceptor):
    def __init__(self, url, parent):
        super().__init__(parent)
        self.url = url

    def interceptRequest(self, request):
        if request.requestUrl() != self.url:
            request.block(True)


class OpusReader(QObject):
    def __init__(self, parent, url, callback):
        super().__init__(parent)
        self.callback = callback
        self.profile = QWebEngineProfile(self)
        target = QUrl(url)
        self.guard = DocumentOnly(target, self.profile)
        self.profile.setUrlRequestInterceptor(self.guard)
        self.page = QWebEnginePage(self.profile, self)
        self.page.settings().setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, False)
        self.page.loadFinished.connect(self.loaded)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(lambda: self.finish(None, "动态加载超时，请稍后重试。"))
        self.timer.start(18000)
        self.page.load(target)

    def loaded(self, ok):
        if ok:
            self.page.toHtml(self.parse)
        else:
            self.finish(None, "无法打开该动态，请检查链接和网络。")

    def parse(self, html):
        if not self.callback:
            return
        try:
            meta = thread_info(html)
        except ValueError as exc:
            self.finish(None, str(exc))
        else:
            self.finish(meta, None)

    def finish(self, meta, error):
        if self.callback:
            self.timer.stop()
            callback, self.callback = self.callback, None
            self.page.deleteLater()
            self.deleteLater()
            callback(meta, error)
