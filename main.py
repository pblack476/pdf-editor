#!/usr/bin/env python3
"""
PDF Editor — entry point.
"""
import sys
import os

# Allow running from the repo root without installing
sys.path.insert(0, os.path.dirname(__file__))

from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QIcon

from ui.main_window import MainWindow


def main():
    # High-DPI — must be set before QApplication
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)

    app = QApplication(sys.argv)
    app.setApplicationName("PDF Editor")
    app.setOrganizationName("pdf-editor")
    app.setApplicationVersion("1.0.0")

    window = MainWindow()
    window.show()

    # Open file passed as CLI argument
    if len(sys.argv) > 1:
        path = sys.argv[1]
        if os.path.exists(path):
            window.open_file(path)
        else:
            from PyQt6.QtWidgets import QMessageBox
            QMessageBox.warning(window, "File Not Found",
                                f"Could not find: {path}")

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
