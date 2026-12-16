# GitHub Desktop Localizer

给 GitHub Desktop 的部分菜单和界面加上简体中文，应用前自动备份，支持恢复。

当前发行版为 **v4.0.0**，版本号与 [GitHub Desktop 官方发布记录](https://desktop.github.com/release-notes/)的正式版保持一致。Windows 和 macOS 适配官方 4.0.0；Linux 的社区版适配版本单独列于下表。

## 下载

打开 [最新 Release](https://github.com/buzhidao10068/github-desktop-localizer/releases/latest)，按系统下载：

| 系统 | 下载文件 | 对应的 GitHub Desktop |
| --- | --- | --- |
| Windows x64 | `GitHubDesktopLocalizer.exe` | 官方版 **4.0.0** |
| macOS Intel | `GitHubDesktopLocalizer-macos-x64.zip` | 官方版 **4.0.0 x64** |
| macOS Apple Silicon | `GitHubDesktopLocalizer-macos-arm64.zip` | 官方版 **4.0.0 arm64** |
| Linux x64 | `GitHubDesktopLocalizer-linux-x64.tar.gz` | [shiftkey 社区版](https://github.com/shiftkey/desktop/releases/tag/release-3.4.13-linux1) **3.4.13-linux1** |

**程序内已带词典，不用安装 Python，也不用另外下载 JSON。** Release 里同时提供独立 JSON，供单独保存或手动选择；请保留文件原名。macOS 和 Linux 下载后先解压。

## 怎么汉化

1. 完全退出 GitHub Desktop。
2. 双击 Localizer：Windows 打开 EXE；macOS 打开解压后的 `.app`；Linux 打开解压后的 `GitHubDesktopLocalizer`。
3. 选中 GitHub Desktop，点 **“生成只读预览”**。确认没有警告后，点 **“应用词典…”** 并确认。
4. 完成后点 **“打开汉化版”**。

没找到应用时，点“选择目录…”。Windows 选择 `app-4.0.0` 安装目录；macOS 选择 `GitHub Desktop.app`；Linux 选择包含 `github-desktop` 可执行文件的安装目录。词典会自动载入；提示不匹配时，请核对上表中的版本和架构。

Windows 修改原安装中的两个 JS 文件。macOS 和 Linux 会自动创建用户自己的汉化副本，保留原安装；以后请通过 **“打开汉化版”** 启动。macOS 副本位于 `~/Applications/GitHub Desktop Localized/`；Linux 副本位于 `~/.local/share/github-desktop-localizer/apps/`，并创建应用菜单入口。

macOS 程序未经过 Apple 公证，修改后的 GitHub Desktop 副本采用本地临时签名，不再保留官方签名。如果系统拦截，请在“系统设置 → 隐私与安全性”中核对来源并允许打开这个应用。Linux 文件管理器若未直接启动程序，请在文件属性中允许作为程序执行；本版本以 Ubuntu 22.04 x64 为构建基线，需要桌面环境和 GTK 运行库。

## 怎么恢复

退出 GitHub Desktop，在 Localizer 中选中之前汉化的安装或副本，打开 **“备份与恢复”**，点“刷新备份”，选中对应记录，再点 **“恢复选中备份…”**。

## JSON 是什么

JSON 是这个工具使用的**翻译规则词典**。GitHub Desktop 没有供本工具直接替换的独立中文语言文件；工具按词典规则修改原 `main.js` 和 `renderer.js` 中的匹配文本，保留其余程序逻辑。

每份词典锁定版本和两个 JS 文件的摘要，不能跨系统、跨架构或改版本号套用。GitHub Desktop 更新后，需等待对应的新词典。当前词典仅覆盖部分界面，仍可能中英混排。各平台来源、覆盖范围与许可见 [词典目录](dictionaries/zh-CN/)。

源码与 CLI 用法见 [词典指南](docs/DICTIONARY_GUIDE.md)，功能和验证范围见 [功能说明](docs/FEATURES.md)。工具原创代码采用 [MIT 许可](LICENSE)；上游文案和词典来源另见 [来源说明](docs/PROVENANCE.md)。本项目与 GitHub 无隶属关系。
