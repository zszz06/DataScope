# DataScope

DataScope 是一款 Windows 本地中文评论分析应用。可从 B 站动态链接读取公开热评样本、按选择器提取静态网页正文，或导入本地评论文件。分析可以离线运行，默认关闭外部 AI。

## 运行

面向 Windows 10/11 x64。使用免安装包时，请完整解压到本地用户目录，双击 DataScope.exe，保留同级的 _internal 目录。不要直接在压缩包中启动。

源码运行需要 Python 3.12 和 uv。建议把环境放在本地用户目录，尤其是在多盘符机器或 Qt 子进程启动失败时。PowerShell 中进入项目目录，运行以下命令。

```powershell
$env:UV_PROJECT_ENVIRONMENT = Join-Path $env:LOCALAPPDATA 'DataScope\build-env'
uv sync --locked --group dev
uv run --locked python -m datascope
```

首次打开默认使用当前用户的本地应用数据目录。在“设置 → 数据与存储”可选择新目录、打开已有库、创建备份、将库迁移到其他目录。迁移保留原库，目标有同名库时中止。一次仅打开一个工作区，尽量避开同步盘。程序使用 SQLite，不另装数据库服务。

## 从链接查看采集结果

1. 在“新建采集”中选择“网页链接”，粘贴 B 站动态（www.bilibili.com/opus/数字 或 t.bilibili.com/数字）或静态网页地址。普通网页需要填写评论正文的 CSS 选择器。
2. 核对范围后预览。预览只读取数据，最多展示前五条，五分钟内可保存同一批结果。也可直接点“开始采集”。
3. 保存后自动展示采集数量、原文和来源。概览的“最近采集”和任务列表的“采集结果”可以重新打开最新成功批次。“任务全部数据”包含过往保留的数据。“分析本次样本”只选择本批仍在库中的评论。
4. B 站动态仅读取公开热评首页及随附的回复，实际返回量可能很少。平台显示总量不能用作本地样本量。数据来自公开页面及其评论接口，依赖页面结构和接口可用性。使用独立的无脚本页面读取评论区编号，不读取浏览器账号、Cookie 或评论人资料，正文尽量去掉 @ 提及，仍可能包含个人信息。请遵守平台规则，仅在有权使用的范围内采集与使用。
5. B 站仅支持手动刷新，遇到验证、空结果或接口拒绝会停止，保留上次成功的数据。普通静态网页可定时采集。可通过启动参数 --results 直接进入当前工作区最近一次成功的网页采集结果。

## 五分钟离线示例

1. 首次启动选择“载入示例数据”。生成三个标记为示例的合成任务，共 3 个视频主题的评论，保存在当前工作区。建议单独建立示例工作区。
2. 在“数据中心”搜索“掉帧”，勾选若干原评，点击“分析选中评论”。在“评论洞察”切换话题、代表评论和关键词，点击原文可更正情感。
3. “图表工作室”选择情感环形图并保存配置。进入“分析报告”生成快照，导出 Markdown 或 PDF。重启后可重新打开已保存的报告。
4. 也可以在空白工作区导入 [三条样本](examples/comments.csv)。首次应新增 3 条，再次导入同一路径应新增 0 条。正面、中性、负面各 1 条，点赞数 6、12、18，平均值与中位数均为 12。

## 数据来源和统计口径

- CSV 支持 UTF-8、带 BOM 的 UTF-8 和 GB18030。JSON 支持对象数组和含 data.replies 的嵌套评论，支持楼中楼。正文用“评论”、text、message 或 content.message。选填评论编号、时间、点赞、主题、情感、父评论。时间采用 ISO 8601 或秒、毫秒时间戳，无时区时按北京时间解释。单批上限 8 MiB、20,000 条。
- B 站文件模式的来源链接用于标记已有导出文件。视频、短链接暂不支持在线读取。使用数据前请核对[平台使用规则](https://open.bilibili.com/agreement/developer-service)。
- 静态网页采集仅用于允许自动访问的页面。输入最终 URL 和 CSS 选择器，预览后保存。网页用 data-id、id 或文本匹配，datetime 属性作为发表时间。仅处理当前 HTML，不执行第三方脚本，不跟随跳转或登录。定时采集只在应用打开且对应工作区处于活动状态时运行。可启用托盘。不要在 URL 中填写密钥。
- 相同来源内优先按评论编号去重，正文或点赞变动记录历史版本。无标识时以正文、时间、父评论和重复序号估计，内容变化可能视作新记录。不同任务间没有自动合并评论。可在数据中心导出 CSV、JSON，移入回收站或恢复。永久删除不会修改早先的报告或备份。
- 情感优先采用有效导入标注，缺失时使用词典、否定规则及待判断分类。主题优先采用导入标签、领域关键词，其他有内容文本采用 jieba 分词、TF-IDF 与球面 K-means。代表评论按主题和情感优先选择组内中心候选，使用 MMR 降低重复。筛选后无对应候选时回退到一条有效原文。算法没有经过真实领域标注集的准确率评测，反讽、混合观点和小样本请人工复核。
- 日期锚点为当前库中最新的有效发表日期。缺时间记录可用于内容分析，不计入按日变化。缺失点赞不进入相关系数计算。趋势图中的零仅表示当前样本未记录到评论，不能证明实际没有人发言。分析按评论数统计，不按独立账号。当前实现从本地读取整个工作区再筛选，大型数据集可能较慢。
- AI 助手可选。启用前在系统环境设置 DATASCOPE_AI_URL（完整 HTTPS Chat Completions 地址）、DATASCOPE_AI_MODEL 和 DATASCOPE_AI_KEY，并重启。在设置中启用后，仅主动提交的提示词和图表选项发往服务，模型只能选择现有图表类型。请勿把敏感信息写入提示词。开发和测试不要求提供密钥。

## 测试与提交

```powershell
uv run --locked pre-commit install --hook-type pre-commit --hook-type pre-push
uv run --locked pre-commit run --all-files
uv run --locked ruff check src tests
uv run --locked ruff format --check src tests
uv run --locked python -m pytest -q
uv run --locked python tests/desktop_check.py
```

Windows 可运行 `./check.ps1`。Git 钩子使用系统模式，请保持项目虚拟环境在 PATH 首位，或使用 `uv run git commit` 和 `uv run git push`。提交前检查 Ruff，推送前还运行离线单元测试。CI 在 push 和 pull_request 后使用 Windows 执行检查、测试、桌面自检以及制品构建。

单元测试使用临时目录和本地样本，覆盖格式解析、情感规则、历史记录、重复导入、监控失败、迁移恢复及关闭 AI 的行为。桌面检查需要可用的 Qt WebEngine 环境，测试采集弹窗切换来源时的布局、焦点与字段隔离，以及页面切换、数据选择、报告、图表和重启后的持久化。未覆盖各类显卡驱动、实际长期监控和第三方在线服务。

## 构建和目录

```powershell
uv build --no-sources
./build_windows.ps1 -OutputRoot "$env:LOCALAPPDATA\DataScope\Release-0.2.0"
```

请使用新的输出目录。构建脚本生成目录版 EXE，运行启动检查后在 dist 下生成 ZIP。Python wheel 包含界面文件，安装后运行 `python -m datascope`。

- `src/datascope/app.py` 包含 Qt 窗口、托盘和前后端通信。
- `service.py`、`store.py`、`sources.py` 处理命令、持久化和采集。
- `analysis.py` 实现分词、统计特征和主题分析。`web/` 负责本地交互、图表与报告。
- `tests/` 存放单元和桌面检查，`.github/workflows/ci.yml` 定义自动化流程。

项目原创代码采用 [MIT](LICENSE)，依赖及图标说明见 [THIRD_PARTY.md](THIRD_PARTY.md)。[需求草案](REQUIREMENTS.md) 包含未交付的计划项，实际功能以本页为准。
