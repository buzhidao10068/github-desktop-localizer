# GitHub Desktop Localizer

这款非官方工具可为已安装的 GitHub Desktop 应用中文词典，修改前会自动备份原文件。

`main` 分支附带 **GitHub Desktop 4.0.0（Windows x64）简体中文试用词典**。它只翻译部分菜单和界面，仍会看到英文。词典仅在官方构建上做过离线验证，详见[覆盖范围与来源](dictionaries/zh-CN/github-desktop-4.0.0.provenance.md)。

## 下载和启动（Windows）

请先安装带 Tkinter 的 [Python 3.10 或更高版本](https://www.python.org/downloads/)。无需安装其他 Python 依赖。

1. 下载 [main 源码 ZIP（含词典）](https://github.com/buzhidao10068/github-desktop-localizer/archive/refs/heads/main.zip)，右键选择“全部解压”。
2. 打开同时含有 `README.md` 和 `gdt_localizer` 的文件夹，在地址栏输入 `powershell` 并回车。
3. 运行以下命令启动助手。

   ```powershell
   py -3 -m gdt_localizer.gui
   ```

**已有 v0.3.0 工具？** 该版本发布页的源码 ZIP 不含此词典。打开 [GitHub 上的 JSON 文件页](https://github.com/buzhidao10068/github-desktop-localizer/blob/main/dictionaries/zh-CN/github-desktop-4.0.0.json)，点“Download raw file”单独下载，稍后在助手中手动打开。

## 预览和应用

1. 完全退出 GitHub Desktop，在助手的“检测到的版本”中选 **4.0.0**。若未列出，点“选择目录…”选择安装目录，例如 `%LOCALAPPDATA%\GitHubDesktop\app-4.0.0`。
2. 查看“词典文件”。若未自动载入，点“打开…”选择 `dictionaries/zh-CN/github-desktop-4.0.0.json` 或单独下载的 JSON。
3. 在“预览与应用”页点“生成只读预览”。检查每条规则都显示 ✓、没有警告，并在“统一 diff”里核对译文。
4. 点“应用词典…”并确认。看到成功提示后，重新打开 GitHub Desktop。

词典同时锁定版本号和 bundle 摘要（由版本号、`main.js` 和 `renderer.js` 的 SHA-256 计算）。即使版本相同，文件不同也会拒绝预览。若校验失败或应用已更新，请换用匹配的词典并重新预览，勿修改版本或删除摘要来绕过检查。

## 恢复原文件

1. 完全退出 GitHub Desktop，在助手中选中原版本和安装目录。
2. 在“备份与恢复”页点“刷新备份”，按时间、版本和安装目录选中对应备份。
3. 点“恢复选中备份…”并确认。恢复成功后重新打开 GitHub Desktop。

如果版本、安装目录或文件内容已发生变化，工具会拒绝覆盖。

## 其他平台和进阶用法

- macOS 和 Linux 可用 `python3 -m gdt_localizer.gui` 启动助手，需安装 Tkinter 并自备匹配的词典。
- 运行 `py -3 -m gdt_localizer --help` 查看命令。制作词典、导入旧版 `.zh`、从本地 `.nupkg` 导出及离线操作见[词典指南](docs/DICTIONARY_GUIDE.md)。

## 支持范围与许可

工具仅对 `resources/app` 下 UTF-8 格式的 `main.js` 和 `renderer.js` 做文本替换，不解包 `.asar`。能翻译哪些内容取决于词典。详见[功能对照](docs/FEATURES.md)和[来源说明](docs/PROVENANCE.md)。

本仓库原创代码采用 [MIT 许可](LICENSE)。词典中的英文片段、译文和规则编排见[词典许可说明](dictionaries/zh-CN/github-desktop-4.0.0.provenance.md#文案与许可)。
