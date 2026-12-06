# 青舟温室气体排放核算软件

面向 Windows x64 的离线桌面应用，用于录入企业温室气体排放数据、生成核算记录和导出 Word 报告（编制稿）。

## 安装与使用

<!-- release-summary:start -->
当前发行系列为 Windows x64 1.1.0 Beta 1 全行业测试版，可从[发行页](https://github.com/adgo07/GHGTOOL/releases/tag/v1.1.0-beta.1)下载安装包。安装后从开始菜单启动。
<!-- release-summary:end -->

- [安装、备份和卸载](docs/DELIVERY.md)
- [标准核算范围与填报清单](docs/USER_STANDARD_SUPPORT.md)
- [问题反馈](https://github.com/adgo07/GHGTOOL/issues)

<!-- release-paths:start -->
数据目录为 `%LOCALAPPDATA%\QingzhouEnergySuite\carbon_accounting\data`。日志目录为 `%LOCALAPPDATA%\QingzhouEnergySuite\carbon_accounting\logs`。
<!-- release-paths:end -->

以下界面说明随当前源码维护。已发布 Beta 1 的界面和随包材料见其发行页。

## 核算与核对依据

在「标准库」核对行业、标准版本与适用范围，然后新建核算，或使用对应版次的 Excel 模板。成功核算会新增一条只读的核算记录。Word 报告（编制稿）使用该次记录中的数据，正式提交前请核对附表并完成签署。

在「参数与因子库」可查询国家温室气体排放因子及公开出处，或按标准版本、年度和活动条件查询适用值。缺少所选方法要求的依据时，可先保存项目，待补齐后再核算。已保存记录中的取值依据可在该次记录中查看。

## 开发与维护

见[源码运行、构建和验收](docs/engineering/WINDOWS_RELEASE.md)。
