# GitHub Desktop Localizer 4.0.0

本次发行将项目版本、程序版本与 Release 标签统一为 **4.0.0**，与 [GitHub Desktop 官方发布记录](https://desktop.github.com/release-notes/)保持一致。2026-12-16 核对官网页面，最新正式版为 4.0.0，页面发布日期为 2026-12-10。此前工具采用独立的 0.x 编号，本次从 0.6.0 调整为 4.0.0。

沿用已经适配的词典，重新构建四个平台的程序。所有程序均内置匹配词典，无需安装 Python。

| 平台 | 程序附件 | 适配目标 |
| --- | --- | --- |
| Windows x64 | `GitHubDesktopLocalizer.exe` | 官方 GitHub Desktop 4.0.0 |
| macOS Intel | `GitHubDesktopLocalizer-macos-x64.zip` | 官方 GitHub Desktop 4.0.0 x64 |
| macOS Apple Silicon | `GitHubDesktopLocalizer-macos-arm64.zip` | 官方 GitHub Desktop 4.0.0 arm64 |
| Linux x64 | `GitHubDesktopLocalizer-linux-x64.tar.gz` | shiftkey/desktop 3.4.13-linux1 社区版 |

Linux 没有 GitHub 官方发行版，附件继续适配表中社区版，不能用于 GitHub Desktop 4.0.0。

下载对应程序并核对 `SHA256SUMS`；macOS、Linux 解压后运行。完全退出 GitHub Desktop，生成只读预览，确认后点“应用词典…”，完成后点“打开汉化版”。Windows 修改原安装；macOS 和 Linux 创建用户副本，保留原安装。需要恢复时，退出应用，在“备份与恢复”页选择对应备份。

Release 另附四份独立 JSON、对应的 `.provenance.md` 来源与许可说明，以及覆盖全部附件的 `SHA256SUMS`。词典锁定版本、架构和两个目标 JS 文件的摘要，检查不符时停止应用。词典为部分覆盖，真实译文语境和完整桌面使用仍需人工检查。

发布流程要求跨平台单元测试、源码发行包验证、四个平台原生构建与启动测试、真实目标应用的本地化和恢复验证全部通过，之后才组装附件并发布。

macOS 程序未经 Apple 公证，修改后的 GitHub Desktop 副本使用本地临时签名。Linux 以 Ubuntu 22.04 x64 为运行基线。工具原创代码采用 MIT 许可；词典来源与上游 MIT 声明随附件提供，新增译文和规则编排拟采用 MIT，尚无权利人单独确认授权的记录。本发行不包含 GitHub Desktop 安装包或完整应用脚本。

[使用说明](https://github.com/buzhidao10068/github-desktop-localizer/blob/v4.0.0/README.md) · [词典来源](https://github.com/buzhidao10068/github-desktop-localizer/tree/v4.0.0/dictionaries/zh-CN)
