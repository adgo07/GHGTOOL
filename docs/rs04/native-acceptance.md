# 原生实际使用验收：两项限定通过，其余NOT_RUN

2026-11-18，源码92aa10b7ba5da899390f8eac4564ab600856bf32。直接证据以[原生最终回执](native/2026-11-18-native.md)为准。用户已明确恢复本轮验收，不再请求CU恢复授权；首次停止保留为历史，不等同拒绝授权。整体原生出口未完成，不据工具限制判产品UI失败。

| 项目 | 结果 | 范围与证据 |
|---|---|---|
| 源码首页进入新建核算 | PASS（限定） | 可访问性树及Tab/Space进入，出现保存项目/计算并生成记录/燃料开关，焦点企业名称；不等于表单录入或核算通过 |
| Excel打开v11合成工作簿 | PASS（读取抽查） | Excel16.0.20326.20318受保护视图，AX读到B.5石墨化及B.6～B.9/软件补充；不等于保存回导 |
| PR63窄窗错误定位/整框可见、鼠标、来源切换、折叠/多条目 | NOT_RUN | coordinate input geometry is unavailable；截图window capture timed out；Tab/前置后焦点仍企业名称，未触发目标错误 |
| 中文输入法、实际字段输入 | NOT_RUN | 合成输入未获字段值回执，不能写输入已成功 |
| 项目保存重开/正式Record生命周期的原生操作 | NOT_RUN | 未完成可复核字段输入或核算；隔离accounting_records只读查询为0 |
| Excel原生保存回导 | NOT_RUN | 受保护视图，截图FrameArrived timed out，未取得新保存文件；06仅预操作副本，未重导或重标 |
| WPS打开/保存/回导 | NOT_RUN | 应用清单/App Paths/常见目录/卸载登记均未发现WPS |
| Word分页与版式 | NOT_RUN | 16.0.20326.20318受保护视图窗口已枚举，但正文/页码/截图未取得；两次状态读取unknown or expired node_repl continuation |
| 人工DPI/多屏/实际窗口尺寸 | NOT_RUN | 960×600仅启动请求，未取得实测像素或系统DPI；不以offscreen替代 |

启动为`python -B -m apps.carbon_accounting_desktop -qwindowgeometry 960x600`，进程限定临时LOCALAPPDATA；未验收EXE。Excel副本SHA256仍3bbf07482d9b8b793637f72a66ee4b395a4c4cad4ee5fd22121be6844b6e06c2，Word原生成清单SHA256仍7ad162f23987810b880b3e78e33174e69f1f0952af2da00ccaf7125b5615732a；没有原生另存新副本、没有回导证据。

后续需要能获取窗口图像且焦点可靠的Windows会话，或人工逐项操作回执及证据；WPS另需可用环境。无需再次请求用户授权CU。RS04整体BLOCKED，RS05未启动。自动化通过不替代剩余原生场景；真实企业/干净机/完整许可及正式Release归RS05，不新增为RS04阻塞。

最终保存入口补充：Excel已取得的可访问性树片段未显示“启用编辑”或“另存为”，无法确认可用保存入口；这不是用户拒绝，也不是全局禁止保存的结论。三个应用均未生成新保存副本。CU会话已正常总结并停止。
