"""Interactive Windows regression check. Samples only this disposable app's own render."""

from tempfile import TemporaryDirectory
from time import monotonic, sleep

from datascope.app import QApplication, Window
from datascope.service import Service

# isort: split
from PySide6.QtTest import QTest


def verify(window, change):
    change()
    samples = 0
    dark_peak = 0
    held = not window.freeze.isHidden()
    start = monotonic()
    while monotonic() - start < 0.55:
        frame = window.grab().toImage()
        assert not frame.isNull()
        grid = [
            frame.pixelColor(frame.width() * x // 16, frame.height() * y // 12)
            for x in range(1, 16)
            for y in range(1, 12)
        ]
        ratio = sum(max(c.red(), c.blue(), c.green()) < 14 for c in grid) / len(grid)
        dark_peak = max(ratio, dark_peak)
        samples += 1
        held |= not window.freeze.isHidden()
        QTest.qWait(12)
    print(
        change.__name__,
        samples,
        "frames, peak near-black",
        round(dark_peak, 3),
        "held previous frame",
        held,
        flush=True,
    )
    assert held and window.freeze.isHidden() and window.freeze.pixmap().isNull()
    assert window.view.geometry() == window.rect() and dark_peak < 0.15
    assert not window.errors, window.errors


def main():
    app = QApplication([])
    app.setApplicationName("DataScope")
    with TemporaryDirectory() as temp:
        service = Service(temp)
        service.call("demo", {})
        window = Window(service, open_cloud=True)
        window.setWindowTitle("DataScope · 窗口渲染测试")
        window.resize(900, 610)
        window.show()
        try:
            for theme in ("浅色", "深色"):
                status = []
                window.page().runJavaScript(
                    f"if (window.smokeReady) preference('theme','{theme}')"
                    if theme == "深色"
                    else "void 0"
                )
                for _ in range(150):
                    window.page().runJavaScript(
                        f"window.smokeReady && config.theme === '{theme}'", status.append
                    )
                    QTest.qWait(40)
                    sleep(0.06)  # Let the Python worker complete the initial snapshot.
                    if status and status[-1]:
                        break
                assert status and status[-1], (theme, window.errors, status[-3:])
                QTest.qWait(250)
                print(theme, window.devicePixelRatioF(), flush=True)
                verify(window, window.showMaximized)
                verify(window, window.showNormal)
                verify(window, window.showFullScreen)
                verify(window, window.showNormal)
        finally:
            window.bridge.monitor.stop()
            window.bridge.executor.shutdown()
            window.bridge.images.shutdown()
            window.close()
            app.processEvents()


if __name__ == "__main__":
    main()
