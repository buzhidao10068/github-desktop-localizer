# GitHub Desktop Localizer 4.0.1

本次发行同步 [GitHub Desktop 官方发布记录](https://desktop.github.com/release-notes/) 的正式版 **4.0.1**（2026-12-17）。Windows 和 macOS 词典根据官方 4.0.1 安装包重新生成；Linux 继续适配 shiftkey 社区版 3.4.13-linux1。

| 平台 | Release 文件 | 目标应用 |
| --- | --- | --- |
| Windows x64 | `GitHubDesktopLocalizer.exe` | GitHub Desktop 4.0.1 |
| macOS Intel | `GitHubDesktopLocalizer-macos-x64.zip` | GitHub Desktop 4.0.1 x64 |
| macOS Apple Silicon | `GitHubDesktopLocalizer-macos-arm64.zip` | GitHub Desktop 4.0.1 arm64 |
| Linux x64 | `GitHubDesktopLocalizer-linux-x64.tar.gz` | shiftkey/desktop 3.4.13-linux1 |

每个平台的 Release 同时提供匹配的 JSON 词典、来源记录和 `SHA256SUMS`。词典锁定应用版本、架构及两个 JavaScript bundle 的摘要；应用更新后请等待对应词典。macOS 和 Linux 会创建用户副本，Windows 修改原安装中的 JS 文件，所有操作前均可备份和恢复。

本次校验通过 Windows 4.0.1 原生启动、预览、应用、启动和恢复流程；macOS 与 Linux 原生验证由 GitHub Actions 发布工作流执行。

[使用说明](https://github.com/buzhidao10068/github-desktop-localizer/blob/v4.0.1/README.md) · [词典来源](https://github.com/buzhidao10068/github-desktop-localizer/tree/v4.0.1/dictionaries/zh-CN)
