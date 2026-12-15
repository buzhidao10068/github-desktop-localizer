# GitHub Desktop 4.0.0 简体中文试用词典

[打开词典文件](github-desktop-4.0.0.json)。仅在 Windows x64 官方 4.0.0 构建上做过离线验证。GUI 会核对版本号与 `source_bundle_sha256`，两者都匹配后才允许预览。摘要不符时，请保留锁定字段，勿直接改版本或删除摘要。

## 覆盖和限制

| 文件 | 规则数 | 原始文件命中次数 |
| --- | ---: | ---: |
| `main.js` | 81 | 81 |
| `renderer.js` | 841 | 1,072 |
| 合计 | 922 | 1,153 |

涵盖 Windows 主菜单、欢迎页、仓库列表、克隆和发布、同步、分支和工作树、更改、提交、差异、历史记录、选项及部分冲突和更新提示。多处共用的文案会重复计数，不能据此推算中文界面覆盖率。部分动态拼接的句子、教程、Copilot 界面、网络与 Git 错误仍可能显示英文或中英混排。未处理其他脚本、系统对话框、服务端文本或用户内容。

未启动或修改 GitHub Desktop，未实测窗口布局、菜单助记键和完整交互，也未在其他系统或架构上验证。译文尚待人工审校。

## 取得与校验

2026-12-15 在 Windows 上从 [GitHub 官方发布页](https://github.com/desktop/desktop/releases/tag/release-4.0.0)获取 [Windows x64 完整包](https://github.com/desktop/desktop/releases/download/release-4.0.0/GitHubDesktop-4.0.0-x64-full.nupkg)。[发布记录](https://api.github.com/repos/desktop/desktop/releases/tags/release-4.0.0)显示发布于 2026-12-11，`prerelease` 为 `false`。标签对应[上游提交](https://github.com/desktop/desktop/tree/0f104a1856ec3006c763802ce5cc4fb24d7628a0)。

| 校验对象 | SHA-256 |
| --- | --- |
| `GitHubDesktop-4.0.0-x64-full.nupkg`（288,883,625 字节） | `7b75cb617900cc0a825db979947736d58a5273f39bac5739c74b8fbfd94dc47d` |
| 原始 `main.js` | `2ccc3cf96c741385b2c3db619ca4e2106b807f1a2cf5714b2242bead6ac06a3f` |
| 原始 `renderer.js` | `45bf67c7c5752964d3cfe2b0da5fd21f27a0e8d6d68dfad57853fa8def21abbb` |
| `bundle_sha256` | `f95a7d3cccb8a6cb3472e401f5a649194cfdda31dcb566342c1ee303cc0b425e` |
| 本地化 `main.js` | `1ea3310f2fb86d66d1b238e0f5bbf921c46d9c28523e3b806729a8470b1bd689` |
| 本地化 `renderer.js` | `5aa921b2b39faa7ef1bc198ccbcec95725094eb08ff57e08fc0c9e919b456b03` |

复核时无需安装应用。请在项目根目录运行下列命令，并将 `$Package` 指向下载的完整包。

1. 用 `Get-FileHash -Algorithm SHA256 -LiteralPath $Package` 对照发布记录中同名资产的 `digest` 和上表。此次实测整包摘要相符，未做代码签名验证。
2. 以 ZIP 方式读取包。`GitHubDesktop.nuspec` 应标明 `GitHubDesktop`、`4.0.0`。将 `lib/net45/resources/app/` 下的 `package.json`、`main.js`、`renderer.js` 按原始字节复制到独立临时目录的 `resources/app/` 下。确认 `package.json` 的 `name` 为 `desktop`、`version` 为 `4.0.0`。将 `$App` 指向该临时 `resources/app`。
3. 运行 `python -m gdt_localizer preview --app $App --dictionary dictionaries/zh-CN/github-desktop-4.0.0.json --json`。检查 `files` 的原始和本地化摘要、`bundle_sha256` 与上表一致，`warnings` 为空，每条 `matches_expected` 均为 `true`。词典的换行符变化会改变 `dictionary_sha256`，请始终使用本次预览的值。

此次 GUI 控制器自动加载和手动打开均成功，预览与 CLI JSON 一致，没有匹配重叠或警告。分别将测试副本中的目标版本改为 `4.0.1`、摘要改为全零时，GUI 和核心均拒绝预览。用 `offline-build` 的核心接口生成独立输出后，两份脚本均通过 `node --check`。未执行 `apply`。

## 文案与许可

英文文案来自 GitHub, Inc. 发布的脚本。采集时结合包内 `main.js.map`、`renderer.js.map` 定位菜单与界面组件。对 `Changes`、`History`、`Delete` 等兼作程序标识的词，用邻近上下文限定替换位置。两处文件计数保留数字格式化，去除仅生成英文复数后缀的 `Wm` 插值。用 Acorn 8.15.0 对照离线输出与原始脚本，排除这两处插值后，字符串和模板文本以外的词法单元一致。

简体中文译文由 OpenAI Codex 按此版本上下文撰写，未导入旧词典。新增译文和规则编排拟单独采用 MIT 许可，尚无权利人确认授权的记录。请勿依据本仓库的代码许可推定这些内容已获再分发授权。

上游英文片段及匹配所需的上下文遵循 [GitHub Desktop 的 MIT 许可](https://github.com/desktop/desktop/blob/0f104a1856ec3006c763802ce5cc4fb24d7628a0/LICENSE)。保留其声明如下。

```text
Copyright (c) GitHub, Inc.

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
