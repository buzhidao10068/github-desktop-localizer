# GitHub Desktop Localizer

面向 GitHub Desktop 的本地化辅助工具，提供 CLI 和一个轻量 Tkinter 桌面界面。它按精确版本读取安装目录中的 `resources/app`，预览 `main.js` 和 `renderer.js` 上的文本替换规则，并在用户明确运行 `apply` 后备份和修改这两个文件；需要时可在校验后恢复备份。

本项目是针对同一应用用途另行编写的独立实现，不是 GitHub Desktop 官方项目，也不是旧汉化工具或旧 EXE 的源码恢复版。它没有复现旧工具的 WPF 界面、自动更新器或计划任务，也不声称与旧工具功能等价。本项目曾查阅旧工具的静态分析记录，因此不声称经过法律意义上的 clean-room 隔离流程。来源边界见 [docs/PROVENANCE.md](docs/PROVENANCE.md)。

## 功能

- 查找若干常见 GitHub Desktop 安装位置，或使用显式指定的安装目录。
- 通过 CLI 或 Tkinter 桌面界面编辑词典、预览、应用与恢复。
- 读取 `package.json` 中的版本，并要求词典与该版本完全一致。
- 预览精确文本匹配、预期命中数、文件哈希和统一 diff；`preview` 不修改安装文件。
- 应用前要求显式确认预览所得的 bundle 哈希和词典 SHA-256，备份原文件，并在文件变化或命中数不符时拒绝写入。
- 校验备份记录和当前文件后恢复原文件；检测到用户改动或版本变化时拒绝覆盖。
- 仅支持 UTF-8 文本形式的 `main.js` 和 `renderer.js`；不解包 `.asar`，不修改 HTML、菜单、图标或二进制文件。

仓库不附带可直接应用的中文词典。`template` 生成的是占位示例，不是翻译。请仅使用你有权使用、来源和许可明确的词典数据。

## 安装

需要 Python 3.10 或更新版本；运行时仅依赖 Python 标准库。

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
.\.venv\Scripts\gdt-localizer.exe --help
```

macOS 或 Linux：

```sh
python3 -m venv .venv
.venv/bin/python -m pip install .
.venv/bin/gdt-localizer --help
```

桌面界面使用 Python 自带的 Tkinter，不需要额外安装 pip 依赖。启动方式：

```powershell
.\.venv\Scripts\python.exe -m gdt_localizer.gui
```

macOS 或 Linux：

```sh
.venv/bin/python -m gdt_localizer.gui
```

部分 Linux 发行版会把 Tkinter 拆分为系统软件包；若提示缺少 `tkinter`，请安装当前 Python 版本对应的 Tk 支持包（Debian/Ubuntu 通常为 `python3-tk`），再运行 `python -m tkinter` 检查。

## 使用

以下 PowerShell 示例以 Windows 上的 GitHub Desktop 安装路径为例。按实际安装位置和词典路径调整变量：

```powershell
$App = "$env:LOCALAPPDATA\GitHubDesktop\app-3.7.1"
$Dictionary = ".\zh-CN-3.7.1.json"
$Gdt = ".\.venv\Scripts\gdt-localizer.exe"

# 查找常见安装路径中的应用
& $Gdt detect

# 为当前安装生成占位词典；已有文件不会被覆盖
& $Gdt template --app $App --output $Dictionary

# 编辑词典并逐条核实规则，然后只读预览
& $Gdt preview --app $App --dictionary $Dictionary --json
```

检查输出中的应用版本、`bundle_sha256`、每条规则的 `matches_expected` 和 diff。只有版本与命中数均符合预期时，才把预览产生的摘要原样传给 `apply`：

```powershell
& $Gdt apply `
  --app $App `
  --dictionary $Dictionary `
  --confirm-bundle-hash "<从预览复制 bundle_sha256>" `
  --confirm-dictionary-sha256 "<从预览复制 dictionary_sha256>" `
  --yes
```

`apply` 要求从同一次 `preview --json` 输出中复制 `bundle_sha256` 和 `dictionary_sha256`；若目标文件或词典在预览后发生变化，校验会拒绝写入。

应用 GitHub Desktop 前请先完全退出它。成功应用时，工具会输出备份 ID。列出备份并恢复：

```powershell
& $Gdt backups
& $Gdt restore --app $App --backup-id "<备份 ID>" --yes
```

默认备份位置为 Windows `%LOCALAPPDATA%\GitHubDesktopLocalizer\backups`、macOS `~/Library/Application Support/GitHubDesktopLocalizer/backups`，以及 Linux `$XDG_DATA_HOME/github-desktop-localizer/backups`（未设置时为 `~/.local/share/github-desktop-localizer/backups`）。可用 `--backup-dir` 指定其他位置；之后列出或恢复时也要传入相同目录。

## 词典与验证

词典格式、版本锁定、溯源和贡献要求见 [docs/DICTIONARY_GUIDE.md](docs/DICTIONARY_GUIDE.md)。本工具执行字面字符串替换，不解析 JavaScript，也不验证安装包签名或来源。每个替换只针对原始文件中预先找到的匹配区间；新译文不会再次扫描或级联替换。规则的实际匹配区间若互相重叠，预览会报错。`bundle_sha256` 仅组合应用版本与两个目标文件的哈希，不代表整个安装包的完整性。

运行测试：

```sh
python -m unittest discover -s tests -v
```

## 许可

MIT 许可适用于本仓库的原创代码。仓库不分发 GitHub Desktop 程序文件或应用资源；产品名称及相关权利归各自权利人所有。词典数据需要单独声明来源和许可，MIT 代码许可不会自动覆盖词典。详见 [LICENSE](LICENSE) 和 [docs/PROVENANCE.md](docs/PROVENANCE.md)。
