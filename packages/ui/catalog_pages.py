"""Compatibility imports for the standards and factor libraries."""

from PySide6.QtGui import QDesktopServices as QDesktopServices

from .factor_library_page import ParameterFactorLibraryPage
from .standard_library_page import StandardLibraryPage

__all__ = ["ParameterFactorLibraryPage", "StandardLibraryPage"]
