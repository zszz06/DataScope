# 第三方组件

MIT 许可适用于本项目原创代码。依赖项各自遵循上游授权，版本以 uv.lock 为准。

- [Lucide](https://lucide.dev/) 图标，ISC 与 MIT 声明见 src/datascope/web/LICENSE-Lucide.txt。
- [Qt / PySide6](https://www.qt.io/qt-for-python) 桌面组件与 Qt WebEngine，使用动态链接。上游源码见 [Qt 6.9.2](https://download.qt.io/archive/qt/6.9/6.9.2/) 与 [PySide](https://code.qt.io/cgit/pyside/pyside-setup.git/)。允许替换相容的 Qt 库以修改、调试其行为。
- [jieba](https://github.com/fxsjy/jieba) 分词和词典。
- [HTTPX](https://github.com/encode/httpx) 和 [Beautiful Soup](https://www.crummy.com/software/BeautifulSoup/) 提供请求与解析。
- Python 运行时和其余依赖的许可由各项目维护。当前打包产物用于本机验收，对外发布前应复核所有随附组件许可和源码提供方式。
