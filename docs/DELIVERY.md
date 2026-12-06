# Windows 测试版安装与使用

<!-- release-summary:start -->
当前发行系列为 Windows x64 1.1.0 Beta 1 全行业测试版，可从[发行页](https://github.com/adgo07/GHGTOOL/releases/tag/v1.1.0-beta.1)下载安装包。安装后从开始菜单启动。
<!-- release-summary:end -->

本文按当前源码的界面编写。已下载的 Beta 1 请优先参照随该安装包提供的使用说明，部分操作名称可能有差异。

## 安装与启动

<!-- release-install:start -->
双击 `GHGTOOL-1.1.0-beta.1-windows-x64-setup.exe`，按 Inno Setup 安装向导完成安装。程序按当前 Windows 用户安装，无需管理员权限或另装 Python。从开始菜单打开「青舟温室气体排放核算软件（测试版）」。也可在默认安装位置运行 `%LOCALAPPDATA%\Programs\Qingzhou\GHGTOOL-Beta\program\QingzhouCarbonAccounting.exe`。安装程序显示 1.1.0 Beta 1，Windows「已安装的应用」显示 1.1.0-beta.1。
<!-- release-install:end -->

下载后可在 PowerShell 中使用下列命令计算摘要，与发布页的 `SHA256SUMS.txt` 核对。该测试安装包未经 Authenticode 签名。

<!-- release-checksum:start -->
```powershell
Get-FileHash .\GHGTOOL-1.1.0-beta.1-windows-x64-setup.exe -Algorithm SHA256
```
<!-- release-checksum:end -->

## 核算与报告

按[标准核算范围与填报清单](USER_STANDARD_SUPPORT.md)核对行业、版次和填报条件。

<!-- release-accounting:start -->
- 炭素手工录入：从「新建核算」进入炭素材料专用流程，填写核算期间和各核算单元，点击「核算并生成记录」。需要保留草稿时使用「保存项目」。
- 其他行业手工录入：选择行业及适用版次，填写核算年度和活动明细，点击「保存项目」，再点击「核算并生成记录」。
- 炭素附录 B 导入：在「表格导入」中选择工作簿，点击「检查并预览工作簿」，核对提示后点击「保存有效核算单元为项目」。选择核算单元后，点击「核算并生成记录」。
- 其他行业表格导入：进入该行业的年度核算页，点击「导入年度 Excel 填报模板」。核对预览结果后点击「保存项目」，再点击「核算并生成记录」。

每次核算成功都会新增一条核算记录。记录可供查看和导出 Word 报告（编制稿）。正式提交前请补齐所需附表并完成签署。
<!-- release-accounting:end -->

## 数据、备份与卸载

<!-- release-data:start -->
数据目录为 `%LOCALAPPDATA%\QingzhouEnergySuite\carbon_accounting\data`。日志目录为 `%LOCALAPPDATA%\QingzhouEnergySuite\carbon_accounting\logs`。

测试版与此前使用同一数据位置的「青舟温室气体排放核算软件」版本共享当前 Windows 用户的数据目录。试用前请退出所有程序实例，完整备份数据目录及其中的 SQLite 附属文件。其中包括项目（projects.sqlite）、核算记录（records.sqlite）和已有的设置库（user.sqlite）。回退前请另存当前数据，再使用与完整备份相匹配的软件版本恢复。新版已迁移的数据应由相应版本打开。

从 Windows「设置 → 应用 → 已安装的应用」卸载。卸载会移除安装文件和快捷方式，项目、核算记录、设置和日志留在用户目录。
<!-- release-data:end -->

## 排障与反馈

安装后无法启动时，先核对 Windows 版本和安装包摘要，并查看日志（若已生成）。通过[问题反馈](https://github.com/adgo07/GHGTOOL/issues)提供软件版本、行业和标准版本、操作步骤及实际结果。提交前请移除企业名称、台账原文及其他敏感内容。
