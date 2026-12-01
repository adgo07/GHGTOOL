# GHGTOOL 参考标准与产品成熟路线

状态：**CURRENT ROADMAP — 本仓唯一当前产品级后续路线**
最后更新：2026-11-29（目录内 53 项标准的开发授权与分工、Windows 独立装配见末节）
Module ID：`qz.carbon_accounting`
当前 Reference Standard：`GB/T 32151.34—2024`（本仓当前称“炭素材料生产企业核算模块”，准确标准元数据以正式标准目录为准）
通用规则层：`GB/T 32150—2025`

> 本文件是 GHGTOOL **唯一**的产品级后续路线。
> 不得再建立 `MASTER_PLAN_V2` / `POST_V1_PLAN` / `S0-S6_PLAN` 等平行路线文件。
> 第三方提案只作为本路线的修正输入，不构成新的权威路线。
> 本文件只定义产品成熟路线与阶段出口条件，不授权在治理任务中实施任何阶段。

## 1. 权威层级与读取方式

| 层级 | 文件 | 读取方式 |
|---|---|---|
| 中央 Frozen 基线 | 本仓 `platform-lock.json` + `PLATFORM_BASELINE.md` | 按 locked SHA 读取中央 Frozen 权威文件 |
| 中央 ACTIVE 指南 | 中央 `GUIDE_INDEX` / `PRODUCT_DELIVERY_POLICY_V1` / `STANDARD_DEVELOPMENT_GUIDE_V0.1` / `UI_DESIGN_GUIDELINES_V0.2` | 按中央当前正式合并版本读取，**不是 Frozen Contract** |
| 本仓长期硬规则 | `AGENTS.md` | 长期有效 |
| 本仓当前产品路线 | 本文件 | 唯一当前路线 |
| 本仓当前阶段交接 | `HANDOFF.md` | 当前阶段实施说明 |
| 本仓当前执行状态 | `TASK_STATE.md` | 当前任务与最近稳定状态 |
| 本仓当前实施报告 | `IMPLEMENTATION_REPORT.md` | 当前/最近一个正式工作包 |
| 历史证据 | Git history、`docs/governance/*`、`UI_CURRENT_STATE_AUDIT.md` | 只作证据，**不得覆盖当前状态** |

冲突处理顺序：locked Frozen Contract → 中央 ACTIVE 指南 → 本仓 `AGENTS.md` → 本文件 → `HANDOFF.md` / `TASK_STATE.md`。历史证据不参与当前口径裁决。

## 2. 平台 / Contract 预检查（本路线适用）

| 项目 | 结果 |
|---|---|
| 当前业务仓基线 | 见本文件生成时的 `git rev-parse origin/main`（不把历史 SHA 写死为本文件正文） |
| `platform-lock.json` locked SHA | `Qingzhou-contracts@ee5feb0cc34dbd99790500fadd0c4c932e202a20`，`auto_upgrade=false` |
| Architecture | `V2.1` **FROZEN** |
| Numeric Contract | `v1` **FROZEN / ADOPTED** |
| Numeric Profiles / Conformance Vector | `v1` **FROZEN / ADOPTED** |
| Unit Contract | `v1` **DRAFT**（未采用为 Frozen） |
| Quantity public schema | **NOT FROZEN** |
| Module / Capability | `v1` **DRAFT** |
| Workspace / Attempt / Record / Result | `v1` **DRAFT** |
| qzpack | `v1` **DRAFT** |
| Carbon Numeric Profile | `GHGTOOL_CARBON_DECIMAL40_CURRENT`（Decimal、p40、`ROUND_HALF_UP`、full-value exact comparison、无 global business epsilon）——**项目专属 Profile，不是平台默认** |
| 适用 MUST | Windows-first；Reference Standard first；Product-core-first；Excel-as-adapter；Cross-platform-ready；declared-profile consistency；ambient independence；full-value exact formal comparison；用户可见内容中文优先 |
| 适用 MUST NOT | 不自动跟随中央 `main`；不自动升级 Frozen Contract/baseline；不把 ACTIVE 指南当 Frozen；不把 `44/12`、`44/16`、GWP 当 ordinary unit conversion；不让 display rounding / tolerance 进入正式判定；不在本仓私自定义公共语义 |
| 是否发现冲突 | 否 |
| 是否需要修改中央 Contract | 否 |

## 3. 最终产品目标

> **完成一个正式 Windows 版本，使软件完整、可信地支持 GB/T 32151.34—2024 的正式核算业务。**

“完整支持”指：

> **标准要求的软件支持链完整。**

“完整支持”**不**自动等于以下外围能力：

- 完整企业主数据系统；
- 企业组织层级管理 / CRM；
- 多用户与审批流；
- 云端服务；
- Word/PDF 全套报告系统；
- 全部未来碳核算标准；
- 移动端。

上述能力缺失**不得**被用来把 GB/T 32151.34 永久标成“不完整”。凡标准正式使用与中央 Product Delivery Policy 未要求的，一律不纳入本路线的“完整支持”定义。

## 4. 产品成熟路线总览

路线统一采用产品成熟逻辑，**不复制** ECQuota / EquipEffi 的阶段编号：

```text
GHG-RS01  GB/T 32151.34 完整参考标准业务收口
     ↓
GHG-RS02  生命周期 / Record / 结果解释 / Trace 最终闭环
     ↓
GHG-RS03  Excel 正式闭环
     ↓
GHG-RS04  Golden / Formal Support Candidate Gate
     ↓
GHG-RS05  Windows 正式版 Release Gate
     ↓
GHG-RS06+ 第二标准及后续演进
```

参考标准产品路线按上述顺序推进，每阶段形成可核验证据并独立验收。目录内其他行业可依末节授权并行推进各自的 Stage A/B/C。

## 5. 阶段定义

### GHG-RS01 — GB/T 32151.34 完整参考标准业务收口

一句话目标：回答“**标准要求的软件业务能力是否完整落地**”。

RS01内部工作包（不是新产品阶段）：

- **RS01-A**：专业依据入仓、核心功能审计、Standard Completeness Matrix及Gap Register；不修改业务实现。R1已将准确冻结SM01-R6原样纳入 `specs/carbon_accounting/GB_T_32151_34_2024_MAPPING.md`，Matrix位于同目录CORE_CHECK，缺口见GAPS。
- **RS01-B**：按已验收Gap修复标准核心业务能力并增加对应测试；B1/B2是其内部工作包，不是新产品阶段。
- **RS01-B1 — Calculation Safety & Reference Data Closure**：单条业务输入下消除非法ParameterValue和未确认碳酸盐造成的错误结果，接通标准参考数据并使参数来源可追溯。已合并到main。
- **RS01-B2 — Multi-entry Business Input Closure**：同一核算单元支持多过程/多能源来源逐项录入、逐项计算和按标准汇总。已合并到main；最新合并提交为 `8724a39cb7139aa9ae5eeeee9db7455e8be5a939`。
- B1关闭GAP-002/003/005/006/007/010；B2关闭GAP-001/004/008/011。GAP-009为不阻止实施的provenance debt。
- 历史4条已确认标准问题正式登记为RESOLVED，均为项目执行口径，非官方勘误；本轮无新增未解决Standard Issue Gap。GAP-009仅剩历史批准附件provenance debt，不阻止B，也不要求重新确认既有R6解释；未来变更解释前须加强证据或重新确认。

必须建立并逐项填写 **Standard Completeness Matrix**：

```text
标准条款 / 附录
  → Standard Mapping
  → Canonical / reference data
  → 用户输入
  → 自动参数
  → Validation
  → Rule
  → Formula / Calculator
  → Result
  → Trace
  → UI
  → Record
  → Test / Golden
```

正式输入：

- 仓库内**当前可追溯的** `GB/T 32151.34—2024` Standard Mapping；
- `STANDARD_ISSUES_REGISTER.md`；
- 现有 Canonical / Rule / Calculator / 测试现状；
- `UI_CURRENT_STATE_AUDIT.md` 中归属本阶段的登记项。

前置工作（若当前权威 Mapping 尚未纳入仓库）：

- 把权威 Mapping 纳入仓库**必须标为 RS01 的明确前置工作**，不得假装已完成；
- 不得继续长期只依赖某台电脑上的历史外部路径。

该Mapping入仓前置已由RS01-A-R1完成，源文件与复制件SHA256一致；标准PDF保持外置，仅记录文件名、页码与SHA256。冻结Mapping正文中的历史路径不作为当前仓库身份或第三方执行前提。

本阶段的边界规则（重要）：

> **没有证据时不得顺手改；发现真实标准功能缺陷时必须修。**

因此 RS01 **不得**被缩窄成“只改结果解释 UI”。如果 Standard Completeness Matrix 证实存在：

- 标准条款遗漏；
- 排放源遗漏；
- 输入字段遗漏；
- Canonical / reference data 缺失；
- Validation 错误；
- Rule / Calculator 缺失或错误；

则 RS01 的后续**实施任务**允许修改这些内容（仍须遵守相应授权与冻结 Contract）。

本路线**不预先永久规定**“RS01 不得修改 Calculator / Canonical / Rule”。

出口条件：Standard Completeness Matrix 有可核验证据；发现的差异已分类（本地实现缺陷 / 标准问题 / 公共 Contract 缺口）并记录去向；本仓只保留一套当前口径。

### GHG-RS02 — 生命周期 / Record / 结果解释 / Trace 最终闭环

一句话目标：让正式结果**可追溯、可复现、可解释**，并且历史不漂移。

RS02内部工作包（不是新产品阶段）：

- **RS02-A — Record Evidence & Reporting Data Closure**：为新Record固定结构化Trace、Provenance、报告/证据数据及报告周期资格；已实现并合并于PR #25。
- **RS02-B — Result Explanation & Presentation Closure**：面向普通用户的结果依据解释与B.1～B.9展示；已由PR #26合并进入main；不代表标准已SUPPORTED。

本阶段**不是**重新开发 Record。重点收口：

- 成功核算产生正确正式 Record；
- 致命失败不生成正式 Record；
- Record 不可编辑、每次成功计算新增一条；
- 参数 / 因子 / Rule / Calculator version 可追踪；
- 历史 Record 不随新 Catalog / Calculator 自动漂移；
- Project / Workspace 与正式 Record 明确分离；
- 软件关闭并重新进入后结果正确恢复；
- 用户能理解“为什么得到这个结果”；
- 标准依据、公式依据、参数与因子来源可读；
- 必要的专业 Trace 保留；
- 普通用户层不泄露无意义内部 ID。

本阶段承接 `UI_CURRENT_STATE_AUDIT.md` 中 `GHG-UI-001`、`GHG-UI-002`、`GHG-UI-005` 的收口。**不再启动 UIR05 / UIR06 等平行路线。**

出口条件：上述各项均有可核验证据；普通层/专业层信息层级符合中央 UI 指南的渐进展示方向；技术审计能力未被删除。

### GHG-RS03 — Excel 正式闭环

一句话目标：让 Excel 成为**同一个业务内核的输入 Adapter（含输入模板导出）**，而不是第二套算法。

PR35正式闭环与PR37新建核算V2已合入main。GHG-EXB01已由PR40合并：按批准的附录B九表母版替代R2正式输入模板，整本工作簿形成一次完整核算；保留OOXML词法、Decimal、Canonical项目恢复、共享Application正式核算与不可变Record，历史EXCEL_R2身份不改。移除R2下载和新解析路径，不改数据库结构、Calculator公式或Word版式。模板细节见docs/exb01/APPENDIX_B_INPUT_DESIGN.md，阶段验收从PR40及Git历史读取；后续v11以当前状态和受控注册为准。公共Excel Decimal交换规则仍OPEN / PARTIAL，专项验收未完成不得宣布正式标准SUPPORTED；PR27继续CLOSED / UNMERGED，不移植旧V1实现。

Excel 设计、实现、GUI↔Excel Conformance 属于**同一产品阶段内部工作包**，不拆成独立产品阶段。

正式结构必须是：

```text
GUI ─────┐
         │
Excel ───┼→ Canonical Input
         │        ↓
         │   Application
         │        ↓
         └→ Domain / Calculator
                  ↓
                Result
                  ↓
                Record
```

必须覆盖：

- Excel 模板；
- Sheet / 字段识别；
- 多燃料；
- 多电力明细；
- 核算期间；
- 核算边界；
- 参数 / 因子；
- 单元格原始类型；
- Decimal ingress；
- 空值；
- 百分数；
- 日期；
- 科学计数法；
- 公式单元格；
- 中文文本数字；
- 单位；
- 错误输入；
- GUI ↔ Excel 同输入同业务结果；
- 正式 Record。

约束：

- 不得建立第二套 Excel 算法；
- 不得因为 Excel 库返回 Python `float` 就认为满足精确十进制要求；
- 若 Excel Decimal ingress 仍存在中央 OPEN 项，**如实记录 `OPEN` / `PARTIAL`**，不得在 GHGTOOL 私自冻结平台规则。

出口条件：同一组业务输入的 GUI 与 Excel 得到相同的输入语义、状态、等级/结论与核心业务结果；正式 Record 语义与 GUI 完全一致。

### GHG-RS04 — Golden / Formal Support Candidate Gate

一句话目标：证明 GB/T 32151.34 不是“代码看起来能运行”，而是真正具备**正式支持条件**。

必须形成少量但权威的 **Golden Cases**。

Golden Case 预期值来源只允许：

- 标准事实；
- Standard Mapping；
- 人工独立计算；
- 明确业务依据。

**禁止**用当前 Calculator 自动产生结果，再把这个结果反过来当作 Golden truth。

Golden 至少应逐步覆盖：

- 典型完整核算；
- 主要排放源；
- 多燃料；
- 多种电力来源；
- 非化石能源电力；
- 煅烧；
- 焙烧；
- 石墨化；
- 烟气焚烧；
- 蒸汽 / 热力；
- 零值；
- 缺失；
- 错误；
- 边界；
- 不属于本标准范围的活动；
- 参数来源与版本；
- 历史记录稳定性；
- GUI ↔ Excel parity。

RS04 PASS 表示 Golden / Formal Support Candidate Gate 完成，**允许进入 RS05**。

本阶段**不新增任何标准支持状态**。标准支持状态仍只使用中央 `STANDARD_DEVELOPMENT_GUIDE_V0.1` 定义的五种合法状态（`CATALOG_ONLY` / `MAPPING` / `READY_FOR_IMPLEMENTATION` / `IMPLEMENTED` / `SUPPORTED`），RS04 完成后通常仍为 `IMPLEMENTED`，只有 RS05 正式验收通过后才推进为 `SUPPORTED`。

但**不得**在 Windows 正式版 Gate 之前仅凭单元测试宣布最终 Release 完成。

### GHG-RS05 — Windows 正式版 Release Gate

本阶段**不是重做 G08**。G08 已证明 Windows delivery baseline 存在；RS05 要证明的是“**完整 GB/T 32151.34 产品能够作为正式 Windows 产品交付**”。

至少覆盖：

- Windows 10 / 11；
- 正常启动、正常退出；
- 中文界面、中文路径、中文企业名；
- 高 DPI；
- 数据库首次初始化；
- 用户数据目录；
- Project 保存 / 恢复；
- 正式 Record / 历史 Record；
- Excel；
- 错误输入不崩溃；
- 无开发环境的目标机器；
- 正式构建；
- 发布包审计；
- Golden；
- Full regression。

RS05 PASS 后才允许把 `GB/T 32151.34—2024` 标记为当前软件的正式支持状态。

具体状态枚举必须读取**中央当前 Standard Development Guide**，不得自行发明。

### GHG-RS06+ — 第二标准与后续演进

目录内已授权行业的整理、设计和实现适用末节的并行安排。超出本轮授权范围的新行业仍按 RS01～RS05 完成后的原定顺序启动。

第二标准同时承担**架构扩展验证**：如果新增一个标准需要重写 AppShell、Record、Excel framework、Calculator framework、数据库基本结构或标准库基本结构，必须判断“是**新标准真实特殊**，还是**第一标准留下了错误抽象**”。

但**不得**为了未来标准提前做大型通用框架。

第二标准本身必须走中央 `STANDARD_DEVELOPMENT_GUIDE_V0.1` 的四阶段（Stage A 标准整理 → Stage B 软件接入设计 → Stage C 实现 → Stage D 正式验收），顺序不得颠倒；支持状态按 `CATALOG_ONLY → MAPPING → READY_FOR_IMPLEMENTATION → IMPLEMENTED → SUPPORTED` 逐级推进，**不得无证据跳级**。

## 6. 开发环境维护不属于产品阶段

本地 Python 环境、虚拟环境、依赖可用性问题属于 **Development Environment Maintenance**：

- 不是 `GHG-RS00`；
- 不进入本路线编号；
- 不得因为本机 Python / venv 暂时不可用而阻塞产品路线。

正式验证证据允许来自：本地测试、GitHub Actions（Windows / Python 3.12）。

但报告**必须如实区分证据来源**，不得把 CI 结果写成“本地已执行”，也不得把本地未执行项隐去。

## 7. 当前真实能力盘点

状态取值只允许：`DONE` / `PARTIAL` / `NOT STARTED` / `BLOCKED`。

| 项目 | 状态 | 证据与说明 |
|---|---|---|
| 标准库 | `PARTIAL` | 标准目录/详情已具备；本地calculation_status=IMPLEMENTED只表示当前Catalog可用Calculator，不是中央标准支持状态，也不表示标准完整支持；GAP-007已关闭；PF01注册库（PR #30）已合并进入main。目录内两批标准的开发范围和验收要求见末节 |
| 企业信息 | `PARTIAL` | 核算所需基础字段可用；企业主数据/企业层级未实施，不阻断单次正式核算 |
| 核算周期 | `DONE` | 年度/月度/自定义周期语义已进入正式记录快照 |
| 核算边界 | `DONE` | 既有生产按本行业边界运行；Issue016/PR53已合并其他活动外部CO₂独立补充，不进ES/EI/ET、无新行业算法 |
| 排放源 | `DONE` | 同一核算单元内多煅烧/焙烧/石墨化/烟气治理实例及输出电力来源可逐项录入和计算；GAP-004/011已关闭；不等于正式标准SUPPORTED |
| 活动数据 | `PARTIAL` | 多过程、多物料和购入/输出热力及电力来源逐行输入已实现；UAT02仅修录入交互与长表单可用性，完整标准支持仍待后续门禁 |
| 参数和因子 | `DONE` | C.1/C.2/K1-K3/脱硫缺省值已进入Canonical；购入/输出热力支持逐来源实测因子并保留适用默认及来源 |
| 校验 | `DONE` | Domain ParameterValue门禁及多实例错误定位/整体阻断均有回归；GAP-003/008已关闭 |
| Calculator | `DONE` | 既有公式/燃料换热保留；PR52已采用固定CoolProp8.0.0显式IF97后端与独立物性子Profile，PR53外部补充独立于ET；C.4/C.5仅历史不回退。此DONE仅指已实现Calculator链，不等于标准完整支持 |
| 分项排放 | `DONE` | 包含各排放源/分项结果与 trace |
| 总排放 | `DONE` | 多实例直接排放与多来源间接排放按标准逐项汇总并写入不可编辑记录；Record详情展示直接、净间接及含间接排放总量 |
| 结果解释 | `DONE` | Record详情以已保存快照呈现标准报告数据、逐项结果和来源依据；RPT01（PR #32）与RPT02（PR #39）已合入main，基于同一不可变Record快照导出批准附录B表式Word；不重算、不查询当前Catalog，不等同于标准SUPPORTED |
| 普通核算录入与错误反馈 | `PARTIAL` | UAT01-A/B及UAT02已合并进入main（PR #28/#29/#31）；UAT02收口滚轮、动态布局、失败定位、来源提醒和结果查看；不改变正式公式或Record生命周期 |
| 正式记录 | `DONE` | 新核算继续新增不可编辑Record；新增Record含Trace/Provenance/报告与资格快照，致命失败不生成Record；本地扩展不代表中央DRAFT Contract |
| 历史记录 | `DONE` | 只读展示Record自身输入、参数、结果、报告和Trace快照；旧记录缺失、空值及损坏状态有明确提示，不查询当前Catalog补历史值 |
| Windows | `DONE` | G08 已建立 Windows 离线交付基线；RS05 仍需按正式版 Gate 复核 |
| Excel | `PARTIAL` | EXB01 PR #40已合并：附录B九表、Decimal/OOXML、Canonical项目与正式Record闭环、历史R2兼容；原生Excel/WPS保存回导仍OPEN，中央Excel Numeric交换仍OPEN/PARTIAL |
| Conformance | `DONE` | N01-C 最终 Independent Re-Acceptance PASS；R1 PROFILE propagation / ambient independence / Unit-Quantity-coefficient 向量与 Numeric v1 adoption 均有执行证据 |
| 目录内行业标准扩展 | 已授权实施 | 两批工作共 1 项通则及 52 项行业标准。各行业按原文完成 Stage A/B/C，以逐项独立 Stage D 结论更新正式支持状态 |

参考标准总体状态：**`PARTIAL / NOT SUPPORTED`**。分段实现与PR53已合并，不等于整标准正式支持；原B2十项Gap关闭与GAP-009非阻塞provenance debt保留。B渠道历史对账见现有 `CONSUMER_INVENTORY.md`；旧表的“待PR46/B-HEAT”是历史执行时点。原生Office、鼠标/IME/人工DPI、企业样例和Release等缺项未被离屏测试或历史CI替代。

## 8. 当前阶段与下一步

- 2026-11-18用户已授权前三步：同步治理状态、补做实际使用验收、RS04 Golden / Formal Support Candidate Gate。状态同步完成；G08来源修复后自动化通过，恢复后原生仅导航/Excel读取限定通过，其余NOT_RUN，先闭RS01～RS03原生出口再独立验收；不进入RS05，不宣布正式Release或SUPPORTED。
- PR53外部补充、后续性能/交付及新建核算UI已分段合并；PR63、PR64已合并，当前没有待合并PR。旧“待PR63 CI/合并”不再是下一步，历史实施报告保存在docs/rs04/pr63-implementation-history.md。
- PR63既有同head GitHub Actions全量1156/1156、Standalone22/22成功；准确head/run见当前TASK_STATE/IMPLEMENTATION_REPORT。这是既有GitHub证据，不是本轮本地全量。
- 本轮隔离合成QA与6项独立Golden已执行；e0582da时G08来源exact失败保留，最小来源修复及同声明夹具后27/27与G08 1/1通过；原生导航及v11部分读取通过，0Record/无原生另存副本，保存回导等仍NOT_RUN。独立预期来自批准Mapping和人工计算，不能由Calculator反造真值。
- 中央Excel Numeric交换规则继续OPEN / PARTIAL；真实企业样例、人工DPI/多屏、干净目标机、全产品许可与正式Release按实际证据保留缺项。原生/离屏、本地/CI证据分列，不以合成或开发机验证替代企业与干净机验收。

## 9. 相关治理登记项的归属

| 登记项 | 归属 |
|---|---|
| `GHG-UI-001`（超长工作页，结果可达性） | RS01 / RS02 |
| `GHG-UI-002`（普通提示出现内部编号） | RS01 / RS02 |
| `GHG-UI-003`（Excel 双入口） | RS03（随 Excel 正式闭环自然解决） |
| `GHG-UI-004`（`AppRoute` 展示结构硬冻结） | 非阻塞技术债，在适当 UI 工作包中解除，不单独开路线 |
| `GHG-UI-005`（普通结果使用 `ET` 等符号） | RS01 / RS02 |
| `STANDARD_ISSUES_REGISTER.md` | 长期保留；发现标准问题按中央 Standard Development Guide 登记 |
| Standard Mapping 纳入仓库 | RS01明确前置，A-R1已完成准确R6入仓；历史附件债见GAP-009 |

## 10. 路线与实施授权边界

- 本路线不自行授权新的产品阶段；PR46原六包成果作为既有依赖保留，当前前三步授权见第8节；RS04按既定Gate验收，RS05 正式发行与本轮目录外行业仍需相应授权。目录内行业开发按末节专项授权执行。
- EXB01附录B九表正式输入与RPT02 Word报告已合并；继续共享正式Application/Calculator及冻结Record，预览不能隐式写Record，报告不可重算历史。
- 不修改中央Frozen Contract、platform-lock、Numeric或Schema，不宣布GB/T 32151.34—2024已SUPPORTED。
- PR #27继续CLOSED/UNMERGED，不恢复旧V1和旧R2新下载路径。

## 当前延期与取消事项

- 附录B正式输入模板和整工作簿导入已通过PR #40合并，RPT02 Word附录B报告已通过PR #39合并；不恢复核算结果Excel导出。
- PR46已有模板、报告与Presentation同步成果保留，本轮不重做原六包；不恢复核算结果Excel导出。
- 真实Windows人工DPI仍保留OPEN；原生Office按模板/版本区分证据：PR46模板v4有旧head回导记录，本轮未重跑，规则审阅表NOT_RUN/DEFERRED另行保留。Golden与正式Windows发布验收仍按RS04（当前BLOCKED）/RS05另行完成。
- PR #27保持CLOSED/UNMERGED，历史R2仅保留既有项目与Record兼容。

### GHG-UAT03 V2 已合并基线（非当前包）

GHG-UAT03 V2已作为PR37合并基线 `708f78a455790946b4a728029bba768d8fb295fc` 的既有业务改进，归属RS01/RS02，不开启第二条产品路线。历史范围、实现和验收证据以需求副本、对应报告与Git记录为准。

既有软件决定继续有效：省级电力选择及取消非化石自动证明前置，按标准问题台账、规则版本和来源快照追踪；不改冻结Mapping，也不声称佐证已验证。其余计算与历史兼容保持。上述决定不属于当前EXB01重新解释或验收范围。

### 历史已合并内部工作包：标准业务规则统一

Owner批准V1.2及后续V2作为既有RS01/RS02/RS03路线内实施输入。A/燃料/电力及材料、脱硫、烟气、热力、外部CO₂均已分段合并；B盘点和N导航优化为已合并历史工作，当前验收范围见第8节和TASK_STATE。一个业务包送验后停止，不新增产品阶段、不启动第二真实行业、不升级SUPPORTED。


2026-10-25新建核算UI内部工作包：在PR60依赖基线上独立实施，现随PR63整合已合并PR62/PR64，不新增产品阶段。Owner产品意图为今后各标准提供独立外部CO₂软件补充入口；当前只调整既有炭素模块第九入口，不能据此实现其他七项标准规则、自动纳入ES/EI/ET或宣布SUPPORTED。后续标准仍受RS06+及逐标准整理/设计/实现/验收门禁约束。

2026-11-25 复核更新：九项目录已核对。炭素十源对账、两套原生办公软件保存回导及 Word 分页已通过；Windows 单屏窄/宽窗口、中文字符、草稿恢复和 150% 进程缩放有实测记录。该批结果覆盖第 7、8 节中相应的历史待办。人工 IME、物理多屏等仍待补证，详见 [当前交接](HANDOFF.md) 和 [实施报告](IMPLEMENTATION_REPORT.md)。当时的行业开发次序已由以下两批授权更新。

用户已于 2026-11-25 单独授权七项提前整理原文。映射按行业存于 specs/carbon_accounting，索引与新登记的原文问题见 [本轮实施报告](IMPLEMENTATION_REPORT.md)。该授权仅调整原文整理的时间。

## 目录内 53 项碳排放核算标准的授权与分工（2026-11-25）

### 并行任务负责的 19 项

原九项加电网、化工、煤炭、石油化工、石油天然气生产、铸造、畜禽养殖、种植业、食品烟草酒饮料和精制茶、陆上交通运输。按用户新决定，先用原文与历史退修建立预期，再提前进行逐项 Stage B/C 设计和实现。经验证可开放具体功能。行业软件实现、原文的法定实施状态、RS05 正式发行三者分别维护。其中包含 GB/T 32150 通则和 18 项行业标准。

### 本任务负责的 34 项

用户另行授权补全目录内剩余的 34 项 GB/T 32151 行业标准。对应部分号为 3、6、9、12、14、17、18、19、20、24、28、29、30、31、32、33、35、36、37、38、39、40、42、43、44、45、46、47、48、49、50、51、52、54。两批共 53 项，其中 1 项通则、52 项行业标准。

本任务依次核对每项标准的边界、公式及输入量（Stage A），确定企业年度及分项核算的接入方式（Stage B），实现并核对手算例（Stage C）。与并行 19 项共用的计算入口、项目、Record 和 Word 路径在合并时统一验证。涉及结果的原文歧义登记到标准问题台账，按各项已确认的软件决定实施。

炭素材料继续作为参考标准。其余 51 个已实现的行业版次纳入产品测试使用范围，各行业的企业年度核算、分项试算及受限分支按实际验证范围列示。某项行业的完整支持须经该项独立 Stage D 验收后标注 `SUPPORTED`。Windows 正式发行另按 RS05 出口验收。

PR #66 已整合 53 项目录，其中 GB/T 32150—2025 为通则，52 个行业版次具备其已实现范围内的核算入口。后续 Windows 装配工作包以炭素材料和建筑石膏验证标准级离线工作流，并保留默认全量配置。当前实现范围、标准版次和草稿能力见[多标准架构](docs/architecture/STANDARD_CAPABILITY_ARCHITECTURE.md)，回归证据见[实施报告](IMPLEMENTATION_REPORT.md)。
