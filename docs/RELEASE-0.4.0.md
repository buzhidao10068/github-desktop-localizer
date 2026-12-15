# GitHub Desktop Localizer 0.4.0

本次工具发行附带 **GitHub Desktop 4.0.0（Windows x64）简体中文试用词典**。源码 ZIP、Python 源码包和 wheel 都包含同一份 JSON 和来源许可说明，无需另行下载词典。

## 下载和使用

安装带 Tkinter 的 Python 3.10 或更高版本，下载 [v0.4.0 源码 ZIP](https://github.com/buzhidao10068/github-desktop-localizer/archive/refs/tags/v0.4.0.zip) 并全部解压。在包含 `README.md` 的目录中运行 `py -3 -m gdt_localizer.gui`。

也可下载附件中的 wheel，在下载目录中运行以下命令。`SHA256SUMS` 列出 wheel 和 `.tar.gz` 的 SHA-256。

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install .\github_desktop_localizer-0.4.0-py3-none-any.whl
.\.venv\Scripts\python.exe -m gdt_localizer.gui
```

完全退出 GitHub Desktop，选择 4.0.0 安装目录，确认助手已自动载入词典。先生成只读预览，检查命中数、警告和 diff，再确认应用。工具会先备份原文件。需要还原时，退出应用并在“备份与恢复”页选择对应备份。详见 [README](https://github.com/buzhidao10068/github-desktop-localizer/blob/v0.4.0/README.md)。

CLI 的 `preview`、`offline-build` 和 `apply` 现在可省略 `--dictionary`，按精确版本查找简体中文词典。显式指定的词典优先。应用与离线构建仍需确认预览得到的 bundle 和词典摘要。

## 适用范围与许可

已有 Windows x64 官方 4.0.0 bundle 离线预览记录显示，922 条规则共命中 1,153 次，无警告。词典同时锁定版本与 bundle 摘要。仅覆盖部分菜单和界面，真实窗口和译文语境仍待人工检查。请勿移除摘要或改版本强行套用。

工具原创代码采用 MIT 许可。词典随附 GitHub, Inc. 的上游版权和 MIT 许可声明。OpenAI Codex 撰写的新增译文和规则编排拟单独采用 MIT 许可，尚无权利人确认授权的记录。详见[来源、许可及离线验证记录](https://github.com/buzhidao10068/github-desktop-localizer/blob/v0.4.0/dictionaries/zh-CN/github-desktop-4.0.0.provenance.md)。本次发行不包含旧词库、GitHub Desktop 安装包或完整应用脚本。
