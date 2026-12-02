# 全目录行业交接

当前路线覆盖所有 52 个行业版次。按[支持清单](docs/USER_STANDARD_SUPPORT.md)选择企业所属行业，先核对已实现工况和暂缓事项。年度记录新增的原始填报明细从保存时的字段名称和单位生成。后续按各标准报告章及附录复核格式、数据来源和计算过程，逐项登记正式验收结果。

# Windows 产品实施交接

Windows 默认启动全目录配置，包含炭素和另外 51 个测试行业版次。当前审查结果、处理决定和恢复步骤见[实施报告](IMPLEMENTATION_REPORT.md)。以下命令分别打开炭素和建筑石膏独立配置。

```powershell
python -m apps.carbon_accounting_desktop --standard-profile carbon-material
python -m apps.carbon_accounting_desktop --standard-profile building-gypsum
```

- [架构](docs/architecture/STANDARD_CAPABILITY_ARCHITECTURE.md)记录本机未完成草稿与实际载荷版次能力。独立配置按已保存的标准与版次加载项目和冻结记录。
- [实施报告](IMPLEMENTATION_REPORT.md)及[逐项矩阵](docs/governance/GHG_53_INTEGRATION_VERIFICATION_MATRIX.md)记录当前回归和 53 项基线证据。通则承担配套规则，炭素走专用十源链，石膏继续走其年度核算方式。
- 旧项目沿用输入封套和本机业务草稿。历史记录按原快照及分页读取。后续独立验收按[路线](REFERENCE_STANDARD_ROADMAP.md)和[问题台账](STANDARD_ISSUES_REGISTER.md)检查已实现及受限的工况。
