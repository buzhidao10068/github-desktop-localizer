# GitHub Desktop Localizer 0.5.0

本版本提供面向 Windows x64 的双击 GUI EXE，并单独附上未经修改的 `github-desktop-4.0.0.json` 词典和 `SHA256SUMS`。JSON 是本地化工具使用的翻译规则词典，不是 GitHub Desktop 原生语言文件；词典的来源、许可和有限覆盖范围见[来源说明](../dictionaries/zh-CN/github-desktop-4.0.0.provenance.md)。

## 下载与应用

从 [v0.5.0 Release](https://github.com/buzhidao10068/github-desktop-localizer/releases/tag/v0.5.0) 下载 EXE 和 JSON，并核对 `SHA256SUMS`。将未经重命名或编辑的 JSON 放在 EXE 同目录的 `dictionaries/zh-CN/github-desktop-4.0.0.json`，双击 EXE。先完全退出 GitHub Desktop；若词典未自动找到，可在窗口中点“打开…”选择 JSON。选择版本 4.0.0 后生成并检查只读预览，再确认应用。

程序校验目标版本和 `main.js`、`renderer.js` 的 bundle SHA-256，在原 JavaScript 文件中受控替换匹配文本，保留其他脚本内容。应用前自动备份原文件；版本、摘要、预览规则或备份校验不符，以及目标文件缺失时，操作会停止。不要用只含译文的文件覆盖原始 JavaScript，也不要修改词典锁定值绕过检查。

## 恢复

先完全退出 GitHub Desktop。在“备份与恢复”页刷新备份，按时间、版本和安装目录选中对应备份，再点“恢复选中备份…”。程序会再次核验应用已退出，并检查备份及当前目标；不匹配时拒绝恢复。成功后重新启动 GitHub Desktop。

本词典仅在 Windows x64 GitHub Desktop 4.0.0 指定官方构建上离线验证，覆盖部分界面文本。真实窗口、译文语境与覆盖率仍需人工检查；不扩大词典覆盖或来源声明。
