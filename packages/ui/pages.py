"""Compatibility imports for desktop pages."""

from PySide6.QtWidgets import QFileDialog as QFileDialog

from .dialogs import MessageBox as QMessageBox
from .excel_import_page import ExcelImportPage
from .home_page import HomePage
from .page_base import BasePage, Navigate, _card
from .page_factory import create_page
from .record_library_page import RecordLibraryPage
from .settings_page import SettingsPage

__all__ = [
    "BasePage",
    "ExcelImportPage",
    "HomePage",
    "Navigate",
    "RecordLibraryPage",
    "SettingsPage",
    "create_page",
]
