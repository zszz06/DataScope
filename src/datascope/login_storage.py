"""Application-local WebEngine storage, isolated from portable task workspaces."""

import re
import shutil
import uuid
from pathlib import Path

from PySide6.QtCore import QLockFile, QStandardPaths, QTimer
from PySide6.QtWebEngineCore import QWebEngineProfile


def local_data():
    return Path(
        QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
    )


class LoginStorage:
    """Select a profile only after a successful sign-in. Never import external cookies."""

    def __init__(self, path):
        self.path = path
        self.marker = path / "active"
        self.lock = None
        self.pending = ""

    def active(self):
        if not self.marker.is_file():
            return ""
        key = self.marker.read_text(encoding="ascii")
        if not re.fullmatch("login-[0-9a-f]{32}", key):
            raise ValueError("本地登录目录异常，请清除登录后重试。")
        folder = self.path / key
        if folder.is_symlink() or folder.is_junction() or not folder.is_dir():
            raise ValueError("本地登录目录不可用，请清除登录后重试。")
        return key

    def acquire(self):
        if self.lock:
            return
        if self.path.is_symlink() or self.path.is_junction():
            raise ValueError("登录目录不能是链接。")
        self.path.mkdir(parents=True, exist_ok=True)
        lock = QLockFile(str(self.path / "profile.lock"))
        lock.setStaleLockTime(0)
        if not lock.tryLock(0):
            raise ValueError("另一 DataScope 窗口正在使用本地登录，请先关闭那个窗口。")
        self.lock = lock
        self.cleanup()

    def cleanup(self):
        if not self.lock:
            return
        keep = self.marker.read_text(encoding="ascii") if self.marker.exists() else ""
        for folder in self.path.glob("login-*"):
            if (
                folder.name not in {keep, self.pending}
                and re.fullmatch("login-[0-9a-f]{32}", folder.name)
                and folder.is_dir()
                and not folder.is_symlink()
                and not folder.is_junction()
                and folder.resolve().parent == self.path.resolve()
            ):
                shutil.rmtree(folder, ignore_errors=True)

    def create(self, parent, *, new=False, remember=True):
        key = ""
        if remember and (new or self.marker.exists()):
            self.acquire()
            if new:
                key = "login-" + uuid.uuid4().hex
                (self.path / key).mkdir()
                self.pending = key
            else:
                key = self.active()
        if key:
            profile = QWebEngineProfile(key, parent)
            profile.setPersistentStoragePath(str(self.path / key))
            profile.setHttpCacheType(QWebEngineProfile.HttpCacheType.MemoryHttpCache)
            profile.setPersistentCookiesPolicy(
                QWebEngineProfile.PersistentCookiesPolicy.AllowPersistentCookies
            )
        else:
            profile = QWebEngineProfile(parent)
        profile.downloadRequested.connect(lambda d: d.cancel())
        return profile

    def select(self, profile):
        if profile is not None and not profile.isOffTheRecord():
            self.acquire()
            tmp = self.path / "active.new"
            tmp.write_text(profile.storageName(), encoding="ascii")
            tmp.replace(self.marker)
        elif self.marker.exists():
            self.acquire()
            self.marker.unlink()
        self.pending = ""
        if self.lock:
            QTimer.singleShot(600, self.cleanup)

    def release(self):
        self.pending = ""
        if self.lock:
            self.cleanup()
            self.lock.unlock()
            self.lock = None
