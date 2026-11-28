"""Business-facing status after writing a link to a saved formal record."""
from packages.application.project_workspaces import ProjectRecordAssociationError, ProjectWorkspace


def workspace_revision_merged(before: ProjectWorkspace, saved: ProjectWorkspace) -> bool:
    expected_revision = 0 if before.revision is None else before.revision + 1
    return saved.revision is not None and saved.revision > expected_revision


def project_association_notice(error: Exception, *, editor_can_save: bool = False) -> tuple[str, str]:
    if isinstance(error, ProjectRecordAssociationError):
        if getattr(error, "target_unavailable", False):
            return (
                "正式记录已保存。原项目或核算单元已删除，当前无法关联。",
                "可在核算记录页面查看该记录。",
            )
        if error.association_saved:
            status = (
                "核算记录已生成并关联到项目，但恢复标记未能清理。"
                if editor_can_save
                else "正式记录已保存，项目关联也已保存，但恢复标记未能清理。"
            )
            return (
                status,
                "项目关联已经保存，标记仍待恢复流程处理。可在核算记录页面查看该记录。",
            )
        if error.recovery_pending:
            return (
                "正式记录已保存，但项目关联失败；恢复信息已保留，项目关联待恢复。",
                "恢复标记已经写入。可重新打开软件继续恢复，或在核算记录页面查看该记录。",
            )
        guidance = (
            "请点击“保存项目”保存当前关联。"
            if editor_can_save
            else "请在核算记录页面查看该记录，并保存诊断信息以便排查项目关联。"
        )
        status = (
            "正式记录已保存，但项目关联失败，恢复标记未写入。"
            if editor_can_save
            else "正式记录已保存，但项目关联和恢复信息均未保存。"
        )
        return status, f"恢复标记写入失败。{guidance}"
    return (
        "正式记录已保存，但项目关联状态无法确认。",
        "请先在核算记录页面检查该记录，并保存诊断信息以便排查。",
    )
