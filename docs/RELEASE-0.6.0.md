# GitHub Desktop Localizer 0.6.0

本版本新增 macOS 和 Linux 图形程序。下载对应平台的程序，退出 GitHub Desktop，生成预览后点“应用词典…”，完成后点“打开汉化版”。所有程序都内置匹配词典，无需安装 Python。

| 平台 | 程序附件 | 适配目标 |
| --- | --- | --- |
| Windows x64 | `GitHubDesktopLocalizer.exe` | 官方 GitHub Desktop 4.0.0 |
| macOS Intel | `GitHubDesktopLocalizer-macos-x64.zip` | 官方 GitHub Desktop 4.0.0 x64 |
| macOS Apple Silicon | `GitHubDesktopLocalizer-macos-arm64.zip` | 官方 GitHub Desktop 4.0.0 arm64 |
| Linux x64 | `GitHubDesktopLocalizer-linux-x64.tar.gz` | shiftkey/desktop 3.4.13-linux1 社区版 |

macOS、Linux 下载后解压再运行。Windows 修改原安装；macOS 和 Linux 会先建立独立的用户副本，保留原安装。应用与恢复后都会准备副本的启动环境，日后可通过助手的“打开汉化版”启动。需要还原时，退出应用，在“备份与恢复”页选择对应备份恢复。

Release 另附四份独立 JSON、对应的 `.provenance.md` 来源与许可说明，以及覆盖所有附件的 `SHA256SUMS`。JSON 是 Localizer 的翻译规则，不是 GitHub Desktop 原生语言文件。版本、架构或两个目标 JS 文件的摘要不符时，程序会停止应用。

Windows 词典沿用上一版，922 条规则、1153 次匹配；两个 macOS 词典各 667 条、844 次匹配；Linux 词典 667 条、828 次匹配。词典仍为部分覆盖，真实译文语境和完整桌面使用仍需人工检查。

发布工作流并行运行跨平台单元测试、发行包验证和四种原生环境构建。原生验证包含真实 Tk 启动、词典发现、错误摘要拒绝、原始与汉化应用启动、备份恢复及原安装不变。全部成功后才组装附件并发布。

macOS 程序未经 Apple 公证，修改后的 GitHub Desktop 副本使用本地临时签名，不能视为仍有官方签名。Linux 没有 GitHub 官方版本，本次适配的是 shiftkey 社区构建，以 Ubuntu 22.04 x64 为运行基线；其他发行版仍需自行验证。

工具原创代码采用 MIT 许可。每份词典的来源与 MIT 上游声明随附件提供。新增译文和规则编排拟采用 MIT，尚无权利人单独确认授权的记录。本发行不包含 GitHub Desktop 安装包或完整应用脚本。

[使用说明](https://github.com/buzhidao10068/github-desktop-localizer/blob/v0.6.0/README.md) · [词典来源](https://github.com/buzhidao10068/github-desktop-localizer/tree/v0.6.0/dictionaries/zh-CN)
