# GitHub Desktop 4.0.0 简体中文试用词典（macos arm64）

这份记录说明词典对应的上游应用包、目标 JavaScript bundle 摘要和离线校验结果。它只描述词典与来源，不分发 GitHub Desktop 安装包。

## 锁定对象

- 词典：[github-desktop-4.0.0-macos-arm64.json](github-desktop-4.0.0-macos-arm64.json)
- 词典 SHA-256：07a4eec713865848d4b81106a9e7f5623da4604a0c509d507e800bad132a5ab1
- 应用版本：4.0.0
- 平台与架构：macos / arm64
- source bundle SHA-256：dfdeaad90dc1e607331b52cd8f1befb37d290dd8666d6f23f1c97b86b34a2a63
- 上游包：https://github.com/desktop/desktop/releases/download/release-4.0.0/GitHub.Desktop-arm64.zip
- 上游包 SHA-256：75bb26d344a6a480e02a7d8336bb59bfc8464d89fc9999515215b06186dcd3fc
- 上游格式：zip；包内应用路径：GitHub Desktop.app/Contents/Resources/app/

source_bundle_sha256 由应用版本以及原始 main.js、renderer.js 的 SHA-256 按项目核心逻辑计算。版本或摘要不匹配时，预览与应用必须拒绝继续。

## 覆盖与校验

- 上游整包摘要已与 GitHub 官方发布 API 的同名资产 digest 比对一致。
- 保留规则：667 条；实际命中：844 次。
- 规则来自 Windows GitHub Desktop 4.0.0 词典中能够在此上游包精确匹配的条目；未命中的条目没有跨版本强行套用。
- core._apply_rules 对原始 bundle 执行时没有 warning，且每条规则的实际命中数与词典中的 expected_matches 一致。
- 原始和本地化后的 main.js、renderer.js 均通过 node --check；Acorn token 检查确认可执行 token 未被改写，变化限定在字符串、模板文本和既有英文复数后缀规则。

| 文件 | 原始 SHA-256 | 本地化 SHA-256 |
| --- | --- | --- |
| main.js | 4c283052a236cc77038e26cda6d0756dd526fb041f0344464c904368a2d97c5b | 3171874874710ab75e3a1ce0aa7afcb2a9af7845d319e92734e94c96f7b1901a |
| renderer.js | e495c85767d5aa59f324fca0b1b72ea06b4e06598a7e0c273a9d6fab222a4eaa | 321cc9543c040168543a8a114ceb6a72f434180282567cae43dcbd322ace6ea4 |

## 平台说明

这是 GitHub 官方 4.0.0 macOS 应用包的架构特定版本。修改 .app 内 JavaScript 会破坏原始代码签名；本项目只允许在用户目录生成副本，并在副本上执行平台要求的后续签名准备。原安装保持不变，不能把副本视为 GitHub 官方签名版本。

## 复现

1. 从上面的链接下载包，在运行脚本前用 SHA-256 校验值确认文件完整。
2. 将包保存为 tools/derive_platform_dictionaries.py 默认的 .local/platform-downloads 目录对应文件名。
3. 在项目根目录运行 python tools/derive_platform_dictionaries.py。脚本只提取白名单中的 package.json、main.js 和 renderer.js，并把临时文件写入被 .gitignore 忽略的 .local/platform-dictionaries。
4. 预览时使用 python -m gdt_localizer preview --app <独立 app 目录> --dictionary dictionaries/zh-CN/github-desktop-4.0.0-macos-arm64.json --json，确认摘要、规则命中和 warnings 均符合本记录。

## 许可与边界

上游英文片段及必要上下文来自 GitHub Desktop 的 MIT 许可（https://github.com/desktop/desktop/blob/0f104a1856ec3006c763802ce5cc4fb24d7628a0/LICENSE）；本记录不改变上游权利。新增简体中文译文和规则编排由 OpenAI Codex 按该版本上下文撰写，拟单独采用 MIT 许可，但尚无权利人对新增内容的独立授权确认。请不要仅依据本仓库代码的 MIT 许可推断第三方应用或这些译文的再分发权。

词典只覆盖能够稳定匹配的静态文案。动态拼接句子、教程、Copilot、网络/Git 错误、系统对话框和用户内容仍可能显示英文或中英混排；尚未在 macOS、Linux 的真实桌面环境中完成完整人工界面审校。

保留上游版权与许可声明如下。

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
