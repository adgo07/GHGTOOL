# 多标准离线装配与能力

Windows 产品包含 53 项标准目录。GB/T 32150—2025 作为通则规则层，52 个行业版次各有核算入口。GB/T 32151.34—2024 炭素材料采用十源工作流，GB/T 32151.39—2025 建筑石膏采用年度工作流，本轮用这两个版次验证按标准独立装配。其他 50 个年度行业继续走既有年度编辑器与核算路径。行业实现范围、标准实施日期与正式支持状态分别维护，逐项结果见[验收矩阵](../governance/GHG_53_INTEGRATION_VERIFICATION_MATRIX.md)。

## 标准接入与共享逻辑

接入新的标准或修改支持范围时，以该标准正文、已批准 Mapping 和业务测试逐项对照：

- Fuel；
- Electricity；
- Heat / Steam；
- Parameter Resolution；
- Record / Trace；
- Report section。

两个标准的概念、单位、数据来源、校验和结果语义确实一致时，再抽取共享能力。存在可描述差异时，由标准适配器 specialize / override 并保留各自来源与测试；语义明显不同则保留标准专用实现。

Fuel、Electricity、Heat、Parameter Resolution、Report 与 Trace 的项目实现按实际共性复用。中央公共语义继续依据本仓 `platform-lock.json` 和对应 Frozen Contract。若业务需要超出中央契约的表达范围，按仓库治理流程提交证据。

标准开发按[产品路线](../../REFERENCE_STANDARD_ROADMAP.md)及中央 Standard Development Guide 执行。目录内行业的 Stage A/B/C 适用已批准的时间安排。正式支持按实际边界逐项接受 Stage D 验收，Windows 正式发行另过 RS05。

## Windows 装配与离线扩展

应用层用标准 ID 与精确版次注册核算服务、输入编解码器、Excel 适配器、报告模型和参考资料。Windows 装配按相同身份选取编辑器和桌面入口。公共页面处理导航、项目选择及记录身份。行业字段、分项结果、输入升级与专属提示由对应标准入口解释。已有项目按保存的标准版次打开，未知版次视为不可用。

Windows 源码及通用构建默认以 `full` 配置启动。验证独立装配时，可用 `python -m apps.carbon_accounting_desktop --standard-profile carbon-material` 或 `python -m apps.carbon_accounting_desktop --standard-profile building-gypsum` 启动对应工作流。专用构建在发布清单中固定其配置，并仅携带对应标准的行业实现。`StandardRegistry` 选择业务实现，桌面装配层通过 `StandardPresentation` 提供页面、已存项目路由、Excel 投影和记录呈现。

其他主机从 `packages.application.standard_profiles.standard_registry_for_profile` 选择业务注册。同一注册注入 `StandardRuntime`、目录查询及 `SQLiteProjectWorkspaceRepository`，使核算、历史项目和冻结报告使用同一身份。可用 `python -m unittest -v tests.test_independent_hosts` 复跑隔离的 Application 整链。

当前交付端为 Windows。其他平台可复用标准服务，并分别集成自己的界面、存储与离线资产。每个端须按实际能力声明可用的填报、预览、正式核算、记录和报告。开放正式核算前应验证该标准与 Numeric Profile 的 Conformance、本地规则与参考数据、持久化及适用的 IF97 后端与版本。当前生产注册在 `MOBILE_LITE` 和 `MINI_LITE` 均无开放能力。

## 草稿、输入和正式记录

| 注册项或持久化格式 | Windows 业务含义 |
| --- | --- |
| `LOCAL_DRAFT` | 52 个行业版次可在 `projects.sqlite` 保存和恢复本机未完成项目。允许空白、未确认项及未完成数值文本。 |
| `DRAFT` 与 `draft_versions` | 炭素另外保存内部 `InputDraft` v1，业务字段按原值保存。Qt 控件名称、下拉序号和其他呈现状态留在本机 `form_state`。 |
| 年度行业输入编解码器 | 建筑石膏和其他年度行业沿用行业业务输入 v1。活动表和企业字段保留在标准版次对应的输入封套中，存盘校验接受合法结构下的未完成数据。 |
| 正式核算 | 经 Application 校验后写入新的不可编辑 Record。报告读取同一冻结记录，项目及记录关联存于项目库。 |

草稿能力以离线端、标准版次和实际入口为准。输入载荷版次与草稿版次分别校验。未知版次、标准身份不匹配及不支持的载荷版本均明确失败，保存错误不覆盖已提交草稿。并发编辑检测项目修订并保护其他入口已保存的工作。旧炭素项目仍可按其历史本机输入读取。

`InputDraft`、行业输入封套及 `projects.sqlite` 都属于本项目的本机持久化设计。跨端 Workspace 交换需依照中央契约的独立发布流程。
