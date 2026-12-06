# 报告输出架构

状态：当前实施表式3.1.0候选（历史3.0.0保留），待整阶段独立验收；继承主线RPT02/EXB01与公共Word导出入口。

## 数据流

不可变Record及其输入、结果、参数、Trace、Provenance、Reporting和资格快照 → Application 层构建只读 ReportModel → Infrastructure 层渲染 Word DOCX。

ReportModel不依赖Qt、SQLite、python-docx或openpyxl，只消费该Record冻结快照；不读取当前表单、不调用Calculator、不查询当前Catalog补参数或重算来源选择。旧快照不足时显示已有历史信息并提示限制，展示修约不回流计算。

用户已取消核算结果Excel导出，只保留Word报告；输入模板与导入不取消。Word使用用户批准的附录B填报模板的业务布局，运行时仅加载版本化JSON布局定义，不读取Excel或执行表格公式。Word纸张、分页、字体为可读性适配，结构验收与WPS检查单独记录，不将自动化结构检查冒充人工操作验收。

## 导出与审计

一份Word报告对应一条Record。联系人、地址、编制日期等补充信息仅用于该次导出，不回写Record。既有report_export_history和审计表保留，不新增数据库、不删除历史导出事件或改变Record状态。

SQLite 一次读取同一条有效记录的全部报告快照。生成 Word 后先暂存文件，再在与删除共用的写事务中核对记录仍有效、原子发布文件并追加导出审计。已有文件经确认后才替换。若新选的路径在生成期间被占用，软件保留占用该路径的文件并提示重新选择。删除先完成时，目标文件和导出审计均保持原状；导出先完成时，删除事件排在导出事件之后。已保存但审计失败时明确提示文件路径与审计状态。

补充信息优先回填该记录最近一次成功导出的值，包括用户明确清空的字段。该次未提供过的字段从冻结 Reporting 或记录基本信息预填，编制日期默认当天。新填入的文字如含 XML 1.0 不兼容字符，指出字段和字符编号。历史值在 Word 中按 `〔原字符 U+000B〕` 的形式显示相应字符，原快照保留。普通报告只展示业务内容。

## Excel输入

附录B输入Adapter负责批准母版的精确复制、整工作簿严格校验、OOXML原始词法证据和Decimal预览；不持有Record Repository。用户明确保存Canonical项目后再由CarbonAccountingUseCase正式核算；致命错误零Record、重复成功新增Record，不建立Excel算法或冻结公共Numeric交换。历史EXCEL_R2来源证据原样保留；新身份为EXCEL_APPENDIX_B。

projects迁移003保存可选Canonical Input及ingress_provenance；Qt form_state仍仅是Presentation State。allowlist codec保留Decimal、日期、枚举和嵌套输入，拒绝float、非有限数、未知类型/版本，不是公共Workspace Contract或.qzproj。项目通过Excel专用页面恢复，不静默映射为空GUI表单。

正式UseCase在raw_input的ingress_provenance冻结首次导入的工作簿哈希、模板/词法策略、单元身份和原始/标准化数值字符串；保存不重读变化后的文件，不改变公式、Resolver或records.sqlite Schema。

关联失败不重算、不撤销Record。分别反馈恢复标记写入失败、已保存标记后的关联失败、关联已保存后的标记清理失败；未保存标记时不能承诺重启自动恢复。

新正式模板保留批准的B.1～B.9九表并另设软件补充页，B.1只读且不参与输入；不含R2说明/基本信息/隐藏metadata页。旧EXCEL_R2仅作为项目与Record历史来源身份保留，不恢复新文件导入。本文是开发资料，不打包为运行资源。

## UAT03复用入口

新建核算结果区与记录页共用Presentation导出流程，仍由Application模型与Infrastructure DOCX renderer完成相同输出。新建页只有本次正式Record已保存且输入指纹未过期时可导出；修改后必须重算，不能读取未保存表单替代该Record。界面负责补充信息对话框、保存位置选择和操作反馈。Application 用例负责读取冻结记录、调用渲染器、发布文件和追加审计。

## GHG-RPT02标准专属布局边界

保留一个ReportModel和一个DOCX renderer。`appendix_b.py`负责本标准冻结快照到业务表的映射，`appendix_b_layout.json`只保存批准表名、表头、合并关系、列宽比例与标准脚注；没有公式或万能DSL。其他标准需独立批准的布局/映射后接入同一ReportTable结构；未登记标准显式拒绝，不能套用炭素表式。

ReportTable增加多层表头、头部/正文合并、脚注及上下文标题。B.3～B.5每个过程独立扩展同一表式；B.6逐设施行；B.7同一设施合计合并显示，不将冻结设施合计误充每个组分排放量。B.9批准模板只有七列，对应排放量及冻结自动参考焓值在表后按方向和条序逐项列示。

B.1两条总量只取ES与ET。`frozen_totals`共用到记录详情，EI仍为净间接排放量。输出电力/热力明细以负号明确扣减；B.1输出量按模板列示原正值，说明其在总量中扣减。显示单位转换使用显式DecimalPolicy的UnitService，仅供展示，不重算排放、不写回Record。未启用、真实零、未填写和历史未记录分别标记。未冻结的派生燃料含碳量不从低位发热量和单位热值含碳量重算。

表式3.0.0同时追溯来源母版及当前输入模板版本/SHA256。导出审计继续保存schema/template_version和DOCX哈希，DOCX属性区分业务表式与源模板。官方标准全文不进入包。

## 当前内部实现边界

通用ReportModel类型在`reporting/types.py`，公共`model.py`只分派到注册标准。炭素业务投影在`carbon_material_model.py`与`appendix_b.py`，记录页通过通用文本/HTML展示同一业务表，Word renderer不包含行业分支。旧UI独立B.1—B.9投影已移除，冻结汇总核对保留在共享B.1。

新Record的派生含碳量展示证据及实际因子类型在核算时冻结。读取报告时不调用Calculator、Resolver或当前Catalog；现有selection_method保持原义，来源类型、选择动作与版本/年度分开。该增量是本模块内部证据，不升级中央Frozen或数据库。

## B-FUME分段冻结增量（Issue020）

输入模板v9/2.7.0仅扩B.6；报告布局3.0.4在现有七列表式下逐真实源/计量边界列监测段，段起止区间置行说明，时长显示明确为监测段时长。新Record冻结源/边界/段身份、配对输入、同次采用FCh快照、逐段结果、独立报告窗口、完整性及未覆盖区间、已覆盖合计和方法版本。完整覆盖可表达该实例/边界完整期间；缺口只表达已覆盖部分，总量不代表完整期间，不补零或年化。Word与记录页共用冻结业务表，报告层不聚合/重算或查询当前目录补值。

旧FUME_V1项目读取/保存与按旧组合计算资格分开；旧记录没有区间时明确未证明覆盖，不由核算期补造。显式升级项目保留原输入副本，历史Record/Word不回填或重算。报告周期资格仍只判断报告周期，监测覆盖资格另存，不混同。


## B-EXTERNAL 冻结软件补充增量（Issue016）

新Record报告Schema为3.1.0、布局资源3.0.6；缺少软件补充冻结节点的历史报告仍用3.0.0，原内容不回填。补充节位于B.1后且明确为软件补充，非B.10或标准排放源。它只读取同Record的原ET、外部采用量、一次形成的补充合计及状态；不查询目录、不调用Calculator、不在消费者中求和，也不改变原ES/EI/ET、B.1或CalculationLine。

未纳入、纳入待补、纳入真实0、纳入合法正值、历史未记录分别显示。用户勾选声明同边界、同期且原结果未计入；软件未核验外部计算真实性或完整企业排放。原烟气监测覆盖不足与补充待补为独立维度，合法补充不能补齐原覆盖缺口。

当前Excel输入v11/2.9.0保留B.1—B.9并新增独立“软件补充”页；旧v2—v10原文件保留身份。行业payload6读取1—5时保留缺失为None，通用Canonical封套仍2，内外版本不一致拒绝。旧Record不迁移、不重算。当前为作者实施候选，须独立验收。
