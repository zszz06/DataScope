"""DataScope desktop host. All storage and network requests run on a single worker."""

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from datascope.bilibili import bili_url
from datascope.service import Service

# isort: split
from PySide6.QtCore import Property, QObject, QStandardPaths, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QPalette
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QLabel,
    QMenu,
    QMessageBox,
    QSystemTrayIcon,
    QWidget,
)

from datascope.covers import cover_data
from datascope.login_storage import local_data
from datascope.opus_reader import OpusReader
from datascope.projects import record_export
from datascope.video_reader import VideoSession

WEB = Path(__file__).parent / "web"


def source_link(value):
    if not isinstance(value, str) or len(value) > 8192 or any(ord(c) < 32 for c in value):
        raise ValueError("无效来源链接。")
    url = QUrl(value, QUrl.ParsingMode.StrictMode)
    if (
        not url.isValid()
        or url.scheme() not in ("http", "https")
        or not url.host()
        or url.userInfo()
    ):
        raise ValueError("仅支持 HTTP 或 HTTPS 来源链接。")
    return url


class Page(QWebEnginePage):
    def acceptNavigationRequest(self, url, kind, main):
        return url == QUrl.fromLocalFile(str(WEB / "index.html"))

    def javaScriptConsoleMessage(self, level, message, line, source):
        if level == QWebEnginePage.JavaScriptConsoleMessageLevel.ErrorMessageLevel:
            self.parent().errors.append(f"{source}:{line} {message}")


class Bridge(QObject):
    answer = Signal(int, str)
    monitored = Signal(int)
    videoProgress = Signal(str)

    def __init__(self, window, service):
        super().__init__(window)
        self.window = window
        self.service = service
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.images = ThreadPoolExecutor(max_workers=1)
        self.pdf_stores = {}
        self.cache = local_data() / "Covers"
        self.monitor = QTimer(self)
        self.monitor.timeout.connect(self.poll)
        self.monitor.start(30000)
        self.job = None
        self.videos = VideoSession(window)
        self.videos.progress.connect(self.videoProgress)
        self.service.video_fetch = self.videos.fetch

    def poll(self):
        if self.videos.dialog:
            return
        if self.job is None or self.job.done():
            self.job = self.executor.submit(self.monitor_once)

    def monitor_once(self):
        if self.service.store:
            n = self.service.call("tick", {})
            if n:
                self.monitored.emit(n)

    @Property(bool, constant=True)
    def openResults(self):
        return self.window.open_results

    @Property(bool, constant=True)
    def openTasks(self):
        return self.window.open_tasks

    @Property(bool, constant=True)
    def openCloud(self):
        return self.window.open_cloud

    @Slot(bool)
    def surfaceTheme(self, dark):
        self.window.set_surface_theme(dark)

    @Slot(int, int)
    def viewportReady(self, width, height):
        # Chromium rounds CSS pixels independently at fractional Windows scaling.
        if (
            self.window.transition.isActive()
            and abs(width - self.window.width()) <= 2
            and abs(height - self.window.height()) <= 2
        ):
            # Let the submitted frame reach Qt's compositor before releasing the cover.
            self.window.transition.start(24)

    @Slot(int, str, str)
    def request(self, num, op, raw):
        p = json.loads(raw)
        if op == "web" and not p.get("ticket"):
            try:
                url = bili_url(p["url"])
            except ValueError as exc:
                self.answer.emit(num, json.dumps({"error": str(exc)}))
                return
            if url and "/opus/" in url:

                def resolved(thread, error):
                    if error:
                        self.answer.emit(num, json.dumps({"error": error}))
                    else:
                        p["thread"] = thread
                        self.executor.submit(self.handle, num, op, p)

                OpusReader(self, url, resolved)
                return
        if op == "cover":
            self.images.submit(self.handle, num, op, p)
            return
        if op in ("copySource", "openSource"):
            try:
                url = source_link(p.get("url"))
                if op == "copySource":
                    QApplication.clipboard().setText(p["url"])
                elif not QDesktopServices.openUrl(url):
                    raise ValueError("无法打开默认浏览器。")
                self.answer.emit(num, '{"result":true}')
            except ValueError as exc:
                self.answer.emit(num, json.dumps({"error": str(exc)}))
            return
        if op == "biliState":
            self.answer.emit(
                num,
                json.dumps(
                    {
                        "result": {
                            "saved": self.videos.storage.marker.is_file(),
                            "current": self.videos.signed_in,
                        }
                    }
                ),
            )
            return
        if op in ("biliLogin", "biliLogout"):
            try:
                if op == "biliLogin":
                    self.videos.login(
                        lambda ok, error: self.answer.emit(
                            num, json.dumps({"result": ok, "error": error})
                        ),
                        p.get("remember") is True,
                    )
                else:
                    self.videos.disconnect_account()
                    self.answer.emit(num, '{"result":true}')
            except Exception as exc:
                self.answer.emit(num, json.dumps({"error": str(exc)}))
            return
        if op == "openFolder":
            target = (
                self.service.library.root
                if p.get("root")
                else Path(self.service.config["workspace"])
            )
            try:
                if p.get("folder"):
                    target = self.service.library.resolve(p["folder"])
                elif p.get("group"):
                    target = self.service.library.destination(p["group"])
                elif p.get("root"):
                    target.mkdir(exist_ok=True, parents=True)
                if not target.is_dir() or not QDesktopServices.openUrl(
                    QUrl.fromLocalFile(str(target))
                ):
                    raise OSError()
                self.answer.emit(num, '{"result":true}')
            except (OSError, ValueError):
                self.answer.emit(num, '{"error":"无法打开该目录"}')
            return
        if op == "chooseRoots":
            path = QFileDialog.getOpenFileName(
                self.window, "选择同一评论区的一级评论文件", "", "评论文件 (*.json *.csv)"
            )[0]
            self.answer.emit(num, json.dumps({"result": path}))
            return
        if op in {"workspace", "import", "export"}:
            if op == "workspace":
                path = QFileDialog.getExistingDirectory(
                    self.window, "选择任务总目录" if p["mode"] == "root" else "选择本地工作区目录"
                )
            elif op == "import":
                path = QFileDialog.getOpenFileName(
                    self.window, "导入评论", "", "评论文件 (*.json *.csv *.html)"
                )[0]
            else:
                name = Path(p["name"]).name
                if Path(name).suffix.lower() not in (".json", ".md", ".csv", ".html"):
                    self.answer.emit(num, '{"error":"文件格式不支持"}')
                    return
                store = self.service.store
                if store:
                    name = str(store.folder / name)
                path = QFileDialog.getSaveFileName(self.window, "另存为", name)[0]
                p["store"] = store
            if not path:
                self.answer.emit(num, '{"cancel":true}')
                return
            p["path"] = path
        if op == "print":
            path = QFileDialog.getSaveFileName(
                self.window,
                "导出 PDF",
                str(Path(self.service.config["workspace"]) / "DataScope.pdf"),
                "PDF (*.pdf)",
            )[0]
            if path:
                self.pdf_stores[Path(path)] = self.service.store
                self.window.page().printToPdf(path)
            self.answer.emit(num, "{}")
            return
        self.executor.submit(self.handle, num, op, p)

    def handle(self, num, op, p):
        try:
            if op == "cover":
                value = cover_data(self.cache, p.get("bvid"), p.get("pic"))
            elif op == "export":
                path = Path(p["path"])
                path.write_text(p["body"], encoding="utf-8", newline="")
                value = record_export(p["store"], path)
            else:
                value = self.service.call(op, p)
            reply = json.dumps({"result": value}, ensure_ascii=False)
        except Exception as e:
            reply = json.dumps({"error": str(e)[:350] or type(e).__name__})
        self.answer.emit(num, reply)


class Window(QWidget):
    def __init__(self, service, open_results=False, open_cloud=False, open_tasks=False):
        super().__init__()
        self.open_results = open_results
        self.open_cloud = open_cloud
        self.open_tasks = open_tasks
        self.errors = []
        self.setWindowTitle("DataScope · 评论分析工作台")
        self.resize(1310, 855)
        self.setMinimumSize(810, 560)
        self.setWindowIcon(QIcon(str(WEB / "icon.svg")))
        self.view = QWebEngineView(self)
        self.view.setPage(Page(self))
        self.view.setGeometry(self.rect())
        self.setFocusProxy(self.view)
        self.setAutoFillBackground(True)
        self.set_surface_theme(service.config.get("theme") == "深色")
        self._expanded = False
        self.freeze = QLabel(self)
        self.freeze.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.freeze.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.freeze.setAutoFillBackground(True)
        self.freeze.hide()
        self.transition = QTimer(self)
        self.transition.setSingleShot(True)
        self.transition.timeout.connect(self.finish_transition)
        self.view.settings().setAttribute(
            QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, False
        )
        self.channel = QWebChannel(self.page())
        self.bridge = Bridge(self, service)
        self.channel.registerObject("desktop", self.bridge)
        self.page().setWebChannel(self.channel)
        self.tray = QSystemTrayIcon(self.windowIcon(), self)
        self.menu = QMenu()
        self.menu.addAction("打开 DataScope", self.restore)
        self.menu.addAction("退出", QApplication.quit)
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self.restore)
        self.page().pdfPrintingFinished.connect(self.print_finished)
        self.view.load(QUrl.fromLocalFile(str(WEB / "index.html")))

    def page(self):
        return self.view.page()

    def set_surface_theme(self, dark):
        color = QColor("#1b2330" if dark else "#f3f6fb")
        palette = self.palette()
        palette.setColor(QPalette.ColorRole.Window, color)
        self.setPalette(palette)
        self.page().setBackgroundColor(color)

    def resizeEvent(self, event):
        # Keep the existing web surface intact until the new viewport is composed.
        # Ordinary dragging must not trigger readbacks. Only keep one frame in RAM.
        expanded = self.isMaximized() or self.isFullScreen()
        if (
            expanded != self._expanded
            and event.oldSize().isValid()
            and self.view.isVisible()
            and not self.isMinimized()
        ):
            if self.freeze.isHidden():
                self.freeze.setPixmap(self.view.grab())
            self.freeze.setGeometry(self.rect())
            self.freeze.raise_()
            self.freeze.show()
            self.transition.start(250)
        self._expanded = expanded
        self.view.setGeometry(self.rect())
        super().resizeEvent(event)

    def finish_transition(self):
        if not self.freeze.isHidden():
            self.transition.stop()
            self.freeze.hide()
            self.freeze.clear()

    def print_finished(self, path, ok):
        store = self.bridge.pdf_stores.pop(Path(path), None)
        if ok and store:
            self.bridge.executor.submit(record_export, store, path)
        QMessageBox.information(self, "PDF", "导出成功" if ok else "导出失败")

    def restore(self, *args):
        self.showNormal()
        self.activateWindow()

    def closeEvent(self, event):
        if self.bridge.service.config["tray"] and QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.show()
            self.hide()
            event.ignore()
        else:
            event.accept()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--home", type=Path)
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--results", action="store_true")
    parser.add_argument("--cloud", action="store_true")
    parser.add_argument("--tasks", action="store_true")
    args = parser.parse_args()
    app = QApplication(sys.argv[:1])
    app.setApplicationName("DataScope")
    base = args.home or Path(
        QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
    )
    try:
        service = Service(base)
        window = Window(service, args.results, args.cloud, args.tasks)
    except Exception as err:
        QMessageBox.critical(None, "DataScope", str(err))
        return 1
    if args.smoke:

        def finish(result):
            path = base / "smoke.json"
            path.write_text(
                json.dumps({"result": result, "errors": window.errors}, ensure_ascii=False),
                encoding="utf8",
            )
            app.exit(0 if result and not window.errors else 1)

        def poll():
            window.page().runJavaScript(
                "window.smokeReady===true",
                lambda ok: (
                    window.page().runJavaScript("checkViews()", finish)
                    if ok
                    else QTimer.singleShot(400, poll)
                ),
            )

        QTimer.singleShot(700, poll)
        QTimer.singleShot(30000, lambda: finish(False))
    else:
        window.show()
    app.aboutToQuit.connect(window.bridge.videos.shutdown)
    code = app.exec()
    window.bridge.executor.shutdown(wait=True)
    window.bridge.images.shutdown(wait=True, cancel_futures=True)
    window.bridge.videos.storage.release()
    window.tray.hide()
    return code


if __name__ == "__main__":
    sys.exit(main())
