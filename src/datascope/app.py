"""DataScope desktop host. All storage and network requests run on a single worker."""

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from datascope.bilibili import bili_url
from datascope.service import Service

# isort: split
from PySide6.QtCore import Property, QObject, QStandardPaths, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QIcon
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication, QFileDialog, QMenu, QMessageBox, QSystemTrayIcon

from datascope.opus_reader import OpusReader
from datascope.video_reader import VideoReader

WEB = Path(__file__).parent / "web"


class Page(QWebEnginePage):
    def acceptNavigationRequest(self, url, kind, main):
        return url == QUrl.fromLocalFile(str(WEB / "index.html"))

    def javaScriptConsoleMessage(self, level, message, line, source):
        if level == QWebEnginePage.JavaScriptConsoleMessageLevel.ErrorMessageLevel:
            self.parent().errors.append(f"{source}:{line} {message}")


class Bridge(QObject):
    answer = Signal(int, str)
    monitored = Signal(int)

    def __init__(self, window, service):
        super().__init__(window)
        self.window = window
        self.service = service
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.monitor = QTimer(self)
        self.monitor.timeout.connect(self.poll)
        self.monitor.start(30000)
        self.job = None

    def poll(self):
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
    def openCloud(self):
        return self.window.open_cloud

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
        if op == "pageRefresh":
            try:
                store = self.service.store
                thread, goal = store.video_source(p["id"])
                dialog = VideoReader(self.window, thread, goal)

                def finished(accepted):
                    rows = list(dialog.rows.values())
                    dialog.view.page().deleteLater()
                    dialog.deleteLater()
                    if accepted and rows:
                        self.executor.submit(self.refresh_video, num, store, p["id"], rows)
                    else:
                        self.answer.emit(num, '{"cancel":true}')

                dialog.finished.connect(finished)
                dialog.open()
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
                if p.get("group"):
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
                path = QFileDialog.getSaveFileName(self.window, "另存为", name)[0]
            if not path:
                self.answer.emit(num, '{"cancel":true}')
                return
            p["path"] = path
        if op == "print":
            path = QFileDialog.getSaveFileName(
                self.window, "导出 PDF", "DataScope.pdf", "PDF (*.pdf)"
            )[0]
            if path:
                self.window.page().printToPdf(path)
            self.answer.emit(num, "{}")
            return
        self.executor.submit(self.handle, num, op, p)

    def refresh_video(self, num, store, ident, rows):
        try:
            result = store.refresh(ident, page_rows=rows)
            reply = {"result": result}
        except Exception as exc:
            reply = {"error": str(exc)[:350]}
        self.answer.emit(num, json.dumps(reply))

    def handle(self, num, op, p):
        try:
            if op == "export":
                Path(p["path"]).write_text(p["body"], encoding="utf-8", newline="")
                value = True
            else:
                value = self.service.call(op, p)
            reply = json.dumps({"result": value}, ensure_ascii=False)
        except Exception as e:
            reply = json.dumps({"error": str(e)[:350] or type(e).__name__})
        self.answer.emit(num, reply)


class Window(QWebEngineView):
    def __init__(self, service, open_results=False, open_cloud=False):
        super().__init__()
        self.open_results = open_results
        self.open_cloud = open_cloud
        self.errors = []
        self.setWindowTitle("DataScope · 评论分析工作台")
        self.resize(1310, 855)
        self.setMinimumSize(810, 560)
        self.setWindowIcon(QIcon(str(WEB / "icon.svg")))
        self.setPage(Page(self))
        self.settings().setAttribute(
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
        self.load(QUrl.fromLocalFile(str(WEB / "index.html")))

    def print_finished(self, path, ok):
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
    args = parser.parse_args()
    app = QApplication(sys.argv[:1])
    app.setApplicationName("DataScope")
    base = args.home or Path(
        QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
    )
    try:
        service = Service(base)
        window = Window(service, args.results, args.cloud)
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
    code = app.exec()
    window.bridge.executor.shutdown(wait=True)
    window.tray.hide()
    return code


if __name__ == "__main__":
    sys.exit(main())
