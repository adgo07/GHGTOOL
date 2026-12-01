# 国家因子库离线包发布

生产包位于 `packages/standards/national_default_factors.json`。条目保存官方原值和出处，绑定保存标准、因子用途、对象、地域、方向、核算适用期和采用值。生产包版次为 `ncsc-verified-vN`。软件按中国本地选择日应用发布日期、库可用日期和生命周期生效日，再按具体绑定的规则选择。核算适用期描述该值可用于哪些业务期间。

## 在上一批准包后追加变更

上一批准包可使用本地 JSON 或包含该包的 Git 提交。校验器按排序后的 JSON 字段、UTF-8 和紧凑分隔符计算 SHA-256，忽略换行、缩进和对象字段顺序。内容有变化时将生产包版次增加 1，填入上一包的 `previous_asset_sha256`。保留上一包已发布的条目、绑定和事件。

| 变更 | 录入方式 |
| --- | --- |
| 新版或新增适用对象 | 追加条目和适用绑定，填官方公开日期、库可用日期及相关证据。较旧版本是否仍可采用，按该绑定既有的选择规则和核算适用期判断。 |
| 条目纠正 | 追加带新 `verification_id` 和 `factor_id` 的条目，填写 `revises_verification_id`，将 `entry_revision` 递增 1。同步新增使用该条目的绑定，并通过生命周期事件明确替代哪些原有绑定。 |
| 撤回 | 添加 `withdrawn` 事件。生效后，目标绑定及同一口径中被该事件覆盖的较旧候选退出选择。 |
| 替代 | 添加 `superseded` 事件并指定新绑定。新绑定在同一选择范围和核算适用期内接替旧绑定，`binding_revision` 递增 1。 |
| 缩小范围 | 添加 `scope_narrowed` 事件。缩短适用期间时指定适用期更窄的新绑定并递增 `binding_revision`。整个地域、方向或对象退出时，对其原绑定记录该事件，并保留独立范围中的有效绑定。 |

历史条目和绑定的隐含修订号为 1。未显式填写 `binding_id` 的既有绑定使用按选择范围、核验号和适用起止日生成的标识。生命周期事件填写 `binding_id`、`action`、`effective_from`、`evidence_url` 和 `reason`。存在替代绑定时填写 `replacement_binding_id`，并将替代绑定与事件放入同一个发布包。

源表链接须来自 `data.ncsc.org.cn`。因子发布证据支持生态环境部与国家库的受认可域名，库版公告来源为生态环境部官网。新增来源类型时同步核对并更新代码中的来源类型与域名映射。

## 发布校验

使用交付批准记录中的上一包或提交执行以下任一命令。输出会列出待发布包版次和摘要。CI 在合并候选上与目标分支已批准版本核对，主分支推送时与推送前的版本核对。

```powershell
python scripts/validate_national_factor_release.py --previous-ref <上一批准提交>
python scripts/validate_national_factor_release.py --previous <上一批准包.json>
python -m unittest tests.test_ncsc_factor_lifecycle -v
```

重叠绑定、未经核对的来源、原地改写、删除历史、版次断链和缺少同步替代绑定会阻止发布。核算记录保存实际采用值及其条目、绑定和包身份，旧记录按冻结证据读取。
