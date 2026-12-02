"""Business-facing feedback for project record associations and recovery."""
import logging

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from packages.application.project_workspaces import (
    ProjectRecordAssociationError, ProjectRecoveryIssue, ProjectWorkspace, ProjectWorkspaceRepositoryError,
    ProjectWorkspaceService,
)
from .dialogs import MessageBox

_LOGGER = logging.getLogger(__name__)


def project_recovery_ids(service: ProjectWorkspaceService | None) -> set[str]:
    reader = getattr(service, "recovery_issues", None)
    return {issue.project_id for issue in reader()} if callable(reader) else set()


def assert_project_writable(service: ProjectWorkspaceService | None, project_id: str) -> None:
    check = getattr(service, "assert_writable", None)
    if callable(check):
        check(project_id)


class ProjectRecoveryNotice(QWidget):
    record_requested = Signal(str)

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("projectRecoveryNotice")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.summary = QLabel(self)
        self.summary.setWordWrap(True)
        self.summary.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.summary)
        actions = QHBoxLayout()
        self._details_button = QPushButton("查看恢复信息", self)
        self._details_button.clicked.connect(self._show_details)
        actions.addWidget(self._details_button)
        self.open_record_button = QPushButton("查看待关联记录", self)
        self.open_record_button.clicked.connect(self._open_record)
        actions.addWidget(self.open_record_button)
        actions.addStretch(1)
        layout.addLayout(actions)
        self.set_issue(None)

    def set_issue(self, issue: ProjectRecoveryIssue | None, project_name: str = "") -> None:
        self._issue = issue
        self._project_name = project_name
        self.summary.setText(
            f"项目“{project_name}”只读。核算记录关联有待恢复，可在核算记录页面查看已保存的记录。"
            if issue is not None else ""
        )
        self._details_button.setVisible(issue is not None)
        self.open_record_button.setVisible(bool(issue is not None and issue.record_id))
        self.setVisible(issue is not None)

    def refresh(self, service: ProjectWorkspaceService | None, project_id: str, project_name: str) -> bool:
        """Refresh the notice and return whether the editor should be read-only."""
        try:
            reader = getattr(service, "recovery_issue", None)
            issue = reader(project_id) if callable(reader) else None
        except (ProjectWorkspaceRepositoryError, OSError):
            _LOGGER.exception("Unable to read project recovery status")
            self.set_issue(None)
            self.summary.setText("暂时无法确认项目的恢复状态。请检查本地项目数据，重新打开项目后再试。")
            self.show()
            return True
        self.set_issue(issue, project_name)
        return issue is not None

    def _open_record(self) -> None:
        if self._issue is not None and self._issue.record_id:
            self.record_requested.emit(self._issue.record_id)

    def _show_details(self) -> None:
        issue = self._issue
        if issue is None:
            return
        box = MessageBox(self)
        box.setWindowTitle("项目恢复信息")
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse | Qt.TextInteractionFlag.TextSelectableByKeyboard
        )
        box.setText(
            f"项目：{self._project_name}\n"
            "请先关闭软件并备份当前本地数据。请让数据管理员核对可用备份和记录关联后恢复项目。"
            "恢复完成后重新打开软件。其他项目可以继续使用。\n\n"
            f"项目标识：{issue.project_id}\n核算记录标识：{issue.record_id}\n核算单元标识：{issue.unit_id}"
        )
        box.addButton(MessageBox.StandardButton.Ok)
        try:
            box.exec()
        finally:
            box.deleteLater()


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
