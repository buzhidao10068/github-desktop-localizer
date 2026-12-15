# GitHub Desktop Localizer 0.2.0

本版本为 GitHub Desktop 本地化工具补充旧 `.zh` 词典导入和离线文件流程。项目是独立的 Python 实现，提供完整工具源码、CLI 与 Tkinter 界面，并以 MIT 许可发布原创代码。

## 本次变化

- 新增 `import-legacy --input ...`：将用户本地提供的四字段 `.zh` 文件转换成 JSON 词典和来源记录，校验所选应用的精确版本，测量命中次数，并锁定两个目标文件的 bundle 摘要。
- 默认拒绝重复、空译文、未改变原文的译文和未命中项。可显式选择合并完全相同的记录、跳过无效或未命中项，来源记录保留处理明细。冲突译文及实际匹配区间交叠仍会拒绝。
- 新增 `export`、`offline-build` 和 `offline-restore`：导出所选安装的两个 JavaScript 文件，或生成本地化及恢复覆盖文件，均写入新目录并记录来源清单。
- 保留预览、版本与摘要校验、应用前备份及校验后恢复；CLI 与 GUI 均可审阅和应用 JSON 规则。
- 补充旧工具功能对照、词典格式与来源说明，以及发行包内容检查和安装后的 CLI 启动验证。

## 安装与使用

需要 Python 3.10 或更新版本。下载本次 Release 中的 wheel 后，在自己的虚拟环境中安装：

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install .\github_desktop_localizer-0.2.0-py3-none-any.whl
.\.venv\Scripts\gdt-localizer.exe --help
.\.venv\Scripts\python.exe -m gdt_localizer.gui
```

macOS/Linux 使用 `.venv/bin/python` 和 `.venv/bin/gdt-localizer`。GUI 需要当前 Python 环境提供 Tkinter；部分 Linux 系统需要通过系统包管理器安装。运行时没有第三方 Python 依赖。导入、预览、应用、离线文件及恢复命令见仓库 README 和 `docs/DICTIONARY_GUIDE.md`。

发行附件为 wheel、源码压缩包和 `SHA256SUMS`；不包含旧 EXE、GitHub Desktop 本体、旧词库或应用资源。

## 验证与适用范围

47 项自动化测试覆盖合成安装上的规则匹配、版本与摘要锁、备份恢复、词典导入、离线文件流程和 GUI 控制逻辑。Windows、macOS、Linux 的 Python 3.10/3.12 CI 同时运行测试、构建发行包并安装 wheel 验证 CLI。真实 Tk 窗口和真实 GitHub Desktop 的逐版本完整交互仍需在目标环境验证。

本版本不附带可直接应用的正式中文词典；本地导入成功也不能证明译文语境正确或数据具备再分发许可。它不恢复旧 EXE 的原始源码，也不承诺旧工具的全部行为等价。尚未提供后台计划任务、自动结束或重启 GitHub Desktop、专门的 AI 提示词预设。应用更新后须为新版本重新准备词典、预览并明确确认应用。

工具仅处理 UTF-8 文本形式的 `main.js` 与 `renderer.js`，不解包 `.asar`。导出记录的是当前可读取的本地文件，不证明它们是官方原件。应用前请先退出 GitHub Desktop，并审阅预览 diff。功能对应关系及验证边界见 `docs/FEATURES.md`。
