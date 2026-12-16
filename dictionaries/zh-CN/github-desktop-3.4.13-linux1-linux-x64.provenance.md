# GitHub Desktop 3.4.13-linux1 简体中文试用词典（linux x64）

这份记录说明词典对应的上游应用包、目标 JavaScript bundle 摘要和离线校验结果。它只描述词典与来源，不分发 GitHub Desktop 安装包。

## 锁定对象

- 词典：[github-desktop-3.4.13-linux1-linux-x64.json](github-desktop-3.4.13-linux1-linux-x64.json)
- 词典 SHA-256：b5c962170a32de78d60e40ee7114086a816a945b0d875f9c3c42cdf72d9a00d4
- 应用版本：3.4.13-linux1
- 平台与架构：linux / x64
- source bundle SHA-256：e48e9381d2083edb11346ad623a8482558a2bdf8099f4e3d492d617baea4eb4d
- 上游包：https://github.com/shiftkey/desktop/releases/download/release-3.4.13-linux1/GitHubDesktop-linux-amd64-3.4.13-linux1.deb
- 上游包 SHA-256：8b5577761c7900cac2896b5fbc1d88f5aea48b6ce771437262be2a66ab38d987
- 上游格式：deb；包内应用路径：usr/lib/github-desktop/resources/app/

source_bundle_sha256 由应用版本以及原始 main.js、renderer.js 的 SHA-256 按项目核心逻辑计算。版本或摘要不匹配时，预览与应用必须拒绝继续。

## 覆盖与校验

- 上游整包摘要已与该社区发布提供的 [同名 .deb.sha256 校验附件](https://github.com/shiftkey/desktop/releases/download/release-3.4.13-linux1/GitHubDesktop-linux-amd64-3.4.13-linux1.deb.sha256)比对一致；该旧发布的 API asset digest 为空，未把它当作摘要来源。
- 保留规则：667 条；实际命中：828 次。
- 规则来自 Windows GitHub Desktop 4.0.0 词典中能够在此上游包精确匹配的条目；未命中的条目没有跨版本强行套用。
- core._apply_rules 对原始 bundle 执行时没有 warning，且每条规则的实际命中数与词典中的 expected_matches 一致。
- 原始和本地化后的 main.js、renderer.js 均通过 node --check；Acorn token 检查确认可执行 token 未被改写，变化限定在字符串、模板文本和既有英文复数后缀规则。

| 文件 | 原始 SHA-256 | 本地化 SHA-256 |
| --- | --- | --- |
| main.js | c6970f5dba20d9bed9bb0660415995ad9757b3ef48f6ac37507b5510bb4ed7d7 | 45c31b06e1d49ab8c08384ed54f3c11e225e0865e34420655b6ac4523f693aac |
| renderer.js | fca316b26a86f9ebbbf697a87812d6855c34b593442044d313b53ea0f03bcb82 | 63af6fb18e9fe24163ac13b3ce96ef0f3fe93f3677a8916bb306fb1d4f7b2126 |

## 平台说明

Linux 目标来自 shiftkey/desktop 社区版发布 release-3.4.13-linux1，因为 GitHub 官方 GitHub Desktop 没有 Linux 官方版本。它的 package.json 标识为 github-desktop、产品名为 GitHub Desktop、bundle ID 为 com.github.GitHubClient。该来源不能表述为 GitHub 官方 Linux 构建。

GUI 会自动在当前用户目录生成汉化副本，保留原安装，无需先手动复制。命令行 apply 会直接修改指定目录，使用前需自行准备可写副本。

## 复现

1. 从上面的链接下载包，在运行脚本前用 SHA-256 校验值确认文件完整。
2. 将包保存为 tools/derive_platform_dictionaries.py 默认的 .local/platform-downloads 目录对应文件名。
3. 在项目根目录运行 python tools/derive_platform_dictionaries.py。脚本只提取白名单中的 package.json、main.js 和 renderer.js，并把临时文件写入被 .gitignore 忽略的 .local/platform-dictionaries。
4. 预览时使用 python -m gdt_localizer preview --app <独立 app 目录> --dictionary dictionaries/zh-CN/github-desktop-3.4.13-linux1-linux-x64.json --json，确认摘要、规则命中和 warnings 均符合本记录。

## 许可与边界

本目标的上游英文片段及必要上下文来自 shiftkey/desktop 社区版 release-3.4.13-linux1（提交 2b2484a3d4b439b36e43c207013252e1ac859bb0），该版本的 LICENSE 为 MIT（https://github.com/shiftkey/desktop/blob/2b2484a3d4b439b36e43c207013252e1ac859bb0/LICENSE），保留 GitHub, Inc. 的版权声明。规则沿用的 Windows 4.0.0 文案来源同时遵循 GitHub Desktop 的 MIT 许可（https://github.com/desktop/desktop/blob/0f104a1856ec3006c763802ce5cc4fb24d7628a0/LICENSE）。本记录不改变上游权利。新增简体中文译文和规则编排由 OpenAI Codex 按该版本上下文撰写，拟单独采用 MIT 许可，但尚无权利人对新增内容的独立授权确认。请不要仅依据本仓库代码的 MIT 许可推断第三方应用或这些译文的再分发权。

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
