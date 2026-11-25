# AGENTS.md — 青舟温室气体排放核算软件（GHGTOOL）

本文件只保留**本仓专属规则**与**青舟中央治理入口**；中央规则完整正文只在中央仓 `Qingzhou-contracts` 保留，本仓不复制。冲突时以本仓 `platform-lock.json` 锁定的 Frozen 权威文件为准。

## 1. 仓库身份

- Module ID `qz.carbon_accounting`；产品：青舟温室气体排放核算软件（Windows V1.1.0）；技术栈/平台：Python 3.12 + PySide6/Qt Widgets + SQLite，Windows x64。
- Canonical repository：`https://github.com/adgo07/GHGTOOL.git`。
- 当前 Reference Standard：`GB/T 32151.34—2024`（本仓当前称“炭素材料生产企业核算模块”，准确标准元数据以正式标准目录为准），并继续受 `GB/T 32150—2025` 通用规则约束。
- 最终产品目标：**完成一个正式 Windows 版本，使软件完整、可信地支持 GB/T 32151.34—2024 的正式核算业务**。“完整支持”指标准要求的软件支持链完整，不等于企业主数据、组织层级、CRM、审批、云端、全套报告或全部未来标准。
- 当前唯一产品路线：`REFERENCE_STANDARD_ROADMAP.md`（`GHG-RS01` ～ `GHG-RS06+`）。不得建立第二套平行路线文件。
- 实施交接 `HANDOFF.md`（当前阶段实施说明）；当前状态 `TASK_STATE.md`；当前工作包报告 `IMPLEMENTATION_REPORT.md`。一个阶段只能建立一个 Goal。

首条完整业务链仍以 GB/T 32150 与 GB/T 32151.34 为参考。2026-11-25 用户分两批授权目录内 53 项碳排放核算标准提前开展 Stage A/B/C。并行任务负责原九项及另外十项宁夏行业，共 19 项（含 1 项通则及 18 项行业标准）。本任务负责其余 34 项行业标准，两批合计 1 项通则、52 项行业标准。具体分工见唯一产品路线末节。按行业先核原文和独立测试预期，再设计实现，验证通过的能力可逐项开放。企业核算、分项试算及正式标准支持分别标注。未通过验收不得宣告 SUPPORTED。铝封存/钢铁电极等歧义登记并隔离受影响路径，焦化水蒸气共用炭素 IF97、导热油有计量热量使用 GJ。


### 1.1 仓库身份与本地执行环境

**仓库身份**以 GitHub owner/repository 与 `git origin` 为准，**不以本地文件夹名或绝对路径为准**：

| 仓库 | Canonical repository |
|---|---|
| 本仓（GHGTOOL） | `https://github.com/adgo07/GHGTOOL.git` |
| 中央治理仓（Qingzhou-contracts） | `https://github.com/adgo07/Qingzhou-contracts.git` |
| 兄弟业务仓 | `https://github.com/adgo07/ECQuota-Insight.git`、`https://github.com/adgo07/EquipEffi.git` |

规则：

1. 本仓长期身份以 GitHub owner/repository + `git origin` 为准；**本地绝对路径只是当前运行环境，不是仓库身份**；
2. **不得**把某台电脑的 `C:\` / `D:\` / `E:\` / `G:\` 等绝对路径当成跨机器固定路径，也不得写进当前治理正文；
3. 历史 HANDOFF / 报告中的绝对路径只是**历史执行环境记录**，不得直接作为当前 checkout 地址；
4. **不得仅凭文件夹名判断仓库**；
5. **不得假设** `Qingzhou-contracts` 一定位于 `../Qingzhou-contracts` 或任何固定相对位置。

**本地正式任务开始前必须实际确认**（不得凭记忆或上次会话推断）：

```powershell
git rev-parse --show-toplevel      # 实际工作树根
git remote get-url origin          # 实际 origin
git fetch origin                   # 同步远端
git branch --show-current          # 当前分支
git rev-parse HEAD                 # 当前 head
git status --short                 # 工作区状态
```

6. 必须确认当前 `origin` 与本任务指定的 GitHub 仓库**一致**；
7. **若 `origin` 不一致，必须 `BLOCKED` 停止，不得继续修改错误仓库**；
8. 从最新 `origin/main` 创建任务分支，并核对默认分支名（本仓默认分支为 `main`）；
9. 需要读取 `Qingzhou-contracts` 或其他青舟仓库时：
   - **已存在本地 clone**：先验证其 `origin` 指向预期 GitHub 仓库，再读取；
   - **没有可信本地 clone**：从 GitHub 读取；
   - 不得仅凭文件夹名判断仓库；
   - 不得假设中央仓位于任何固定相对路径。

上述检查是**开工动作**，不是长期治理正文：只在实际执行时运行并记录必要结论，不要求把最近若干 commit 的 SHA 抄进当前治理文件。

## 2. 本仓专属硬规则

**必须完整保留，不得删除或弱化。**

### 2.1 产品与交付边界

- Windows-first：本仓当前只开发 Windows V1 桌面产品。
- Excel正式输入使用经批准的GB/T 32151.34—2024附录B九表母版；下载逐字节复制受控资源，不重绘或重新保存。一份工作簿形成一个完整Canonical Input；预览不写Record。用户明确保存Canonical项目后，再由共享Application正式核算、追加Record。旧EXCEL_R2项目、Record及来源证据保持可读，不保留R2模板下载或新的R2文件导入。按用户决定取消核算结果Excel导出，只保留消费冻结Record的Word报告；Word附录B表式与分页已由RPT02/PR39实现，整合时完整保留。Excel输入Adapter必须与GUI共用同一Canonical Input / Application / Domain / Calculator / Result，不得形成第二套算法；模块内词法策略不冻结中央Excel Numeric交换规则。
- 必要导出按中央 Policy 单独规划，不得顺手实现。
- 标准全文不得复制或打包进软件；“打开标准原文”只能调用官方网址。
- `GB/T 32151.34` 遇其他行业活动或上下游运输提示需要适用标准，不得猜算、套算或并入本标准ES/EI/ET。仅按PR48已合并Mapping §11.1/Issue016的Owner决定，允许边界内其他活动外部CO₂结果作为独立软件补充，不新增行业算法、不自动纳入、不改历史Record；生产接入已由PR53合并；当前整体标准状态仍受独立支持门禁约束，不因软件补充已接入而宣布SUPPORTED。
- 官方参数、排放因子、标准状态和网址不得凭记忆或搜索摘要录入，必须可追溯到原始来源。
- 不得修改、删除或覆盖 `计算表/` 中的用户参考文件。

#### 新增和调整功能时遵守的产品规则

- **计算与填报责任**：填报方负责数据真实性。软件校验计算是否成立；手填、Excel 导入、来源说明留空、未附凭证或材料可信度本身均不得阻断核算。必要时集中提醒，来源说明选填。方法所需的参数类别、取值、单位、适用条件仍须校验；软件提供的目录数据必须可追溯。
- **缺项与零值**：区分空白、明确填报的零和不适用。缺少当前方法的必需值或因子时允许保存草稿，指出具体缺项，不得静默补零、漏算后汇总或写入正式 Record。
- **物性与折标**：后续标准复用碳素模块已采用的蒸汽和水的 IF97 物性方法（见标准问题 017），按已验证的状态、单位和有效域调用。当前碳素模块的热力录入范围仍为蒸汽（问题 009）。标准映射负责确定取值状态点、热量边界及回水扣除条件。折标系数跨标准统一管理：按热值推导的复用同一公开依据和算法，直接查表的复用有来源、版本和适用条件的参考数据。
- **排放因子**：暂停按单项标准新增或维护排放因子数值。保留公式的因子角色、单位和适用条件，现有已批准绑定继续使用。后续通过国家碳排放因子库统一管理，替代关系核实后显式切换；记录冻结实际采用的值、来源或版本及计算方法，历史记录和 Word 报告按原快照读取。
- **填报界面与 Word**：同一数据只填一次，能确定的值自动带出并显示采用值和单位；按当前选择展开字段，普通提醒集中呈现。Word 正文突出核算对象、边界、结果和影响解读的事项，保留适用标准要求的披露；参数明细按需列出，省去重复表格、内部编号和调试信息。
- **变更验收**：涉及输入、参数或报告链时，通过相应正式入口验证来源说明留空仍能核算、必需因子缺失不写 Record、目录更新后历史结果和报告仍可复现。GUI 和 Excel 采用同一业务判断。

### 2.2 架构与分层

- 保持 Presentation / Application / Domain / Infrastructure 分层；Domain 不得依赖 PySide6、SQLite、Windows API、页面控件或桌面弹窗；UI、计算、校验、数据访问必须分离，数据访问通过 Repository 接口。
- 标准和参数的 Canonical Source 必须是可校验的 JSON/YAML，SQLite 只是 Windows 查询与部署格式：官方标准与参数入 `catalog.sqlite`，用户设置入 `user.sqlite`，成功核算记录入 `records.sqlite`。
- Canonical-first **不等于**“所有碳核算算法都必须 JSON DSL 化”：复杂标准公式、查表/插值继续允许保留在**版本化 Domain Calculator** 中，缺口补在 Contract / reference data / Conformance。
- 参数与因子注册库使用 Canonical 来源表、参考数据资产与独立来源绑定；同值多来源可共享资产，不同值使用单独版本。注册库只负责可追溯查询，Resolver 仍是计算候选与选择的唯一入口；不使用权重合并标准参考值。

### 2.3 Numeric / Unit 语义（本仓专属）

- 本仓 Numeric Profile 为 `GHGTOOL_CARBON_DECIMAL40_CURRENT`（Decimal/DecimalPolicy、precision 40、`ROUND_HALF_UP`、full-value exact formal comparison、无 global business epsilon），是**项目专属 Profile，不是青舟平台默认**，不得把 p40/p50/HALF_UP/HALF_EVEN 任一配置描述成平台统一默认。
- **declared-profile consistency**：authoritative Calculator 必须消费自己声明的 Profile，helper/service 不得 silent fallback；**ambient independence**：caller ambient `Decimal` context 不得改变同一 declared Profile 的正式结果。
- 内部十进制高精度计算，中间结果默认不舍入，界面默认显示 2 位小数（标准明确要求除外）；显示修约只是 Presentation，不得回流 calculation / comparison 或影响正式判定。
- `44/12`、`44/16` 是 quantity transformation + stoichiometric/formula coefficient，**不是** ordinary unit conversion；GWP 属 characterization/equivalence factor，不得把它们重新描述成普通 Unit multiplier。
- `is_close()` / numerical tolerance 只用于测试与非判定性验证，**不得**控制正式业务结论；正式业务比较使用 full-value exact comparison。

### 2.4 Workspace / Record

- **项目保存与 `.qzproj` 是两件事，必须区分：**
  - 当前仍**不提供** `.qzproj` 可移植项目文件（平台无关的交换/归档格式仍未冻结，见中央 Workspace 相关 DRAFT Contract）；
  - 已支持基于独立 `projects.sqlite` 的本地项目保存、打开，以及未完成输入的跨启动恢复；
  - **可变** Project / Workspace 状态只写入独立 `projects.sqlite` 与独立迁移目录 / Repository，**不得混入不可变 `records.sqlite`**；
  - 正式 Record 的语义保持不变：成功核算记录只写入 `records.sqlite`，**不可编辑、每次成功计算新增一条**。
- runtime `form_state` 只是 **Presentation State**（含 Qt `objectName()`、`currentIndex()` 等），不得成为跨平台 Workspace Contract，也不得被未来 `.qzproj` / Suite / Mobile 直接复制。
- 点击“计算排放量”并通过致命校验后，立即生成一条不可编辑的新核算记录，再次计算不得覆盖旧记录；记录只允许 `COMPLETED` 或 `COMPLETED_WITH_WARNINGS`，致命错误不生成核算记录；删除记录必须二次确认并留审计日志，不得直接修改历史记录。
- 不可变正式 Record 与参数快照：正式记录保存输入、结果、参数快照、有效规则集和审计信息，Catalog / 算法升级不得使历史正式 Record 自动漂移。

### 2.5 Scope 与执行纪律

- MUST = 当前阶段文件明确要求；MAY = 默认不做，仅明确允许才实施；OUT OF SCOPE = 不得实施（顺手重构、扩大标准范围、改变计算口径、增加云端服务或新的主要技术栈）。
- 小工作包、小测试、小提交；不覆盖用户已有修改，不使用破坏性 Git 操作；每个稳定断点更新 `TASK_STATE.md`，每阶段完成后重写 `IMPLEMENTATION_REPORT.md`，然后停止等待独立验收。
- 以磁盘、Git 和测试结果为准，不得以上一次对话的文字推断完成状态；不得仅写“测试通过”，必须记录命令、通过/失败数量、未执行项和原因。
- 必须如实区分**本地执行**与**GitHub Actions 执行**的证据来源，不得把 CI 结果写成“本地已执行”。
- GitHub Actions费用与CI纪律：可见性遵循Owner最新明确授权（当前已公开），不得擅自切换；未经Owner授权不得提高Actions付费预算或升级套餐；按[DELIVERY的CI节约规则](docs/DELIVERY.md#github-actions-费用边界与-ci-节约)先完成本地必要验证、稳定批次再push、复用已有同head运行。额度不足不得付费绕过，不得冒用旧CI、绕过required checks或擅删验收证据。

## 3. 青舟中央治理入口

中央仓：`https://github.com/adgo07/Qingzhou-contracts.git`。当前批准公共基线只以 `PLATFORM_BASELINE.md` 与 `platform-lock.json` 为准，中央变化在本项目显式升级 baseline 前不生效：当前显式锁定 `Qingzhou-contracts@ee5feb0cc34dbd99790500fadd0c4c932e202a20` —— Architecture `V2.1`、Numeric Contract `v1`、Numeric Profiles `v1` 为 **FROZEN**（Numeric v1 已由本项目单独 compatibility/adoption 采用）；Unit、Module/Capability、Workspace/Attempt/Record/Result、qzpack v1 继续 **DRAFT**；Quantity public schema 继续 **NOT FROZEN**。

- **Frozen 权威文件**（Frozen Contract / Schema / Conformance / Architecture Frozen）：按**本仓 `platform-lock.json` 的 locked SHA** 读取，不得自动跟随中央 `main`。
- **ACTIVE / ACTIVE-EVOLVING 指南**：按中央 `docs/GUIDE_INDEX.md` 与中央仓**当前正式合并的适用版本**读取，不受 locked SHA 限制。

**三条“不得”：** 不得自动升级 Frozen Contract 或 baseline；不得把 ACTIVE / ACTIVE-EVOLVING 指南当作 Frozen Contract；不得用中央 Guide 覆盖本仓 locked Frozen Contract（冲突时以 locked Frozen 为准）。

**边界：** 读 ACTIVE 指南**不修改** `platform-lock.json`、**不构成** Frozen Contract adoption、**不得覆盖** locked Frozen Contract、**不得改变** Calculator / Rule / 标准原文业务语义。公共 Contract 不得覆盖更具体且有权威依据的标准原文、已批准标准映射、标准专属业务规则与本模块合法自治范围；普通产品 Bug、单标准公式/解释、业务 UI、产品特有数据库字段与模块自治问题留在本仓解决；跨产品/跨平台公共缺口（Numeric / Unit / Module-Capability / Workspace-Record-Result / qzpack / Conformance）不得私自定义同名公共规则，应整理业务证据作为 RFC Candidate 返回中央仓。中央仓 `DRAFT / NOT YET RELEASED` 内容不得描述成 `FROZEN`；`PRODUCT_DELIVERY_POLICY_V1.md` 是 **ACTIVE** 治理指南（不是 Frozen Contract），统一 Windows-first / Reference Standard first / Product-core-first / Excel-as-adapter / Cross-platform-ready / 逐标准扩展，完整正文只在中央保留。

## 4. 开工前最小必要读取（Minimum Necessary Reading）

按**任务类型**读取，不要求通读全部治理文件：

```text
任何任务：
  本仓 AGENTS.md → REFERENCE_STANDARD_ROADMAP.md → TASK_STATE.md（+ HANDOFF.md）

报告模型、报告导出或多标准能力架构任务：
  → docs/architecture/REPORT_OUTPUT_ARCHITECTURE.md
  → specs/reporting/GB_T_32151_34_2024_REPORT_SCHEMA.md
  → docs/architecture/STANDARD_CAPABILITY_ARCHITECTURE.md

涉及中央公共语义（Numeric / Unit / Module-Capability / Workspace-Record-Result / qzpack / Conformance）：
  → platform-lock.json（取得 locked SHA）
  → 按 locked SHA 读相关 Frozen Contract，提取适用 MUST / MUST NOT
  → 检查冲突并按 §6 分类

涉及标准开发 / 标准支持范围变化：
  → STANDARD_ISSUES_REGISTER.md
  → 中央 docs/governance/STANDARD_DEVELOPMENT_GUIDE_V0.1.md（四阶段流程）

涉及桌面 UI：
  → 中央 docs/ui/UI_DESIGN_GUIDELINES_V0.2.md

需要确认中央当前冻结状态：
  → 中央 docs/GUIDE_INDEX.md，并按需读 PLATFORM_STATE.md
```

**普通业务 Bug、UI 文案调整、内部重构或单标准专有业务问题，不要求通读整个 `Qingzhou-contracts`**；只有确认涉及公共语义时才扩大中央读取范围，且只有任务明确要求升级中央 Contract 时才允许通过独立治理变更 `PLATFORM_BASELINE.md` / `platform-lock.json`。

## 5. 青舟平台开发前置检查（Contract Preflight，压缩入口）

适用于设计、开发、重构、修复、标准接入、Calculator、Numeric、Excel、Record、数据库、Schema、Module、Package、跨平台与导入导出任务。核心流程（完整中央正文见 `PRODUCT_DELIVERY_POLICY_V1.md` 第 12 节）：

```text
读取 platform-lock.json → 确认锁定 SHA
→ 按 locked SHA 读相关 Frozen Contract → 提取适用 MUST / MUST NOT
→ 检查冲突并按 §6 分类 → 确认后再设计或编码
```

正式 Design / Execution / Acceptance Report 必须包含“平台 / Contract 预检查”（业务仓 SHA、locked central SHA、相关 Frozen Contract、适用 MUST / MUST NOT、冲突及分类、是否需改中央 Contract）；与中央公共语义无关时也必须写明 `本任务不涉及中央公共 Contract。`

**中文优先**：在不破坏稳定机器接口的前提下，面向人的内容（UI、治理文档、路线、报告、PR/Issue、提示、结果解释）优先中文，机器字段与稳定技术标识保持英文（完整规则见中央 Policy §2）。

## 6. Contract 冲突分类

- `LOCAL DEFECT`：本地实现违反已采用 Frozen Contract；修本地。
- `ALLOWED PROJECT DIFFERENCE`：中央明确允许项目级差异，例如 Carbon p40/HALF_UP Profile；不得为表面统一强改。
- `REGISTERED DEVIATION`：已登记但未关闭的偏差；按治理状态处理。
- `CENTRAL CONTRACT GAP`：真实业务需求无法被当前中央 Contract 表达；不得在 GHGTOOL 永久私自定义另一套公共规则，应整理业务证据/案例/缺口/Candidate 返回 Qingzhou-contracts。

## 7. 标准问题与解释治理（入口 + 本仓增量）

开工前必须读取根目录 `STANDARD_ISSUES_REGISTER.md`。

- **先登记再实现**：在标准映射、软件设计、Calculator、Golden Case、测试、Excel、用户实际使用或标准更新中发现新的标准疑似笔误、歧义、冲突、未规定、术语、引用或软件实现解释问题时，必须先登记台账，再完成正式实现说明。
- **必须保持三层分开**：“标准原文事实”“技术判断”“软件实现决定”；不得把内部判断或软件选择写成标准明文，不得静默纠正标准。
- 影响正式业务结果的问题必须可追踪：`Standard Issue → Software Decision → Rule / Calculator → Test / Golden Case`；解释变化须同步检查测试与历史结果兼容性。
- 报告预检查须补充：是否存在相关 Standard Issue（是/否）、涉及问题编号、本任务是否改变既有软件解释（是/否）。

完整治理规则见中央 `PRODUCT_DELIVERY_POLICY_V1.md` 第 20 节与 `STANDARD_DEVELOPMENT_GUIDE_V0.1.md`。

## 8. 新标准开发入口

任何**新增标准**或**实质修改既有标准支持范围**的任务，必须按中央 `docs/governance/STANDARD_DEVELOPMENT_GUIDE_V0.1.md`（**ACTIVE / EVOLVING**）执行：

```text
Stage A 标准整理 → Stage B 软件接入设计 → Stage C 实现 → Stage D 正式验收
```

阶段顺序不得颠倒。**不得：** 拿到 PDF 就直接写 Calculator；跳过 Standard Mapping；在 Mapping 中静默纠正标准；UI 先发明业务规则；Excel 建第二套算法；未经正式验收就宣布 `SUPPORTED`（进入标准库、Calculator 能跑、单个单元测试通过都不构成正式支持）。

标准支持状态与四阶段出口条件以中央指南为准，本文件不复制。第 1 节的两批专项授权允许在参考标准 Windows 正式验收前逐项推进 Stage A/B/C。每项行业标准的 SUPPORTED 状态以该项独立 Stage D 验收通过为准，Windows 正式发行仍按 RS05 验收。

## 9. 知识沉淀入口

- 标准开发 / Mapping / Calculator / 测试 / UI / Excel 等任务中若产生“**有长期价值 + 已有证据支持**”的专业知识，允许顺手记录到本仓 `knowledge/` 落点；新条目默认 `DRAFT`。
- 不要求每个任务必须产生知识；不得为了 Knowledge 明显扩大主任务。
- 必须区分标准原文事实 / 官方资料 / 专业解释 / 工程实践建议；不得把技术判断写成标准明文，不得把工程经验写成强制标准要求。
- 知识不是 Calculator 真值源，不得在运行时解析 Markdown 知识文章决定业务结果。

## 10. UI 设计前置原则（短入口 + 本仓要点）

涉及桌面 UI 的 Design / Execution / Acceptance 必须读取中央 `docs/ui/UI_DESIGN_GUIDELINES_V0.2.md` 的**当前适用版本**（**ACTIVE / EVOLVING**，不是 Frozen Contract）。本仓要点：① 当前 Windows Desktop 默认 UI 技术栈为 PySide6，用户可见内容中文优先；② 普通 UI 不得默认泄露内部 `key / field / field_id / rule_id / internal_id`、Python 变量、内部枚举或调试标识；③ 简单业务 `One-page first`，复杂核算不强制单屏或单步骤，技术 trace / Numeric Profile / Calculator version / 内部 Rule 渐进展示且不删除审计能力；④ UI 优先满足真实用户任务，不按数据库 / JSON / 代码结构组织普通页面；⑤ AI 不得因当前适用 UI 指南的推荐 AppShell、页面示意或当前实现而拒绝合理页面改进，也不得把当前七项导航误当永久冻结结构。

本仓 UI 现状问题登记见 `UI_CURRENT_STATE_AUDIT.md`（专项证据，不是 Roadmap）；其阶段归属见 `REFERENCE_STANDARD_ROADMAP.md` 第 9 节。

## 11. 执行授权与停止条件

### 11.1 可直接执行（无需逐项请求用户批准）

- 普通 UI 文案与业务化措辞；
- 删除普通层的内部编号 / 内部 ID 泄露；
- 结果信息层级与渐进展示整理；
- 治理文档中的陈旧路径与失效表述清理；
- 普通测试补充与回归；
- 已批准路线阶段内部的合理实现；
- 为 Excel Adapter 使用正常成熟库；
- 普通 Bug 修复；
- 不改变业务语义的内部重构；
- 文档同步与状态更新。

### 11.2 必须停止并询问用户

1. 标准原文存在真实歧义，需要选择软件解释；
2. 会改变正式业务计算结果；
3. 会改变标准适用范围；
4. 会改变正式产品范围；
5. 需要破坏性数据库迁移；
6. 需要修改已经采用的 Frozen Contract；
7. 两种长期产品方案存在明显不可逆取舍；
8. 缺少权威标准依据，不能安全实施。

不得因为“是否允许把内部编号改成中文”“是否允许改治理旧路径”“是否允许结果卡重新排版”这类事项反复询问用户。

### 11.3 其他停止并上报条件

遇下列情况停止相关工作，不得自行作重大决定：文档内部或与实际代码存在关键冲突；需改变数据模型、架构、计算公式或阶段范围；原始标准或官方来源无法支持准备录入的值；需新增一级模块或主要依赖；公共接口修改会影响另外两套软件；无法满足当前阶段验收条件；测试证明批准方案存在逻辑错误。

上报格式：

```md
## BLOCKED

问题：
证据：
为什么不能按原方案继续：
可选方案 A：
可选方案 B：
建议：
需要决策的具体问题：
```

## 12. SHA 与可追溯性纪律

**必须保留：**

- `platform-lock.json` 中央 Frozen baseline SHA；
- 正式 PR / Acceptance 的最新 head；
- Release / build provenance；
- Calculator / algorithm / rule version；
- 需要定位具体历史实现时的 SHA。

**不作为长期治理负担**（Git history 已可恢复）：最近若干 commit 的全部 SHA、每个小步骤的 `origin/main` SHA、全部历史 PR 中间 head、历史阶段 SHA 清单、本地中央 clone 相对 locked SHA 的普通治理文件差异清单。

原则：**SHA 用于确定权威对象与可追溯性，不用于制造流程仪式。** 中央 Policy 要求的当前 head / baseline SHA 继续记录。

标准业务语义统一的模块内入口：[STANDARD_SEMANTICS_POLICY.md](STANDARD_SEMANTICS_POLICY.md)；批准全文见该文件引用。PR47/A已合并；基线整合已通过源会话限定验收，当前授权为原PR46燃料B1与电力B的逐入口生产接管，其他段仍延期，不修改中央Frozen。
