"""
All application dialogs.
"""
import os
from typing import List, Optional, Tuple, Dict

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QVBoxLayout, QHBoxLayout, QFormLayout,
    QGridLayout, QLabel, QLineEdit, QTextEdit, QPlainTextEdit,
    QPushButton, QCheckBox, QSpinBox, QDoubleSpinBox, QComboBox,
    QSlider, QProgressBar, QListWidget, QListWidgetItem,
    QTabWidget, QWidget, QGroupBox, QRadioButton, QFileDialog,
    QMessageBox, QScrollArea, QFrame, QSizePolicy, QColorDialog,
    QAbstractItemView,
)
from PyQt6.QtCore import Qt, QSize, pyqtSignal, QThread, QObject
from PyQt6.QtGui import QColor, QFont, QPixmap, QIcon


# ── Find/Replace ──────────────────────────────────────────────────────────────

class FindDialog(QDialog):
    find_requested = pyqtSignal(str, bool, bool)   # text, case, whole
    replace_requested = pyqtSignal(str, str)
    replace_all_requested = pyqtSignal(str, str)

    def __init__(self, parent=None):
        super().__init__(parent, Qt.WindowType.Tool)
        self.setWindowTitle("Find & Replace")
        self.setMinimumWidth(400)
        self._build()

    def _build(self):
        layout = QVBoxLayout(self)

        tabs = QTabWidget()

        # Find tab
        find_w = QWidget()
        fl = QFormLayout(find_w)
        self.find_edit = QLineEdit()
        self.find_edit.returnPressed.connect(self._do_find)
        fl.addRow("Find:", self.find_edit)
        self.case_cb = QCheckBox("Case sensitive")
        self.whole_cb = QCheckBox("Whole words")
        fl.addRow(self.case_cb)
        fl.addRow(self.whole_cb)
        self.result_label = QLabel("")
        self.result_label.setStyleSheet("color: gray;")
        fl.addRow(self.result_label)
        find_btns = QHBoxLayout()
        self.prev_btn = QPushButton("◀ Previous")
        self.next_btn = QPushButton("Next ▶")
        self.prev_btn.clicked.connect(self._do_prev)
        self.next_btn.clicked.connect(self._do_find)
        find_btns.addWidget(self.prev_btn)
        find_btns.addWidget(self.next_btn)
        fl.addRow(find_btns)
        tabs.addTab(find_w, "Find")

        # Replace tab
        rep_w = QWidget()
        rl = QFormLayout(rep_w)
        self.rep_find_edit = QLineEdit()
        self.rep_edit = QLineEdit()
        rl.addRow("Find:", self.rep_find_edit)
        rl.addRow("Replace:", self.rep_edit)
        rep_btns = QHBoxLayout()
        rep_one = QPushButton("Replace")
        rep_all = QPushButton("Replace All")
        rep_one.clicked.connect(self._do_replace)
        rep_all.clicked.connect(self._do_replace_all)
        rep_btns.addWidget(rep_one)
        rep_btns.addWidget(rep_all)
        rl.addRow(rep_btns)
        tabs.addTab(rep_w, "Replace")

        layout.addWidget(tabs)
        close = QPushButton("Close")
        close.clicked.connect(self.hide)
        layout.addWidget(close, 0, Qt.AlignmentFlag.AlignRight)

    def set_result_count(self, n: int):
        self.result_label.setText(
            f"{n} match{'es' if n != 1 else ''} found" if n >= 0 else "Not found")

    def _do_find(self):
        self.find_requested.emit(
            self.find_edit.text(),
            self.case_cb.isChecked(),
            self.whole_cb.isChecked())

    def _do_prev(self):
        # Signal with negative flag (handled by viewer.search_prev)
        self.find_requested.emit(
            "__prev__" + self.find_edit.text(),
            self.case_cb.isChecked(),
            self.whole_cb.isChecked())

    def _do_replace(self):
        self.replace_requested.emit(
            self.rep_find_edit.text(), self.rep_edit.text())

    def _do_replace_all(self):
        self.replace_all_requested.emit(
            self.rep_find_edit.text(), self.rep_edit.text())


# ── Password ──────────────────────────────────────────────────────────────────

class PasswordDialog(QDialog):
    def __init__(self, parent=None, prompt: str = "Enter password:"):
        super().__init__(parent)
        self.setWindowTitle("Password Required")
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(prompt))
        self.pw_edit = QLineEdit()
        self.pw_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.pw_edit.returnPressed.connect(self.accept)
        layout.addWidget(self.pw_edit)
        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok |
                                QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        layout.addWidget(btns)

    def password(self) -> str:
        return self.pw_edit.text()


# ── Security / Permissions ────────────────────────────────────────────────────

class SecurityDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Document Security")
        self.setMinimumWidth(420)
        self._build()

    def _build(self):
        layout = QVBoxLayout(self)
        grp = QGroupBox("Passwords")
        fl = QFormLayout(grp)
        self.user_pw = QLineEdit()
        self.user_pw.setEchoMode(QLineEdit.EchoMode.Password)
        self.user_pw.setPlaceholderText("Optional — restricts opening")
        self.owner_pw = QLineEdit()
        self.owner_pw.setEchoMode(QLineEdit.EchoMode.Password)
        self.owner_pw.setPlaceholderText("Optional — restricts editing")
        fl.addRow("Open password:", self.user_pw)
        fl.addRow("Owner password:", self.owner_pw)
        layout.addWidget(grp)

        perm_grp = QGroupBox("Permissions (requires owner password)")
        pg = QVBoxLayout(perm_grp)
        self.perm_print = QCheckBox("Allow printing")
        self.perm_copy = QCheckBox("Allow copying text")
        self.perm_edit = QCheckBox("Allow editing")
        self.perm_annot = QCheckBox("Allow annotations")
        self.perm_forms = QCheckBox("Allow form filling")
        for cb in (self.perm_print, self.perm_copy, self.perm_edit,
                   self.perm_annot, self.perm_forms):
            cb.setChecked(True)
            pg.addWidget(cb)
        layout.addWidget(perm_grp)

        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok |
                                QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        layout.addWidget(btns)

    def get_passwords(self) -> Tuple[str, str]:
        return self.user_pw.text(), self.owner_pw.text()


# ── Document Properties ───────────────────────────────────────────────────────

class PropertiesDialog(QDialog):
    def __init__(self, meta: Dict, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Document Properties")
        self.setMinimumWidth(500)
        self._build(meta)

    def _build(self, meta: Dict):
        layout = QVBoxLayout(self)
        tabs = QTabWidget()

        # Description tab
        desc_w = QWidget()
        fl = QFormLayout(desc_w)
        self.title_edit = QLineEdit(meta.get("title", ""))
        self.author_edit = QLineEdit(meta.get("author", ""))
        self.subject_edit = QLineEdit(meta.get("subject", ""))
        self.keywords_edit = QLineEdit(meta.get("keywords", ""))
        fl.addRow("Title:", self.title_edit)
        fl.addRow("Author:", self.author_edit)
        fl.addRow("Subject:", self.subject_edit)
        fl.addRow("Keywords:", self.keywords_edit)
        tabs.addTab(desc_w, "Description")

        # Info tab (read-only)
        info_w = QWidget()
        il = QFormLayout(info_w)
        for label, key in [
            ("Creator:", "creator"), ("Producer:", "producer"),
            ("Created:", "creation_date"), ("Modified:", "mod_date"),
            ("Pages:", "page_count"), ("File Size:", "file_size"),
            ("Encrypted:", "encrypted"),
        ]:
            val = meta.get(key, "")
            if key == "file_size" and isinstance(val, int):
                val = f"{val:,} bytes ({val // 1024} KB)"
            lbl = QLabel(str(val))
            lbl.setTextInteractionFlags(
                Qt.TextInteractionFlag.TextSelectableByMouse)
            il.addRow(label, lbl)
        tabs.addTab(info_w, "Info")

        layout.addWidget(tabs)
        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok |
                                QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        layout.addWidget(btns)

    def get_metadata(self) -> Dict:
        return {
            "title": self.title_edit.text(),
            "author": self.author_edit.text(),
            "subject": self.subject_edit.text(),
            "keywords": self.keywords_edit.text(),
        }


# ── Merge PDFs ────────────────────────────────────────────────────────────────

class MergeDialog(QDialog):
    def __init__(self, current_path: Optional[str] = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Merge PDFs")
        self.setMinimumSize(500, 400)
        self._build(current_path)

    def _build(self, current_path: Optional[str]):
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(
            "Select PDF files to merge (in order):"))

        self.file_list = QListWidget()
        self.file_list.setSelectionMode(
            QAbstractItemView.SelectionMode.ExtendedSelection)
        if current_path:
            self.file_list.addItem(current_path)
        layout.addWidget(self.file_list)

        btn_row = QHBoxLayout()
        add_btn = QPushButton("+ Add Files")
        remove_btn = QPushButton("− Remove")
        up_btn = QPushButton("▲ Up")
        down_btn = QPushButton("▼ Down")
        add_btn.clicked.connect(self._add_files)
        remove_btn.clicked.connect(self._remove)
        up_btn.clicked.connect(self._move_up)
        down_btn.clicked.connect(self._move_down)
        for b in (add_btn, remove_btn, up_btn, down_btn):
            btn_row.addWidget(b)
        layout.addLayout(btn_row)

        fl = QFormLayout()
        self.output_edit = QLineEdit()
        browse_btn = QPushButton("Browse…")
        browse_btn.clicked.connect(self._browse_output)
        row = QHBoxLayout()
        row.addWidget(self.output_edit)
        row.addWidget(browse_btn)
        fl.addRow("Output file:", row)
        layout.addLayout(fl)

        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok |
                                QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        layout.addWidget(btns)

    def _add_files(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Select PDFs", "", "PDF files (*.pdf)")
        for p in paths:
            self.file_list.addItem(p)

    def _remove(self):
        for item in self.file_list.selectedItems():
            self.file_list.takeItem(self.file_list.row(item))

    def _move_up(self):
        row = self.file_list.currentRow()
        if row > 0:
            item = self.file_list.takeItem(row)
            self.file_list.insertItem(row - 1, item)
            self.file_list.setCurrentRow(row - 1)

    def _move_down(self):
        row = self.file_list.currentRow()
        if row < self.file_list.count() - 1:
            item = self.file_list.takeItem(row)
            self.file_list.insertItem(row + 1, item)
            self.file_list.setCurrentRow(row + 1)

    def _browse_output(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Output File", "", "PDF files (*.pdf)")
        if path:
            self.output_edit.setText(path)

    def get_files(self) -> List[str]:
        return [self.file_list.item(i).text()
                for i in range(self.file_list.count())]

    def get_output_path(self) -> str:
        return self.output_edit.text()


# ── Split PDF ─────────────────────────────────────────────────────────────────

class SplitDialog(QDialog):
    def __init__(self, page_count: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Split PDF")
        self.setMinimumWidth(420)
        self.page_count = page_count
        self._build()

    def _build(self):
        layout = QVBoxLayout(self)
        self.tab = QTabWidget()

        # Split by range tab
        range_w = QWidget()
        rl = QFormLayout(range_w)
        self.range_edit = QPlainTextEdit()
        self.range_edit.setPlaceholderText(
            "Enter page ranges, one per line:\n1-3\n4-7\n8-10")
        self.range_edit.setMaximumHeight(120)
        rl.addRow("Page ranges:", self.range_edit)
        self.range_dir = QLineEdit()
        b1 = QPushButton("Browse…")
        b1.clicked.connect(lambda: self._browse_dir(self.range_dir))
        row1 = QHBoxLayout()
        row1.addWidget(self.range_dir)
        row1.addWidget(b1)
        rl.addRow("Output directory:", row1)
        self.tab.addTab(range_w, "By Range")

        # Split by every N pages tab
        every_w = QWidget()
        el = QFormLayout(every_w)
        self.every_spin = QSpinBox()
        self.every_spin.setRange(1, 9999)
        self.every_spin.setValue(1)
        el.addRow("Split every N pages:", self.every_spin)
        self.every_dir = QLineEdit()
        b2 = QPushButton("Browse…")
        b2.clicked.connect(lambda: self._browse_dir(self.every_dir))
        row2 = QHBoxLayout()
        row2.addWidget(self.every_dir)
        row2.addWidget(b2)
        el.addRow("Output directory:", row2)
        self.tab.addTab(every_w, "Every N Pages")

        layout.addWidget(self.tab)
        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok |
                                QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        layout.addWidget(btns)

    def _browse_dir(self, edit: QLineEdit):
        d = QFileDialog.getExistingDirectory(self, "Select Directory")
        if d:
            edit.setText(d)

    def get_split_plan(self) -> List[Tuple]:
        """Returns list of (start_page, end_page, output_path)."""
        idx = self.tab.currentIndex()
        if idx == 0:  # by range
            ranges = []
            out_dir = self.range_dir.text() or "."
            for line in self.range_edit.toPlainText().strip().splitlines():
                line = line.strip()
                if "-" in line:
                    parts = line.split("-", 1)
                    try:
                        s = int(parts[0].strip()) - 1
                        e = int(parts[1].strip()) - 1
                        out = os.path.join(out_dir,
                                           f"split_{s+1}-{e+1}.pdf")
                        ranges.append((s, e, out))
                    except ValueError:
                        pass
            return ranges
        else:  # every N
            n = self.every_spin.value()
            out_dir = self.every_dir.text() or "."
            ranges = []
            start = 0
            while start < self.page_count:
                end = min(start + n - 1, self.page_count - 1)
                out = os.path.join(out_dir, f"split_{start+1}-{end+1}.pdf")
                ranges.append((start, end, out))
                start += n
            return ranges


# ── Watermark ─────────────────────────────────────────────────────────────────

class WatermarkDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Add Watermark")
        self.setMinimumWidth(380)
        self._color = QColor(180, 180, 180)
        self._build()

    def _build(self):
        layout = QVBoxLayout(self)
        fl = QFormLayout()

        self.text_edit = QLineEdit("CONFIDENTIAL")
        fl.addRow("Watermark text:", self.text_edit)

        self.font_size_spin = QSpinBox()
        self.font_size_spin.setRange(10, 200)
        self.font_size_spin.setValue(60)
        fl.addRow("Font size:", self.font_size_spin)

        self.opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.opacity_slider.setRange(5, 100)
        self.opacity_slider.setValue(30)
        self.opacity_label = QLabel("30%")
        self.opacity_slider.valueChanged.connect(
            lambda v: self.opacity_label.setText(f"{v}%"))
        op_row = QHBoxLayout()
        op_row.addWidget(self.opacity_slider)
        op_row.addWidget(self.opacity_label)
        fl.addRow("Opacity:", op_row)

        self.rotation_spin = QSpinBox()
        self.rotation_spin.setRange(-180, 180)
        self.rotation_spin.setValue(45)
        fl.addRow("Rotation:", self.rotation_spin)

        self.color_btn = QPushButton()
        self._update_color_btn()
        self.color_btn.clicked.connect(self._pick_color)
        fl.addRow("Color:", self.color_btn)

        self.all_pages_rb = QRadioButton("All pages")
        self.all_pages_rb.setChecked(True)
        self.custom_pages_rb = QRadioButton("Pages:")
        self.custom_pages_edit = QLineEdit()
        self.custom_pages_edit.setPlaceholderText("e.g. 1,3,5-10")
        pg_row = QHBoxLayout()
        pg_row.addWidget(self.all_pages_rb)
        pg_row.addWidget(self.custom_pages_rb)
        pg_row.addWidget(self.custom_pages_edit)
        fl.addRow("Apply to:", pg_row)

        layout.addLayout(fl)
        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok |
                                QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        layout.addWidget(btns)

    def _pick_color(self):
        col = QColorDialog.getColor(self._color, self)
        if col.isValid():
            self._color = col
            self._update_color_btn()

    def _update_color_btn(self):
        self.color_btn.setStyleSheet(
            f"background: {self._color.name()}; min-height: 24px;")

    def get_params(self) -> Dict:
        return {
            "text": self.text_edit.text(),
            "font_size": self.font_size_spin.value(),
            "opacity": self.opacity_slider.value() / 100.0,
            "rotation": self.rotation_spin.value(),
            "color": (self._color.redF(), self._color.greenF(),
                      self._color.blueF()),
            "all_pages": self.all_pages_rb.isChecked(),
            "custom_pages": self.custom_pages_edit.text(),
        }


# ── Header / Footer ───────────────────────────────────────────────────────────

class HeaderFooterDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Add Header & Footer")
        self.setMinimumWidth(420)
        self._build()

    def _build(self):
        layout = QVBoxLayout(self)
        fl = QFormLayout()

        self.header_edit = QLineEdit()
        self.header_edit.setPlaceholderText("Header text (empty = no header)")
        fl.addRow("Header:", self.header_edit)

        self.footer_edit = QLineEdit()
        self.footer_edit.setPlaceholderText(
            "Footer — use {page} and {total} for page numbers")
        fl.addRow("Footer:", self.footer_edit)

        self.font_size_spin = QSpinBox()
        self.font_size_spin.setRange(6, 36)
        self.font_size_spin.setValue(10)
        fl.addRow("Font size:", self.font_size_spin)

        self.margin_spin = QDoubleSpinBox()
        self.margin_spin.setRange(5, 100)
        self.margin_spin.setValue(30)
        fl.addRow("Margin (pt):", self.margin_spin)

        self.all_rb = QRadioButton("All pages")
        self.all_rb.setChecked(True)
        self.custom_rb = QRadioButton("Pages:")
        self.pages_edit = QLineEdit()
        self.pages_edit.setPlaceholderText("e.g. 1,3,5-10")
        row = QHBoxLayout()
        row.addWidget(self.all_rb)
        row.addWidget(self.custom_rb)
        row.addWidget(self.pages_edit)
        fl.addRow("Apply to:", row)

        layout.addLayout(fl)
        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok |
                                QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        layout.addWidget(btns)

    def get_params(self) -> Dict:
        return {
            "header": self.header_edit.text(),
            "footer": self.footer_edit.text(),
            "font_size": self.font_size_spin.value(),
            "margin": self.margin_spin.value(),
            "all_pages": self.all_rb.isChecked(),
            "custom_pages": self.pages_edit.text(),
        }


# ── Export ────────────────────────────────────────────────────────────────────

class ExportDialog(QDialog):
    def __init__(self, page_count: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Export")
        self.page_count = page_count
        self._build()

    def _build(self):
        layout = QVBoxLayout(self)
        fl = QFormLayout()

        self.fmt_combo = QComboBox()
        self.fmt_combo.addItems(["PNG", "JPEG", "TIFF", "BMP"])
        fl.addRow("Format:", self.fmt_combo)

        self.dpi_spin = QSpinBox()
        self.dpi_spin.setRange(72, 600)
        self.dpi_spin.setValue(150)
        fl.addRow("DPI:", self.dpi_spin)

        self.all_rb = QRadioButton("All pages")
        self.all_rb.setChecked(True)
        self.current_rb = QRadioButton("Current page only")
        self.custom_rb = QRadioButton("Pages:")
        self.pages_edit = QLineEdit()
        self.pages_edit.setPlaceholderText("e.g. 1,3,5-10")
        pg = QVBoxLayout()
        pg.addWidget(self.all_rb)
        pg.addWidget(self.current_rb)
        row = QHBoxLayout()
        row.addWidget(self.custom_rb)
        row.addWidget(self.pages_edit)
        pg.addLayout(row)
        fl.addRow("Pages:", pg)

        self.out_dir = QLineEdit()
        b = QPushButton("Browse…")
        b.clicked.connect(self._browse)
        row2 = QHBoxLayout()
        row2.addWidget(self.out_dir)
        row2.addWidget(b)
        fl.addRow("Output folder:", row2)

        layout.addLayout(fl)
        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok |
                                QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        layout.addWidget(btns)

    def _browse(self):
        d = QFileDialog.getExistingDirectory(self, "Output Directory")
        if d:
            self.out_dir.setText(d)

    def get_params(self, current_page: int = 0) -> Dict:
        pages = None
        if self.current_rb.isChecked():
            pages = [current_page]
        elif self.custom_rb.isChecked():
            pages = _parse_page_range(self.pages_edit.text(),
                                      self.page_count)
        return {
            "format": self.fmt_combo.currentText().lower(),
            "dpi": self.dpi_spin.value(),
            "pages": pages,
            "output_dir": self.out_dir.text(),
        }


# ── OCR ───────────────────────────────────────────────────────────────────────

class OCRDialog(QDialog):
    def __init__(self, page_count: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle("OCR — Optical Character Recognition")
        self.setMinimumSize(500, 360)
        self.page_count = page_count
        self._build()

    def _build(self):
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(
            "Extract text from scanned/image PDF pages using OCR.\n"
            "Requires tesseract-ocr to be installed."))

        fl = QFormLayout()
        self.lang_combo = QComboBox()
        self.lang_combo.addItems(["eng", "por", "eng+por", "deu", "fra",
                                   "spa", "ita", "rus", "chi_sim"])
        fl.addRow("Language:", self.lang_combo)

        self.all_rb = QRadioButton("All pages")
        self.all_rb.setChecked(True)
        self.current_rb = QRadioButton("Current page only")
        self.custom_rb = QRadioButton("Pages:")
        self.pages_edit = QLineEdit()
        pg = QVBoxLayout()
        pg.addWidget(self.all_rb)
        pg.addWidget(self.current_rb)
        row = QHBoxLayout()
        row.addWidget(self.custom_rb)
        row.addWidget(self.pages_edit)
        pg.addLayout(row)
        fl.addRow("Pages:", pg)
        layout.addLayout(fl)

        layout.addWidget(QLabel("Result:"))
        self.result_text = QPlainTextEdit()
        self.result_text.setReadOnly(True)
        layout.addWidget(self.result_text)

        btn_row = QHBoxLayout()
        self.run_btn = QPushButton("Run OCR")
        self.copy_btn = QPushButton("Copy to Clipboard")
        self.copy_btn.clicked.connect(
            lambda: __import__("PyQt6.QtWidgets",
                               fromlist=["QApplication"]).QApplication
            .clipboard().setText(self.result_text.toPlainText()))
        btn_row.addWidget(self.run_btn)
        btn_row.addWidget(self.copy_btn)
        btn_row.addStretch()
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        btn_row.addWidget(close)
        layout.addLayout(btn_row)

    def get_params(self, current_page: int = 0) -> Dict:
        pages = None
        if self.current_rb.isChecked():
            pages = [current_page]
        elif self.custom_rb.isChecked():
            pages = _parse_page_range(self.pages_edit.text(),
                                      self.page_count)
        return {
            "language": self.lang_combo.currentText(),
            "pages": pages,
        }


# ── Stamp picker ──────────────────────────────────────────────────────────────

class StampPickerDialog(QDialog):
    STAMP_NAMES = [
        "Approved", "As Is", "Confidential", "Departmental",
        "Draft", "Experimental", "Expired", "Final",
        "For Comment", "For Public Release", "Not Approved",
        "Not For Public Release", "Sold", "Top Secret",
    ]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Select Stamp")
        self.selected_index = 4  # Default: Draft
        self._build()

    def _build(self):
        layout = QVBoxLayout(self)
        self.list_widget = QListWidget()
        for name in self.STAMP_NAMES:
            self.list_widget.addItem(name)
        self.list_widget.setCurrentRow(self.selected_index)
        self.list_widget.itemDoubleClicked.connect(
            lambda: self.accept())
        layout.addWidget(self.list_widget)
        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok |
                                QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        layout.addWidget(btns)

    def get_index(self) -> int:
        return self.list_widget.currentRow()


# ── Page Insert ───────────────────────────────────────────────────────────────

class InsertPageDialog(QDialog):
    def __init__(self, current_page: int, page_count: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Insert Page")
        self._build(current_page, page_count)

    def _build(self, current: int, total: int):
        layout = QVBoxLayout(self)
        fl = QFormLayout()

        self.pos_combo = QComboBox()
        self.pos_combo.addItems(["Before current page",
                                  "After current page",
                                  "At beginning",
                                  "At end"])
        self.pos_combo.setCurrentIndex(1)
        fl.addRow("Position:", self.pos_combo)

        self.size_combo = QComboBox()
        self.size_combo.addItems(["A4 Portrait (210×297mm)",
                                   "A4 Landscape (297×210mm)",
                                   "Letter Portrait (8.5×11\")",
                                   "Letter Landscape (11×8.5\")",
                                   "A3 Portrait", "A3 Landscape",
                                   "Same as current page"])
        fl.addRow("Page size:", self.size_combo)

        layout.addLayout(fl)
        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok |
                                QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        layout.addWidget(btns)
        self._current = current
        self._total = total

    PAGE_SIZES = {
        0: (595.28, 841.89),    # A4 Portrait
        1: (841.89, 595.28),    # A4 Landscape
        2: (612, 792),           # Letter Portrait
        3: (792, 612),           # Letter Landscape
        4: (841.89, 1190.55),   # A3 Portrait
        5: (1190.55, 841.89),   # A3 Landscape
    }

    def get_params(self, current_w: float, current_h: float) -> Dict:
        pos_idx = self.pos_combo.currentIndex()
        if pos_idx == 0:
            at = self._current
        elif pos_idx == 1:
            at = self._current + 1
        elif pos_idx == 2:
            at = 0
        else:
            at = -1

        size_idx = self.size_combo.currentIndex()
        if size_idx == 6:
            w, h = current_w, current_h
        else:
            w, h = self.PAGE_SIZES.get(size_idx, (595.28, 841.89))
        return {"at": at, "width": w, "height": h}


# ── Signature ─────────────────────────────────────────────────────────────────

class SignatureDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Add Signature")
        self.setMinimumWidth(400)
        self._build()

    def _build(self):
        layout = QVBoxLayout(self)
        tabs = QTabWidget()

        # Type tab
        type_w = QWidget()
        tl = QVBoxLayout(type_w)
        tl.addWidget(QLabel("Type your name as a signature:"))
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("Your Name")
        self.name_edit.setFont(QFont("Brush Script MT", 24))
        tl.addWidget(self.name_edit)
        self.font_combo = QComboBox()
        self.font_combo.addItems(
            ["Arial", "Times New Roman", "Courier New",
             "Georgia", "Trebuchet MS"])
        self.font_combo.currentTextChanged.connect(
            lambda f: self.name_edit.setFont(QFont(f, 24)))
        tl.addWidget(self.font_combo)
        tabs.addTab(type_w, "Type")

        # Image tab
        img_w = QWidget()
        il = QVBoxLayout(img_w)
        il.addWidget(QLabel("Load a signature image (PNG/JPG):"))
        self.img_path = QLineEdit()
        self.img_path.setReadOnly(True)
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse_image)
        row = QHBoxLayout()
        row.addWidget(self.img_path)
        row.addWidget(browse)
        il.addLayout(row)
        self.img_preview = QLabel("No image selected")
        self.img_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.img_preview.setMinimumHeight(80)
        self.img_preview.setStyleSheet("background: #f0f0f0; border: 1px solid #ccc;")
        il.addWidget(self.img_preview)
        tabs.addTab(img_w, "Image")

        layout.addWidget(tabs)
        self._tabs = tabs

        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok |
                                QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        layout.addWidget(btns)

    def _browse_image(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Signature Image", "",
            "Images (*.png *.jpg *.jpeg *.bmp)")
        if path:
            self.img_path.setText(path)
            pix = QPixmap(path).scaledToHeight(
                80, Qt.TransformationMode.SmoothTransformation)
            self.img_preview.setPixmap(pix)

    def get_params(self) -> Dict:
        if self._tabs.currentIndex() == 0:
            return {"type": "text", "text": self.name_edit.text(),
                    "font": self.font_combo.currentText()}
        else:
            return {"type": "image", "path": self.img_path.text()}


# ── Print ─────────────────────────────────────────────────────────────────────

class PrintDialog(QDialog):
    def __init__(self, page_count: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Print")
        self.page_count = page_count
        self._build()

    def _build(self):
        layout = QVBoxLayout(self)
        fl = QFormLayout()

        self.all_rb = QRadioButton(f"All {self.page_count} pages")
        self.all_rb.setChecked(True)
        self.current_rb = QRadioButton("Current page")
        self.custom_rb = QRadioButton("Pages:")
        self.pages_edit = QLineEdit()
        self.pages_edit.setPlaceholderText("e.g. 1-3,5,7-9")
        pg = QVBoxLayout()
        pg.addWidget(self.all_rb)
        pg.addWidget(self.current_rb)
        row = QHBoxLayout()
        row.addWidget(self.custom_rb)
        row.addWidget(self.pages_edit)
        pg.addLayout(row)
        fl.addRow("Print range:", pg)

        self.copies_spin = QSpinBox()
        self.copies_spin.setRange(1, 99)
        self.copies_spin.setValue(1)
        fl.addRow("Copies:", self.copies_spin)

        self.fit_cb = QCheckBox("Fit to page")
        self.fit_cb.setChecked(True)
        fl.addRow(self.fit_cb)

        layout.addLayout(fl)
        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok |
                                QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        layout.addWidget(btns)

    def get_params(self, current_page: int = 0) -> Dict:
        pages = None
        if self.current_rb.isChecked():
            pages = [current_page]
        elif self.custom_rb.isChecked():
            pages = _parse_page_range(self.pages_edit.text(),
                                      self.page_count)
        return {
            "pages": pages,
            "copies": self.copies_spin.value(),
            "fit": self.fit_cb.isChecked(),
        }


# ── Preferences ───────────────────────────────────────────────────────────────

class PreferencesDialog(QDialog):
    def __init__(self, settings: Dict, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Preferences")
        self.setMinimumWidth(400)
        self._build(settings)

    def _build(self, s: Dict):
        layout = QVBoxLayout(self)
        tabs = QTabWidget()

        # General
        gen_w = QWidget()
        gl = QFormLayout(gen_w)
        self.restore_cb = QCheckBox("Restore last open file on startup")
        self.restore_cb.setChecked(s.get("restore_last", True))
        self.remember_zoom_cb = QCheckBox("Remember zoom level per file")
        self.remember_zoom_cb.setChecked(s.get("remember_zoom", False))
        self.recent_spin = QSpinBox()
        self.recent_spin.setRange(0, 30)
        self.recent_spin.setValue(s.get("recent_max", 10))
        gl.addRow(self.restore_cb)
        gl.addRow(self.remember_zoom_cb)
        gl.addRow("Recent files count:", self.recent_spin)
        tabs.addTab(gen_w, "General")

        # Appearance
        app_w = QWidget()
        al = QFormLayout(app_w)
        self.theme_combo = QComboBox()
        self.theme_combo.addItems(["Dark", "Light", "System"])
        self.theme_combo.setCurrentText(s.get("theme", "Dark"))
        self.page_bg_btn = QPushButton()
        self._page_bg = QColor(s.get("page_bg", "#404040"))
        self._update_page_bg_btn()
        self.page_bg_btn.clicked.connect(self._pick_bg)
        al.addRow("Theme:", self.theme_combo)
        al.addRow("Viewer background:", self.page_bg_btn)
        tabs.addTab(app_w, "Appearance")

        layout.addWidget(tabs)
        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok |
                                QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        layout.addWidget(btns)

    def _pick_bg(self):
        col = QColorDialog.getColor(self._page_bg, self)
        if col.isValid():
            self._page_bg = col
            self._update_page_bg_btn()

    def _update_page_bg_btn(self):
        self.page_bg_btn.setStyleSheet(
            f"background: {self._page_bg.name()}; min-height: 24px;")

    def get_settings(self) -> Dict:
        return {
            "restore_last": self.restore_cb.isChecked(),
            "remember_zoom": self.remember_zoom_cb.isChecked(),
            "recent_max": self.recent_spin.value(),
            "theme": self.theme_combo.currentText(),
            "page_bg": self._page_bg.name(),
        }


# ── Helpers ───────────────────────────────────────────────────────────────────

def _parse_page_range(text: str, total: int) -> List[int]:
    """Parse '1,3,5-10' into a list of 0-based page indices."""
    pages = set()
    for part in text.split(","):
        part = part.strip()
        if "-" in part:
            halves = part.split("-", 1)
            try:
                s = max(1, int(halves[0].strip()))
                e = min(total, int(halves[1].strip()))
                pages.update(range(s - 1, e))
            except ValueError:
                pass
        elif part.isdigit():
            n = int(part) - 1
            if 0 <= n < total:
                pages.add(n)
    return sorted(pages)
