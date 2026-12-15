# GitHub Desktop Localizer 0.3.0

面向 GitHub Desktop 的独立本地化工具，提供可审查的 Python 源码、CLI 和 Tkinter 界面。工具处理指定安装中的 `main.js` 与 `renderer.js`，支持版本锁定词典、预览、确认后备份应用以及校验后恢复。原创代码以 MIT 许可发布。

## 本次变化

- 新增 `export --package <本地 .nupkg>`：核对包内 `GitHubDesktop` ID 与所选安装的精确版本，在内存中读取受支持布局里的两个 JavaScript 文件，再导出到新目录。来源清单记录所选包文件名、来源类型和导出文件摘要。
- 包读取仅支持 ZIP Store/Deflate，会拒绝重复或歧义成员路径、链接与特殊文件、加密成员、异常元数据、版本冲突和超过限额的内容。工具不会按包内路径解压到磁盘，也不会自动寻找或下载包。
- GUI 在所选安装版本或文件摘要变化后使旧预览失效；词典与当前版本或锁定的文件摘要不匹配时，提示重新准备词典并阻止预览和应用。
- 修复 macOS `/var`、`/tmp` 系统路径别名导致离线导出被误拒绝的问题；仍检查其他链接路径和安装树边界。
- 保留旧 `.zh` 词典导入、来源记录、规则分组编辑、离线本地化构建和恢复覆盖文件，以及预览摘要校验、备份和恢复流程。

## 安装与使用

需要 Python 3.10 或更新版本，运行时没有第三方 Python 依赖。下载本次 Release 的 wheel 后，在自己的虚拟环境中安装：

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install .\github_desktop_localizer-0.3.0-py3-none-any.whl
.\.venv\Scripts\gdt-localizer.exe --help
.\.venv\Scripts\python.exe -m gdt_localizer.gui
```

macOS/Linux 使用 `.venv/bin/python` 和 `.venv/bin/gdt-localizer`。GUI 需要当前 Python 环境提供 Tkinter；部分 Linux 系统需另装 Tk 支持包。应用前先退出 GitHub Desktop，准备与目标版本匹配的词典，并审阅预览 diff。

完整命令示例见 [README](https://github.com/buzhidao10068/github-desktop-localizer/blob/v0.3.0/README.md)，词典要求见 [词典指南](https://github.com/buzhidao10068/github-desktop-localizer/blob/v0.3.0/docs/DICTIONARY_GUIDE.md)，旧工具的对应能力与差异见 [功能对照](https://github.com/buzhidao10068/github-desktop-localizer/blob/v0.3.0/docs/FEATURES.md)。

## 验证与适用范围

自动化验证覆盖合成安装上的规则匹配、版本与摘要锁、备份恢复、词典导入、离线文件流程、异常本地包拒绝和 GUI 控制逻辑。发行包另经内容检查、隔离环境安装和安装后的 CLI 启动检查。Windows、macOS、Linux 的 Python 3.10/3.12 CI 运行同一测试及构建检查。真实 Tk 窗口、每个 GitHub Desktop 版本的完整界面、译文语境和更新兼容性仍需在目标环境验证。

另用本机缓存的 Windows GitHub Desktop 3.7.1 完整 `.nupkg` 验证读取与导出：两个文件逐字节匹配包内内容及当前安装；对应增量包因缺少完整文件被拒绝，指定错误版本也被拒绝，验证前后安装文件未改变。此结果仅适用于本次本地完整包，不代表已认证其来源或覆盖其他版本。

本版本不附带正式中文词典；可在本地导入自行提供的旧 `.zh` 文件，导入成功不代表数据具备再分发许可。发行附件仅含源码压缩包、wheel 和 `SHA256SUMS`，不含旧 EXE、应用安装包、应用资源或旧词库。

尚未实现旧工具的后台更新或计划任务、自动结束和重启 GitHub Desktop、专用 AI 提示词流程。应用更新后须重新准备匹配词典、预览并明确确认应用。

本项目不声称恢复旧 EXE 的原始源码、经过 clean-room 隔离或与旧工具完全等价；不验证包签名和官方来源，也不解包 `.asar`。来源清单核对的是所选文件及其摘要，不证明文件是官方原件。来源说明见 [PROVENANCE](https://github.com/buzhidao10068/github-desktop-localizer/blob/v0.3.0/docs/PROVENANCE.md)。
