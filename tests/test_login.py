"""Restart a real WebEngine profile against a loopback-only fake login site."""

import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from PySide6.QtCore import QCoreApplication, QEvent, QUrl
from PySide6.QtTest import QTest
from PySide6.QtWebEngineCore import QWebEnginePage
from PySide6.QtWidgets import QApplication

from datascope.video_reader import VideoSession


class Site(BaseHTTPRequestHandler):
    def do_GET(self):
        logged = "demo=present" in self.headers.get("Cookie", "")
        self.send_response(200)
        if self.path == "/sign-in":
            self.send_header(
                "Set-Cookie", "demo=present; Max-Age=600; Path=/; HttpOnly; SameSite=Lax"
            )
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(b"<title>inside</title>" if logged else b"<title>guest</title>")

    def log_message(self, *args):
        pass


def exercise(path, mode, base):
    app = QApplication([])
    session = VideoSession(app, path)
    if mode in ("save", "temporary"):
        profile = session.storage.create(session, new=True, remember=mode == "save")
        session.profile = profile
        assert profile.isOffTheRecord() == (mode == "temporary")
    else:
        profile = session.browser()
    page = QWebEnginePage(profile, app)

    def visit(route):
        loaded = []
        page.loadFinished.connect(loaded.append)
        page.load(QUrl(base + route))
        for _ in range(200):
            if loaded:
                break
            QTest.qWait(30)
        assert loaded == [True]
        return page.title()

    if mode in ("save", "temporary"):
        assert visit("/sign-in") == "guest"
        session.storage.select(profile)
        assert visit("/probe") == "inside"
    else:
        assert visit("/probe") == ("inside" if mode == "restore" else "guest")
    page.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    if mode == "restore":
        session.disconnect_account()
    session.shutdown()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    QTest.qWait(250)
    session.storage.release()


def test_login_restart_logout_and_temporary(tmp_path):
    with ThreadingHTTPServer(("127.0.0.1", 0), Site) as site:
        thread = Thread(target=site.serve_forever, daemon=True)
        thread.start()
        try:
            base = f"http://127.0.0.1:{site.server_port}"
            for mode in ("save", "restore", "temporary", "guest"):
                subprocess.run(
                    [sys.executable, __file__, str(tmp_path), mode, base], check=True, timeout=30
                )
            assert not (tmp_path / "active").exists()
            assert not list(tmp_path.glob("login-*"))
        finally:
            site.shutdown()
            thread.join()


if __name__ == "__main__":
    exercise(Path(sys.argv[1]), *sys.argv[2:])
