# 版本锁定词典指南

本仓库目前不附带可直接应用的 GitHub Desktop 中文词典。`template` 命令生成的规则是占位示例，不是翻译，也不能当作任何真实版本的兼容证明。词典作者应在自己有权使用的 GitHub Desktop 安装副本上逐版本采集和验证。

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
- 词典文件路径应包含语言和精确版本，例如 `dictionaries/zh-CN/github-desktop-3.7.1.json`；同目录放置相应来源记录，例如 `github-desktop-3.7.1.provenance.md`。仓库当前没有已核实来源和许可的正式词典。
- PR 说明应包含目标 GitHub Desktop 版本、测试系统、预览摘要、规则条数、许可声明及 `preview --json` 结果的审阅者说明。不要将本机用户名、完整个人路径或其他私人信息写入记录。
- 只接受对已列支持范围有效、可由另一位维护者复核的词典。仓库作者不会因提交词典而声称拥有 GitHub Desktop 文本或第三方翻译的权利。

## 应用与恢复

首次应用前，先完整审阅 `preview --json` 中的 diff，并确认应用已关闭。`apply` 需要 `--yes`、本次预览的 bundle 摘要和词典摘要，执行前会备份原文件。恢复时，工具仅会在路径、版本和当前文件哈希都匹配备份记录时写回；如果文件被用户编辑或被应用更新替换，恢复会拒绝覆盖。备份并不是词典来源证明，也不能替代应用安装包备份。
