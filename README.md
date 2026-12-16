# GitHub Desktop Localizer

这款非官方工具使用中文翻译词典，对已安装的 GitHub Desktop 中部分界面文本做受控本地化，修改前会自动备份原文件。词典是 Localizer 使用的 JSON 规则文件，不是 GitHub Desktop 原生语言文件。

[工具 v0.5.0](https://github.com/buzhidao10068/github-desktop-localizer/releases/tag/v0.5.0) 附带 Windows x64 双击 GUI EXE，以及未经修改的 **GitHub Desktop 4.0.0（Windows x64）简体中文试用词典**。词典仅覆盖部分菜单和界面，已在官方构建上离线验证，仍需人工检查界面和译文语境。详见[覆盖范围与来源](dictionaries/zh-CN/github-desktop-4.0.0.provenance.md)。

## 下载和启动（Windows x64）

1. 从 [最新 Release](https://github.com/buzhidao10068/github-desktop-localizer/releases/latest) 下载 `GitHubDesktopLocalizer.exe` 和 `github-desktop-4.0.0.json`，并按 `SHA256SUMS` 核对摘要。
2. 将两个文件放在同一文件夹，保留 JSON 原名和内容。程序优先查找 EXE 旁的 `dictionaries/zh-CN/github-desktop-4.0.0.json`，再查找与 EXE 并排的 JSON。
3. 双击 EXE。程序会先提醒退出 GitHub Desktop；如果未自动找到词典，可在“词典文件”旁点“打开…”选择 JSON。

## 预览和应用

1. 完全退出 GitHub Desktop，在助手的“检测到的版本”中选 **4.0.0**。若未列出，点“选择目录…”选择安装目录，例如 `%LOCALAPPDATA%\GitHubDesktop\app-4.0.0`。
2. 确认“词典文件”已载入 `github-desktop-4.0.0.json`；未载入时，点“打开…”选择下载的词典。
3. 在“预览与应用”页点“生成只读预览”。检查每条规则都显示 ✓、没有警告，并在“统一 diff”里核对译文。
4. 点“应用词典…”并确认。看到成功提示后，重新打开 GitHub Desktop。

词典同时锁定版本号和 bundle 摘要（由版本号、`main.js` 和 `renderer.js` 的 SHA-256 计算）。程序在原 `main.js`、`renderer.js` 中按规则替换匹配的文本，保留脚本其余逻辑；不会用只含译文的文件覆盖原脚本，也不会绕过校验。版本或摘要不匹配、预览规则不符、原文件缺失或备份失败时会停止并提示原因。请勿修改版本或删除摘要来绕过检查。

## 恢复原文件

1. 完全退出 GitHub Desktop，在助手中选中原版本和安装目录。程序在恢复前也会检查应用已退出；若仍在运行会停止恢复。
2. 在“备份与恢复”页点“刷新备份”，按时间、版本和安装目录选中对应备份。
3. 点“恢复选中备份…”并确认。恢复成功后重新打开 GitHub Desktop。

如果版本、安装目录或文件内容已发生变化，工具会拒绝覆盖。

## 其他平台和进阶用法

- Windows 桌面版 EXE 面向 x64；源码和 CLI 仍可用 Python 运行。
- macOS 和 Linux 可用 `python3 -m gdt_localizer.gui` 启动助手，需安装 Tkinter 并自备匹配的词典。
- CLI 可运行 `py -3 -m gdt_localizer preview --app "$env:LOCALAPPDATA\GitHubDesktop\app-4.0.0" --json` 自动查找词典并预览。自定义词典及离线操作见[词典指南](docs/DICTIONARY_GUIDE.md)。

## 支持范围与许可

工具仅对 `resources/app` 下 UTF-8 格式的 `main.js` 和 `renderer.js` 做文本替换，不解包 `.asar`。能翻译哪些内容取决于词典。详见[功能对照](docs/FEATURES.md)和[来源说明](docs/PROVENANCE.md)。

本仓库原创代码采用 [MIT 许可](LICENSE)。词典中的英文片段、译文和规则编排见[词典许可说明](dictionaries/zh-CN/github-desktop-4.0.0.provenance.md#文案与许可)。
