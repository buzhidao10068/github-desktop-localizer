# 版本锁定词典指南

## v0.6.0 下载与使用

v0.6.0 的图形程序内置四份版本锁定词典，通常不必另行下载 JSON。Release 也单独附上这四份 JSON、各自的来源与许可说明（`.provenance.md`）以及覆盖附件的 `SHA256SUMS`。JSON 是 Localizer 的替换规则，不是 GitHub Desktop 自带的语言文件；不要用只含译文的 JS 文件整体替换应用资源。

| 目标系统 | GitHub Desktop 目标 | 对应独立词典 |
| --- | --- | --- |
| Windows x64 | 官方 4.0.0 | [github-desktop-4.0.0.json](../dictionaries/zh-CN/github-desktop-4.0.0.json) |
| macOS x64 | 官方 4.0.0 | [github-desktop-4.0.0-macos-x64.json](../dictionaries/zh-CN/github-desktop-4.0.0-macos-x64.json) |
| macOS arm64 | 官方 4.0.0 | [github-desktop-4.0.0-macos-arm64.json](../dictionaries/zh-CN/github-desktop-4.0.0-macos-arm64.json) |
| Linux x64 | shiftkey/desktop 社区版 3.4.13-linux1 | [github-desktop-3.4.13-linux1-linux-x64.json](../dictionaries/zh-CN/github-desktop-3.4.13-linux1-linux-x64.json) |

Release 程序附件为 Windows 的 `GitHubDesktopLocalizer.exe`、macOS x64 和 arm64 各自的 ZIP，以及 Linux x64 的 tar.gz。先下载适合自己操作系统和架构的程序；macOS 与 Linux 需先解压。运行程序后，先退出 GitHub Desktop，选择安装目录并生成预览。确认目标版本、预览摘要和规则命中无误后，点击“应用词典…”。版本、架构对应的 JS 摘要不匹配时，程序会拒绝应用；不要修改词典里的版本或摘要来绕过检查。

Windows 版在所选安装上备份后应用。macOS 与 Linux 版会在用户目录建立独立副本，保留原安装；应用后点“打开汉化版”启动副本。需要恢复时，先退出 GitHub Desktop，在“备份与恢复”页选择该副本对应的备份。恢复后也可用“打开汉化版”启动。

macOS 包未经 Apple 公证；首次运行可能需要在系统安全设置中手动允许。汉化后的副本使用本机临时签名，不再具有 GitHub 官方应用的原始签名。Linux 仅适配 shiftkey/desktop 的 x64 社区构建，不是 GitHub 官方 Linux 版本；运行还依赖发行版提供的桌面库和 Chromium sandbox 环境。Linux 原生包以 Ubuntu 22.04 x64 为构建基线，其他发行版需自行验证。

如果使用命令行或自行管理词典，可在 [JSON 格式](#json-格式) 查看结构。每个文件旁的 `.provenance.md` 记录了对应包、规则数量、摘要、验证范围和许可来源。`template` 命令只生成占位示例；制作词典时必须针对有权使用的精确版本重新采集和验证。

源码、wheel 和 sdist 也随附这些词典。在 GUI 选择安装目录，或在 CLI 的 `preview`、`offline-build`、`apply` 中省略 `--dictionary`，工具会按版本与 bundle 摘要查找匹配词典。找不到时可用“打开…”或 `--dictionary` 指定自己的词典。CLI 的 `apply` 修改明确选择的目录，不自动创建 GUI 使用的用户副本；应用和离线构建仍须提供本次预览得到的两项摘要。

## JSON 格式

词典必须是 UTF-8 JSON 对象，`schema_version` 为 `1`，`target_app` 为 `GitHub Desktop`，并提供准确的 `source_version` 与非空 `rules` 数组。当前实现最多接受 5 MiB、50,000 条规则。例子中的字符串仅展示格式，与应用实际文本无关：

```json
{
  "schema_version": 1,
  "target_app": "GitHub Desktop",
  "source_version": "3.7.1",
  "source_bundle_sha256": "0000000000000000000000000000000000000000000000000000000000000000",
  "rules": [
    {
      "id": "example-open-repository",
      "file": "renderer.js",
      "source": "Example source text",
      "replacement": "示例译文",
      "expected_matches": 1,
      "group": "example only; replace before use"
    }
  ]
}
```

示例中的全零 `source_bundle_sha256` 只是格式占位值，不可直接用于真实词典。该字段可省略；填写时必须是 64 位十六进制 SHA-256，工具会要求目标安装与其匹配。

每条规则使用以下字段：

- `id`：非空且在该词典中唯一的规则标识。
- `file`：只能是 `main.js` 或 `renderer.js`。
- `source`：要匹配的非空原文字符串。
- `replacement`：非空译文，且不能与 `source` 相同。
- `expected_matches`：正整数，表示该原文在所选目标文件中预期出现的次数。
- `group`：可选字符串，用于词典作者标注分组。
- `source_bundle_sha256`：可选的根级字段，用于锁定 `preview --json` 输出的 `bundle_sha256`。

当前实现按 UTF-8 解码后做区分大小写的原样字符串匹配，不解析 JavaScript、不使用正则表达式、不做 Unicode 归一化或上下文识别。每条规则从原始文件开头向后查找，按非重叠出现次数统计命中。所有规则的匹配区间都基于同一份原始文件计算，再一次性组装替换结果；新译文不会再次扫描，因此不同规则之间不会因译文内容而级联。只有不同规则在原始文件中的实际匹配区间相交时才会拒绝该文件；原文字符串彼此包含本身并非全局禁令，但如果它们在当前文件中命中重叠区域，预览会报错。输入文件若带 UTF-8 BOM，应用时会保留 BOM。

当前加载器会忽略未识别的 JSON 字段，不会对额外元数据或许可声明做校验。因此，来源证明和词典许可应写入旁侧说明文件，不能假设写在 JSON 的自定义字段里就会被工具验证。

## 创建与验证

1. 在自己的 GitHub Desktop 安装上查看实际版本。工具从目标目录的 `package.json` 读取版本；`source_version` 必须填写这一版本，不能用 `latest`、版本范围或兼容列表。
2. 对该版本运行 `template`，在本地词典中填写需要的规则。为每个目标文件分别核实原文及其出现次数；避免一次匹配多个含义不同的 UI 语境。
3. 使用同一安装运行 `preview --json`，审阅实际 diff、`main.js` 和 `renderer.js` 原始哈希、预期命中数与报告的 `bundle_sha256`。每条规则都必须显示 `matches_expected: true`。不匹配时不要 `apply`。
4. 保存一份与词典并列的来源记录，至少写明 GitHub Desktop 版本、测试的操作系统、采集日期、预览得到的 `bundle_sha256`、两个目标文件的原始 SHA-256、规则数量及源文本/译文作者和来源。说明只记录必要的溯源信息，不附带应用文件。
5. 每个应用版本提交单独的词典文件和来源记录。更新版本时重新采集并验证，不能仅修改旧 JSON 中的 `source_version`。

`bundle_sha256` 是版本号与 `main.js`、`renderer.js` 哈希的组合值；它不覆盖 GitHub Desktop 安装包中的其他文件，不证明安装包来自官方，也不由词典解析器校验。运行 `apply` 时，必须把本次 `preview --json` 输出的 `bundle_sha256` 和 `dictionary_sha256` 分别通过 `--confirm-bundle-hash` 与 `--confirm-dictionary-sha256` 传入。这样，若目标文件或词典在预览后变化，工具会拒绝继续写入。

## 导入已有的本地 `.zh` 文件

`import-legacy` 读取用户提供的 UTF-8 文件（可带 BOM），每个非空行必须恰好包含四个字段：

```text
Example source>*.*<示例译文>*.*<example group>*.*<renderer.js
```

这个示例只展示格式。第一字段是原文，第二字段是译文，第三字段是分组（可留空），第四字段必须为 `main.js` 或 `renderer.js`，不接受其他文件名。字段不能含 NUL 或控制字符；原文、译文和分组可含制表符。导入不解析 JavaScript 转义，也不会把字面量 `\n` 自动变成换行。

```powershell
$Import = ".\.local\import-3.7.1"
& $Gdt import-legacy --input ".\my-dictionary.zh" `
  --app $App `
  --source-version "3.7.1" `
  --output $Import `
  --source "填写实际取得来源" `
  --author "填写词典作者；不明时填 unknown" `
  --license "填写实际数据许可；不明时填 unknown"

$Dictionary = Join-Path $Import "dictionary.json"
& $Gdt preview --app $App --dictionary $Dictionary --json
```

`--source-version` 必须与所选安装的 `package.json` 版本一致。工具在当前两份 JavaScript 文件中实测每条原文的非重叠命中次数，将其保存为 `expected_matches`，并将安装摘要保存为 `source_bundle_sha256`。因此，导入会把规则绑定到当前文件状态；它不判断当前安装是否来自官方，也不能证明旧词典本来适配这一版本。请在未被修改的可信安装上准备词典，再逐条检查 diff 和译文语境。

默认使用严格模式。以下选项必须明确传入，处理结果会分别记录在 `provenance.json` 中：

- `--deduplicate-identical`：仅合并同一目标文件中原文和译文都相同的重复记录，保留第一条及其分组，并记录被合并的行号与分组。译文不同的重复原文始终报错。
- `--skip-inactive`：跳过并记录空译文或译文与原文相同的记录。
- `--skip-missing`：跳过并记录原文在当前目标文件中未命中的记录。被跳过的内容不会进入生成词典，不能据此宣称这些界面已汉化。

存在真实匹配区间交叠、非法格式、控制字符、未支持的目标文件、超出大小限制等情况时仍会拒绝导入。没有任何可用规则时不生成词典。输出目录必须尚不存在，且不得位于所选应用安装树内；导入不修改安装文件。导入结果不能自动解决旧词典的冲突或应用升级造成的变化。

来源记录包含输入文件摘要、生成词典摘要、应用版本、bundle 摘要、规则数量和跳过或合并的明细；`declared_by_user` 保存用户填写的来源、作者与许可，并明确标记 `declarations_verified: false`。这些声明不会被独立验证，填写 `unknown` 也不会产生再分发授权。`.local/` 已被 Git 忽略；准备公开词典时，应在核实许可和内容后另行整理可提交的数据与说明。

## 离线构建与恢复文件

离线文件命令使用同一套版本锁定词典和文本匹配规则。先对目标安装运行 `preview --json`，核实版本、文件摘要、所有规则的实际命中数和 diff，再将词典用于 `offline-build`。它把本地化后的 `main.js`、`renderer.js` 和来源清单写到用户指定的新目录，不改写该安装。

`export` 将所选安装当前可读取的 `main.js`、`renderer.js` 和来源清单写到一个新目录。`offline-restore` 读取这样的导出目录，校验导出文件与来源清单相符后，将其中的文件写入另一个新目录，作为恢复覆盖文件。该校验只证明导出内容与清单记录一致，不证明原始安装是官方版本或文件来自官方发行包。导出目录和两个输出目录都应保留为独立目录；`export`、`offline-build` 与 `offline-restore` 均拒绝已存在的输出目录，不会覆盖或复用它。

示例：

```powershell
$Export = ".\exports\github-desktop-3.7.1"
$Offline = ".\build\github-desktop-zh-CN-3.7.1"
$RestoreFiles = ".\build\github-desktop-restore-3.7.1"

& $Gdt export --app $App --output $Export
$Preview = & $Gdt preview --app $App --dictionary $Dictionary --json | ConvertFrom-Json
& $Gdt offline-build `
  --app $App `
  --output $Offline `
  --dictionary $Dictionary `
  --confirm-bundle-hash $Preview.bundle_sha256 `
  --confirm-dictionary-sha256 $Preview.dictionary_sha256
& $Gdt offline-restore --app $App --source-export $Export --output $RestoreFiles
```

`offline-restore` 的 `--app` 用于保护所选安装树；恢复文件仍从 `--source-export` 读取。以上命令只生成工作文件，不自动安装或应用覆盖文件。版本变化后，用户须重新审阅预览结果，再明确运行 `apply`；工具没有后台计划任务或静默重应用功能。

## 贡献要求

- 只贡献作者有权提交的译文和最少量的必要源字符串。提交者须声明源文本的取得方式、译文作者以及明确的数据许可；MIT 代码许可不会自动覆盖词典。
- 不提交 EXE、安装包、`.asar`、完整 `main.js` / `renderer.js`、复制的旧词库、截图包或其他上游资源。不要把工具示例或未验证机翻标为正式词条。
- 词典文件路径应包含语言和精确版本，例如 `dictionaries/zh-CN/github-desktop-4.0.0.json`。同目录放置相应来源记录，例如 `github-desktop-4.0.0.provenance.md`。
- PR 说明应包含目标 GitHub Desktop 版本、测试系统、预览摘要、规则条数、许可声明及 `preview --json` 结果的审阅者说明。不要将本机用户名、完整个人路径或其他私人信息写入记录。
- 只接受对已列支持范围有效、可由另一位维护者复核的词典。仓库作者不会因提交词典而声称拥有 GitHub Desktop 文本或第三方翻译的权利。

## 应用与恢复

首次应用前，先完整审阅 `preview --json` 中的 diff，并确认应用已关闭。`apply` 需要 `--yes`、本次预览的 bundle 摘要和词典摘要，执行前会备份原文件。恢复时，工具仅会在路径、版本和当前文件哈希都匹配备份记录时写回；如果文件被用户编辑或被应用更新替换，恢复会拒绝覆盖。备份并不是词典来源证明，也不能替代应用安装包备份。
