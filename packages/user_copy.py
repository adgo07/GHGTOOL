"""Shared wording for user actions and outcomes across desktop, Excel and Word."""

CREATE_RECORD = "核算并生成记录"
RECORD_CREATED_EACH_TIME = "每次核算成功都会新增一条核算记录。"
DISABLED_SOURCE = "停用后保留已填数据，本次核算不计入。"
SAVE_BEFORE_CALC = f"请先保存项目，再{CREATE_RECORD}。"
DRAFT_REPORT = "Word 报告（编制稿）"
EXPORT_REPORT = f"导出 {DRAFT_REPORT}"
DRAFT_REPORT_NOTICE = "编制稿供内部核对。正式提交前，请补齐所需资料及附表并确认签署。"
ANNUAL_TEMPLATE = "年度 Excel 填报模板"
IMPORT_ANNUAL_TEMPLATE = f"导入{ANNUAL_TEMPLATE}"
EXPORT_ANNUAL_TEMPLATE = f"导出{ANNUAL_TEMPLATE}"
PREVIEW_WORKBOOK = "检查并预览工作簿"
RECORD_MISSING = "当时未记录"

STANDARD_TESTING_LABEL = "测试"
STANDARD_IMPLEMENTED_LABEL = "已实现，待验收"
STANDARD_TRIAL_LABEL = "可分项试算"
STANDARD_UNAVAILABLE_LABEL = "未开放"
STANDARD_COMMON_RULES_LABEL = "—"
SUPPORT_STATUS_HELP = {
    STANDARD_TESTING_LABEL: "可试用行业年度核算流程。",
    STANDARD_IMPLEMENTED_LABEL: "已实现炭素材料专用核算流程。",
    STANDARD_TRIAL_LABEL: "可试算已核对的活动。",
    STANDARD_UNAVAILABLE_LABEL: "当前配置未提供核算入口。",
    STANDARD_COMMON_RULES_LABEL: "配套通则无单独的支持等级。",
}
GENERAL_SUPPORT_QUALIFICATION = "在正式支持验收完成前，核算结果和报告供核对使用。"
