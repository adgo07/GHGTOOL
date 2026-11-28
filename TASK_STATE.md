# 多标准离线边界与功能修复

2026-11-28。基线为 PR63 合并提交 `1b37e391ec41720e743510e68347fa2d21d160f1`。PR63 的 Windows 全量与独立包检查已通过。历史回执见 [Windows CI](https://github.com/adgo07/GHGTOOL/actions/runs/42859240059)。

当前包以 Windows 现有功能回归为基础。验收使用隔离的临时 SQLite 库、现行炭素输入和仅存在于测试中的第二种标准。真实第二标准仍按现有路线开发。实施与验收证据归入 IMPLEMENTATION_REPORT.md。

已建立 [PR 65](https://github.com/adgo07/GHGTOOL/pull/65)。实现和本地复验已记录在 IMPLEMENTATION_REPORT.md。合并状态与必需检查可从该 PR 的当前回执核对。
