# 国家因子库修订、业务取值与历史追溯验收

## 平台与标准预检查

业务基线为 e320829（PR #71），中央锁定提交为 ee5feb0cc34dbd99790500fadd0c4c932e202a20。沿用 Architecture V2.1 的正式记录冻结、报告读取快照及分层约束，沿用 Numeric v1 已采用的 Decimal 40 位项目配置和正式全值比较。本轮属本地缺陷修复，中央合同与数据库迁移均无变更。相关产品决定为 GHG-POL-NCSC-001、GHG-POL-NCSC-002，含氟气体对应关系见 GHG-STD-32151-17-002。标准条款与产品采用国家库的决定分别保存在[标准问题台账](STANDARD_ISSUES_REGISTER.md)。

## 业务反例与合法输入

| 工况 | 正式核算的验收条件 |
|---|---|
| 电网企业线损 | 任意网址和手填 0.99 不能作为主管部门发布值。宁夏 2022 年 40 MWh 对应已核验值 0.5857，线损排放 23.4280 tCO₂e。 |
| 零因子购电 | 按标准版次校验相应的合同、结算、绿证或直供资料。旧类别和新表单使用同一判定，资料欠缺可保留项目。 |
| 含氟产品生产 | 排放率与全球变暖潜势分别追溯。HFC-134a 对应表 C.4 的 1300；产量 10 t、气体排放量 0.05 t 时为 65 tCO₂e，误用 1 或 6630 必须阻断。 |
| 铜冶炼购售电 | 购入 40 MWh 市场化非化石电及 60 MWh 剩余组合电，同时输出 5 MWh 全国平均电时，按各自方向计得 33.9230。 |

## 数据与历史证据

新包 ncsc-verified-v21 保留原有 991 条原表资料及 2,018 个适用绑定。条目、绑定和包分别记版本。对上一批准包运行以下命令，得到规范化 SHA-256 为 fe3d36ddd4b0ccd36ca1129086388c7f46f08177d05285015c023cba43d92bdb。撤回、替换、更正和适用范围变化的发布与回放步骤见[因子库发布规程](docs/governance/NCSC_FACTOR_RELEASE_PROTOCOL.md)。

~~~powershell
python scripts/validate_national_factor_release.py --previous-ref e320829
~~~

在两条 PR #71 既有电网正式记录的数据库副本上，通过正式报告入口加载原导出的补充资料，禁用计算器和因子解析器，重新生成 Word。两份 word/document.xml 均与原导出逐字节相同，原数据库摘要未变。正文 SHA-256 分别为 b8c2e62003f0defc64356e296e33f99a6166071241133359a39325987733f589、3fe1778b7a5acb2ce8e2bca1b52dfe2709af58b596cd95d13f684bf88dc32c62。

## 测试入口

本地 Windows Python 3.12.14 的以下 7 个测试模块共通过 84 项，含 Qt 目录查询、历史兼容、创建记录、Word、生命周期、工业过程和年度核算；同期 test_ncsc*.py 专项通过 48 项，两组有重叠。

~~~powershell
python -m unittest tests.test_p3_df_factors tests.test_p3_c_records_ui tests.test_ncsc_factor_lifecycle tests.test_ncsc_industrial_process tests.test_annual_national_factor_policy tests.test_energy_enterprise_word tests.test_ncsc_carbon_defaults
python -m unittest discover -s tests -t . -p 'test_ncsc*.py'
~~~

全量 Windows 合并候选、PR 头成品、独立标准宿主与离线验收的状态和日志，可从[本仓 Windows CI](https://github.com/adgo07/GHGTOOL/actions/workflows/windows-ci.yml)按对应 PR 提交查阅。历次标准版次的支持条件见[53 版清单](docs/governance/NCSC_FINAL_MATCHING_CATALOG.md)。

本地完整 Windows 宿主首轮成品探针运行 scripts/smoke_standalone.py。51 个年度行业正例的总量逐项匹配，19 个不可采用来源的用例均阻断；炭素独立算例从 Excel、保存项目、IF97 到正式记录及 Word 为 0.36463733747012286000 tCO₂。通则随行业使用。两次隔离启动均成功。
