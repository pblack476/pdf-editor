"""
Main application window.
"""
import os
import json
import tempfile
from typing import Optional, List, Dict

from PyQt6.QtWidgets import (
    QMainWindow, QWidget, QSplitter, QToolBar, QStatusBar,
    QMenuBar, QMenu, QDockWidget, QLabel, QLineEdit,
    QSpinBox, QComboBox, QToolButton, QFileDialog, QMessageBox,
    QApplication, QProgressDialog, QInputDialog, QColorDialog,
    QDialog, QTabWidget, QVBoxLayout, QHBoxLayout, QFrame,
    QPushButton, QSizePolicy,
)
from PyQt6.QtCore import (
    Qt, QTimer, QSettings, QSize, pyqtSignal, QThread, QObject,
)
from PyQt6.QtGui import (
    QAction, QActionGroup, QKeySequence, QIcon, QColor, QPixmap,
    QPainter, QFont, QImage,
)
from PyQt6.QtPrintSupport import QPrinter, QPrintDialog

import fitz

from core.document import PDFDocument
from ui.viewer import PDFViewer, Tool
from ui.sidebar import Sidebar
from ui.dialogs import (
    FindDialog, PasswordDialog, SecurityDialog, PropertiesDialog,
    MergeDialog, SplitDialog, WatermarkDialog, HeaderFooterDialog,
    ExportDialog, OCRDialog, StampPickerDialog, InsertPageDialog,
    SignatureDialog, PrintDialog, PreferencesDialog,
)

SETTINGS_FILE = os.path.expanduser("~/.config/pdf_editor/settings.json")
RECENT_MAX = 10


def _color_icon(color: QColor, size: int = 16) -> QIcon:
    """Create a solid-color icon."""
    pix = QPixmap(size, size)
    pix.fill(color)
    return QIcon(pix)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("PDF Editor")
        self.setMinimumSize(1100, 720)

        self._doc = PDFDocument()
        self._settings: Dict = self._load_settings()
        self._recent_files: List[str] = self._settings.get("recent_files", [])
        self._find_dialog: Optional[FindDialog] = None
        self._current_file: Optional[str] = None

        self._build_ui()
        self._build_menus()
        self._build_toolbars()
        self._build_status_bar()
        self._connect_signals()
        self._apply_theme()
        self._restore_window()

        # Restore last file
        if (self._settings.get("restore_last") and
                self._recent_files and
                os.path.exists(self._recent_files[0])):
            QTimer.singleShot(100, lambda: self.open_file(self._recent_files[0]))

    # ── UI Construction ───────────────────────────────────────────────────────

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QHBoxLayout(central)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)

        self.sidebar = Sidebar()
        self.sidebar.setMinimumWidth(160)
        self.sidebar.setMaximumWidth(320)

        self.viewer = PDFViewer()
        self.viewer.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        self.splitter.addWidget(self.sidebar)
        self.splitter.addWidget(self.viewer)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setSizes([220, 900])
        self.splitter.setHandleWidth(3)

        main_layout.addWidget(self.splitter)

    # ── Menus ─────────────────────────────────────────────────────────────────

    def _build_menus(self):
        mb = self.menuBar()

        # ─ File ─
        fm = mb.addMenu("&File")
        self._add_action(fm, "New", self.file_new,
                         QKeySequence.StandardKey.New)
        self._add_action(fm, "Open…", self.file_open,
                         QKeySequence.StandardKey.Open)
        self._recent_menu = fm.addMenu("Recent Files")
        self._refresh_recent_menu()
        fm.addSeparator()
        self._add_action(fm, "Save", self.file_save,
                         QKeySequence.StandardKey.Save)
        self._add_action(fm, "Save As…", self.file_save_as,
                         QKeySequence("Ctrl+Shift+S"))
        self._add_action(fm, "Save a Copy…", self.file_save_copy)
        fm.addSeparator()
        self._add_action(fm, "Close", self.file_close,
                         QKeySequence.StandardKey.Close)
        fm.addSeparator()
        self._add_action(fm, "Document Properties…", self.show_properties)
        fm.addSeparator()
        self._add_action(fm, "Print…", self.file_print,
                         QKeySequence.StandardKey.Print)
        fm.addSeparator()
        self._add_action(fm, "Exit", self.close, QKeySequence("Ctrl+Q"))

        # ─ Edit ─
        em = mb.addMenu("&Edit")
        self._undo_action = self._add_action(
            em, "Undo", self.edit_undo, QKeySequence.StandardKey.Undo)
        self._redo_action = self._add_action(
            em, "Redo", self.edit_redo, QKeySequence.StandardKey.Redo)
        em.addSeparator()
        self._add_action(em, "Copy Text", self.edit_copy_text,
                         QKeySequence.StandardKey.Copy)
        self._add_action(em, "Select All", self.edit_select_all,
                         QKeySequence.StandardKey.SelectAll)
        em.addSeparator()
        self._add_action(em, "Find / Replace…", self.show_find,
                         QKeySequence.StandardKey.Find)
        em.addSeparator()
        self._add_action(em, "Preferences…", self.show_preferences)

        # ─ View ─
        vm = mb.addMenu("&View")
        self._add_action(vm, "Zoom In", self.viewer.zoom_in,
                         QKeySequence.StandardKey.ZoomIn)
        self._add_action(vm, "Zoom Out", self.viewer.zoom_out,
                         QKeySequence.StandardKey.ZoomOut)
        self._add_action(vm, "Fit Page", self.viewer.zoom_fit_page,
                         QKeySequence("Ctrl+0"))
        self._add_action(vm, "Fit Width", self.viewer.zoom_fit_width,
                         QKeySequence("Ctrl+1"))
        self._add_action(vm, "Actual Size", self.viewer.zoom_actual_size,
                         QKeySequence("Ctrl+Alt+0"))
        vm.addSeparator()
        self._add_action(vm, "First Page", self.viewer.first_page,
                         QKeySequence("Ctrl+Home"))
        self._add_action(vm, "Previous Page", self.viewer.prev_page,
                         QKeySequence("Alt+Left"))
        self._add_action(vm, "Next Page", self.viewer.next_page,
                         QKeySequence("Alt+Right"))
        self._add_action(vm, "Last Page", self.viewer.last_page,
                         QKeySequence("Ctrl+End"))
        vm.addSeparator()
        self._sidebar_action = self._add_action(
            vm, "Show Sidebar", self._toggle_sidebar,
            QKeySequence("Ctrl+B"), checkable=True, checked=True)
        vm.addSeparator()
        self._add_action(vm, "Full Screen",
                         self._toggle_fullscreen, QKeySequence("F11"))
        vm.addSeparator()
        # Rotation
        rot_menu = vm.addMenu("Rotate View")
        self._add_action(rot_menu, "Rotate 90° Clockwise",
                         lambda: self._rotate_current(90))
        self._add_action(rot_menu, "Rotate 90° Counter-Clockwise",
                         lambda: self._rotate_current(-90))
        self._add_action(rot_menu, "Rotate 180°",
                         lambda: self._rotate_current(180))

        # ─ Document ─
        dm = mb.addMenu("&Document")
        pm = dm.addMenu("Pages")
        self._add_action(pm, "Insert Blank Page…", self.page_insert)
        self._add_action(pm, "Delete Current Page", self.page_delete)
        self._add_action(pm, "Copy Current Page", self.viewer.copy_current_page)
        pm.addSeparator()
        self._add_action(pm, "Rotate 90° CW",
                         lambda: self._rotate_current(90))
        self._add_action(pm, "Rotate 90° CCW",
                         lambda: self._rotate_current(-90))
        pm.addSeparator()
        self._add_action(pm, "Extract Pages…", self.page_extract)
        dm.addSeparator()
        self._add_action(dm, "Merge PDFs…", self.doc_merge)
        self._add_action(dm, "Split PDF…", self.doc_split)
        dm.addSeparator()
        self._add_action(dm, "Add Watermark…", self.doc_watermark)
        self._add_action(dm, "Add Header & Footer…", self.doc_header_footer)
        dm.addSeparator()
        self._add_action(dm, "Flatten Forms", self.doc_flatten_forms)
        dm.addSeparator()
        self._add_action(dm, "Export as Images…", self.doc_export_images)
        self._add_action(dm, "OCR…", self.doc_ocr)

        # ─ Tools ─
        tm = mb.addMenu("&Tools")
        self._tool_group = QActionGroup(self)
        self._tool_group.setExclusive(True)

        def _tool_action(name: str, tool: Tool, shortcut: str = "") -> QAction:
            a = self._add_action(tm, name, lambda: self.viewer.set_tool(tool),
                                  QKeySequence(shortcut) if shortcut else None,
                                  checkable=True)
            self._tool_group.addAction(a)
            return a

        self._tool_actions: Dict[Tool, QAction] = {
            Tool.SELECT: _tool_action("Select / Cursor", Tool.SELECT, "V"),
            Tool.PAN: _tool_action("Hand / Pan", Tool.PAN, "H"),
        }
        tm.addSeparator()
        self._tool_actions[Tool.TEXT_INSERT] = _tool_action(
            "Insert Text", Tool.TEXT_INSERT, "T")
        self._tool_actions[Tool.TEXT_BOX] = _tool_action(
            "Text Box", Tool.TEXT_BOX, "Shift+T")
        tm.addSeparator()
        ann_menu = tm.addMenu("Annotation Tools")
        for name, tool, sc in [
            ("Highlight", Tool.HIGHLIGHT, "U"),
            ("Underline", Tool.UNDERLINE, "Shift+U"),
            ("Strikethrough", Tool.STRIKETHROUGH, ""),
            ("Sticky Note", Tool.STICKY_NOTE, "S"),
        ]:
            a = self._add_action(ann_menu, name,
                                  lambda t=tool: self.viewer.set_tool(t),
                                  QKeySequence(sc) if sc else None,
                                  checkable=True)
            self._tool_group.addAction(a)
            self._tool_actions[tool] = a
        shape_menu = tm.addMenu("Shape Tools")
        for name, tool in [
            ("Rectangle", Tool.RECTANGLE),
            ("Ellipse / Circle", Tool.CIRCLE),
            ("Line", Tool.LINE),
            ("Arrow", Tool.ARROW),
            ("Freehand Draw", Tool.FREEHAND),
        ]:
            a = self._add_action(shape_menu, name,
                                  lambda t=tool: self.viewer.set_tool(t),
                                  checkable=True)
            self._tool_group.addAction(a)
            self._tool_actions[tool] = a
        tm.addSeparator()
        self._tool_actions[Tool.STAMP] = _tool_action(
            "Stamp", Tool.STAMP, "")
        self._tool_actions[Tool.ERASER] = _tool_action(
            "Eraser / Delete", Tool.ERASER, "E")
        tm.addSeparator()
        self._tool_actions[Tool.REDACT] = _tool_action(
            "Redact (Black Out)", Tool.REDACT, "")
        self._tool_actions[Tool.CROP] = _tool_action(
            "Crop Page", Tool.CROP, "")
        self._tool_actions[Tool.IMAGE_INSERT] = _tool_action(
            "Insert Image", Tool.IMAGE_INSERT, "")
        self._tool_actions[Tool.FORM_FILL] = _tool_action(
            "Form Fill", Tool.FORM_FILL, "F")
        self._tool_actions[Tool.SELECT].setChecked(True)
        tm.addSeparator()
        self._add_action(tm, "Pick Stamp Type…", self.tools_pick_stamp)
        self._add_action(tm, "Set Annotation Color…",
                          self.tools_set_annot_color)
        self._add_action(tm, "Set Draw Color…", self.tools_set_draw_color)
        self._add_action(tm, "Set Line Width…", self.tools_set_line_width)
        self._add_action(tm, "Set Font Size…", self.tools_set_font_size)

        # ─ Security ─
        sm = mb.addMenu("&Security")
        self._add_action(sm, "Set Passwords & Permissions…",
                          self.security_set_password)
        self._add_action(sm, "Remove Password…", self.security_remove_password)
        sm.addSeparator()
        self._add_action(sm, "Add Digital Signature…", self.security_signature)

        # ─ Help ─
        hm = mb.addMenu("&Help")
        self._add_action(hm, "Keyboard Shortcuts", self.help_shortcuts)
        self._add_action(hm, "About", self.help_about)

    def _add_action(self, menu_or_toolbar, text: str, slot=None,
                     shortcut=None, checkable: bool = False,
                     checked: bool = False) -> QAction:
        a = QAction(text, self)
        if slot:
            a.triggered.connect(slot)
        if shortcut:
            a.setShortcut(shortcut)
        if checkable:
            a.setCheckable(True)
            a.setChecked(checked)
        if hasattr(menu_or_toolbar, "addAction"):
            menu_or_toolbar.addAction(a)
        return a

    # ── Toolbars ──────────────────────────────────────────────────────────────

    def _build_toolbars(self):
        icon_size = QSize(24, 24)

        # ─ Main toolbar ─
        main_tb = QToolBar("Main")
        main_tb.setIconSize(icon_size)
        main_tb.setObjectName("toolbar_main")
        self.addToolBar(main_tb)

        main_tb.addAction(self._make_icon_action(
            "📄", "New", self.file_new))
        main_tb.addAction(self._make_icon_action(
            "📂", "Open", self.file_open))
        main_tb.addAction(self._make_icon_action(
            "💾", "Save", self.file_save))
        main_tb.addSeparator()
        main_tb.addAction(self._make_icon_action(
            "🖨️", "Print", self.file_print))
        main_tb.addSeparator()
        self._undo_tb = self._make_icon_action("↩", "Undo", self.edit_undo)
        self._redo_tb = self._make_icon_action("↪", "Redo", self.edit_redo)
        main_tb.addAction(self._undo_tb)
        main_tb.addAction(self._redo_tb)
        main_tb.addSeparator()

        # Page navigation
        self._page_spin = QSpinBox()
        self._page_spin.setMinimum(1)
        self._page_spin.setMaximum(1)
        self._page_spin.setFixedWidth(60)
        self._page_spin.valueChanged.connect(
            lambda v: self.viewer.go_to_page(v - 1))
        self._page_label = QLabel(" / 0")
        main_tb.addWidget(QLabel(" Page "))
        main_tb.addWidget(self._page_spin)
        main_tb.addWidget(self._page_label)
        main_tb.addSeparator()

        # Zoom
        main_tb.addAction(self._make_icon_action(
            "🔍−", "Zoom Out", self.viewer.zoom_out))
        self._zoom_combo = QComboBox()
        self._zoom_combo.setEditable(True)
        self._zoom_combo.setFixedWidth(80)
        for pct in ["50%", "75%", "100%", "125%", "150%",
                     "175%", "200%", "300%", "400%"]:
            self._zoom_combo.addItem(pct)
        self._zoom_combo.setCurrentText("100%")
        self._zoom_combo.currentTextChanged.connect(self._on_zoom_combo)
        main_tb.addWidget(self._zoom_combo)
        main_tb.addAction(self._make_icon_action(
            "🔍+", "Zoom In", self.viewer.zoom_in))
        main_tb.addAction(self._make_icon_action(
            "⊡", "Fit Page", self.viewer.zoom_fit_page))
        main_tb.addAction(self._make_icon_action(
            "↔", "Fit Width", self.viewer.zoom_fit_width))

        # ─ Tools toolbar ─
        tools_tb = QToolBar("Tools")
        tools_tb.setIconSize(icon_size)
        tools_tb.setObjectName("toolbar_tools")
        self.addToolBar(tools_tb)

        def _tb_tool(emoji: str, tooltip: str, tool: Tool):
            a = self._make_icon_action(emoji, tooltip,
                                        lambda: self._activate_tool(tool))
            a.setCheckable(True)
            tools_tb.addAction(a)
            return a

        self._tb_tool_actions: Dict[Tool, QAction] = {}
        for emoji, tip, tool in [
            ("↖", "Select", Tool.SELECT),
            ("✋", "Pan", Tool.PAN),
            ("T", "Insert Text", Tool.TEXT_INSERT),
            ("📝", "Text Box", Tool.TEXT_BOX),
            ("🖊", "Highlight", Tool.HIGHLIGHT),
            ("U̲", "Underline", Tool.UNDERLINE),
            ("S̶", "Strikethrough", Tool.STRIKETHROUGH),
            ("📌", "Sticky Note", Tool.STICKY_NOTE),
            ("▭", "Rectangle", Tool.RECTANGLE),
            ("◯", "Ellipse", Tool.CIRCLE),
            ("╱", "Line", Tool.LINE),
            ("→", "Arrow", Tool.ARROW),
            ("✏️", "Freehand", Tool.FREEHAND),
            ("🖼", "Insert Image", Tool.IMAGE_INSERT),
            ("📋", "Stamp", Tool.STAMP),
            ("⬛", "Redact", Tool.REDACT),
            ("✂", "Crop", Tool.CROP),
            ("🗑", "Eraser", Tool.ERASER),
            ("📄", "Form Fill", Tool.FORM_FILL),
        ]:
            self._tb_tool_actions[tool] = _tb_tool(emoji, tip, tool)

        tools_tb.addSeparator()

        # Color indicators
        self._draw_color_btn = QPushButton()
        self._draw_color_btn.setFixedSize(24, 24)
        self._draw_color_btn.setToolTip("Draw Color")
        self._draw_color_btn.clicked.connect(self.tools_set_draw_color)
        tools_tb.addWidget(self._draw_color_btn)

        self._annot_color_btn = QPushButton()
        self._annot_color_btn.setFixedSize(24, 24)
        self._annot_color_btn.setToolTip("Annotation Color")
        self._annot_color_btn.clicked.connect(self.tools_set_annot_color)
        tools_tb.addWidget(self._annot_color_btn)
        self._update_color_buttons()

        # ─ Find toolbar ─
        find_tb = QToolBar("Find")
        find_tb.setObjectName("toolbar_find")
        self.addToolBarBreak()
        self.addToolBar(find_tb)
        find_tb.setVisible(False)
        self._find_toolbar = find_tb
        self._find_toolbar_edit = QLineEdit()
        self._find_toolbar_edit.setPlaceholderText("Search document…")
        self._find_toolbar_edit.setMaximumWidth(280)
        self._find_toolbar_edit.returnPressed.connect(self._quick_search_next)
        self._find_toolbar_edit.textChanged.connect(self._quick_search)
        find_tb.addWidget(QLabel("  Find: "))
        find_tb.addWidget(self._find_toolbar_edit)
        find_tb.addAction(self._make_icon_action(
            "◀", "Previous", self._quick_search_prev))
        find_tb.addAction(self._make_icon_action(
            "▶", "Next", self._quick_search_next))
        self._find_result_label = QLabel("")
        find_tb.addWidget(self._find_result_label)
        find_tb.addSeparator()
        find_tb.addAction(self._make_icon_action(
            "✕", "Close", lambda: find_tb.setVisible(False)))

        # Mark SELECT as active initially
        self._tb_tool_actions[Tool.SELECT].setChecked(True)

    def _activate_tool(self, tool: Tool):
        self.viewer.set_tool(tool)
        for t, a in self._tb_tool_actions.items():
            a.setChecked(t == tool)
        if tool in self._tool_actions:
            self._tool_actions[tool].setChecked(True)

    def _make_icon_action(self, emoji: str, tooltip: str,
                           slot=None) -> QAction:
        a = QAction(emoji, self)
        a.setToolTip(tooltip)
        if slot:
            a.triggered.connect(slot)
        return a

    # ── Status bar ────────────────────────────────────────────────────────────

    def _build_status_bar(self):
        sb = self.statusBar()
        self._status_label = QLabel("Ready")
        self._page_info_label = QLabel("")
        self._zoom_label = QLabel("")
        self._modified_label = QLabel("")
        self._modified_label.setStyleSheet("color: orange;")
        sb.addWidget(self._status_label, 1)
        sb.addPermanentWidget(self._modified_label)
        sb.addPermanentWidget(self._zoom_label)
        sb.addPermanentWidget(self._page_info_label)

    # ── Signal connections ────────────────────────────────────────────────────

    def _connect_signals(self):
        self.viewer.page_changed.connect(self._on_page_changed)
        self.viewer.zoom_changed.connect(self._on_zoom_changed)
        self.viewer.document_modified.connect(self._on_doc_modified)
        self.viewer.annotation_changed.connect(self._on_annotation_changed)
        self.viewer.status_message.connect(self._status_label.setText)
        self.sidebar.page_selected.connect(self.viewer.go_to_page)
        self.sidebar.annotation_selected.connect(
            lambda p, _xref: self.viewer.go_to_page(p))
        # Page add/delete/rotate done from the thumbnail panel must rebuild
        # the main viewer, which would otherwise keep a stale canvas list.
        self.sidebar.structure_changed.connect(self._on_sidebar_structure_changed)

    # ── Document Operations ───────────────────────────────────────────────────

    def open_file(self, path: str):
        if not os.path.exists(path):
            QMessageBox.critical(self, "Error", f"File not found:\n{path}")
            return

        # Check if password protected
        test_doc = fitz.open(path)
        needs_pw = test_doc.needs_pass
        test_doc.close()

        password = ""
        if needs_pw:
            dlg = PasswordDialog(self, f"Enter password for:\n{os.path.basename(path)}")
            if dlg.exec() != QDialog.DialogCode.Accepted:
                return
            password = dlg.password()

        self._doc = PDFDocument()
        if not self._doc.open(path, password):
            QMessageBox.critical(self, "Error",
                                  f"Could not open file:\n{path}\n\nWrong password?")
            return

        self._current_file = path
        self.setWindowTitle(f"{os.path.basename(path)} — PDF Editor")
        self._update_recent(path)
        self._page_spin.setMaximum(self._doc.page_count)
        self._page_label.setText(f" / {self._doc.page_count}")
        self.viewer.load_document(self._doc)
        self.sidebar.load_document(self._doc)
        self._update_undo_redo()
        self._status_label.setText(f"Opened: {path}")
        self._modified_label.setText("")

    def file_new(self):
        if not self._confirm_close():
            return
        self._doc = PDFDocument()
        self._doc.new()
        self._current_file = None
        self.setWindowTitle("Untitled — PDF Editor")
        self._page_spin.setMaximum(1)
        self._page_label.setText(" / 1")
        self.viewer.load_document(self._doc)
        self.sidebar.load_document(self._doc)

    def file_open(self):
        if not self._confirm_close():
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "Open PDF", self._settings.get("last_dir", ""),
            "PDF files (*.pdf);;All files (*.*)")
        if path:
            self._settings["last_dir"] = os.path.dirname(path)
            self.open_file(path)

    def file_save(self):
        if not self._doc.doc:
            return
        if not self._current_file:
            self.file_save_as()
            return
        if self._doc.save(self._current_file):
            self._modified_label.setText("")
            self._status_label.setText(f"Saved: {self._current_file}")
        else:
            QMessageBox.critical(self, "Save Error",
                                  "Could not save the file.")

    def file_save_as(self):
        if not self._doc.doc:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Save As", self._current_file or "",
            "PDF files (*.pdf)")
        if path:
            if not path.lower().endswith(".pdf"):
                path += ".pdf"
            if self._doc.save(path):
                self._current_file = path
                self.setWindowTitle(
                    f"{os.path.basename(path)} — PDF Editor")
                self._update_recent(path)
                self._modified_label.setText("")
                self._status_label.setText(f"Saved: {path}")
            else:
                QMessageBox.critical(self, "Save Error",
                                      "Could not save the file.")

    def file_save_copy(self):
        if not self._doc.doc:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Save a Copy", "", "PDF files (*.pdf)")
        if path:
            if not path.lower().endswith(".pdf"):
                path += ".pdf"
            self._doc.save(path)

    def file_close(self):
        if not self._confirm_close():
            return
        self._doc.close()
        self._current_file = None
        self.setWindowTitle("PDF Editor")
        self.viewer.load_document(PDFDocument())
        self.sidebar.load_document(PDFDocument())
        self._page_spin.setMaximum(1)
        self._page_label.setText(" / 0")

    def file_print(self):
        if not self._doc.doc:
            return
        dlg = PrintDialog(self._doc.page_count, self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        params = dlg.get_params(self.viewer.current_page)

        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        pdlg = QPrintDialog(printer, self)
        if pdlg.exec() != QDialog.DialogCode.Accepted:
            return

        pages = params["pages"] if params["pages"] is not None else \
            list(range(self._doc.page_count))

        painter = QPainter(printer)
        for i, page_num in enumerate(pages):
            if i > 0:
                printer.newPage()
            data = self._doc.render_page(page_num, zoom=2.0)
            if data:
                img = QImage.fromData(data)
                pix = QPixmap.fromImage(img)
                rect = painter.viewport()
                scaled = pix.scaled(rect.size(),
                                     Qt.AspectRatioMode.KeepAspectRatio,
                                     Qt.TransformationMode.SmoothTransformation)
                x = (rect.width() - scaled.width()) // 2
                y = (rect.height() - scaled.height()) // 2
                painter.drawPixmap(x, y, scaled)
        painter.end()

    # ── Edit Operations ───────────────────────────────────────────────────────

    def edit_undo(self):
        if self._doc.undo():
            self._sync_structural()

    def edit_redo(self):
        if self._doc.redo():
            self._sync_structural()

    def _sync_structural(self):
        """Rebuild viewer + sidebar after a change that may have altered the
        page count or page geometry (undo/redo, rotate, crop, structural
        edits). A plain refresh_all is unsafe because the canvas list or page
        dimensions may no longer match the document."""
        self.viewer.reload()
        self.sidebar.load_document(self._doc)
        n = self._doc.page_count
        self._page_spin.setMaximum(max(1, n))
        self._page_label.setText(f" / {n}")
        self._update_undo_redo()

    def _on_sidebar_structure_changed(self):
        """The sidebar already refreshed its own thumbnails; here we only need
        to rebuild the main viewer and resync the page counters."""
        self.viewer.reload()
        n = self._doc.page_count
        self._page_spin.setMaximum(max(1, n))
        self._page_label.setText(f" / {n}")
        self._on_doc_modified()

    def edit_copy_text(self):
        text = self._doc.get_text(self.viewer.current_page)
        QApplication.clipboard().setText(text)
        self._status_label.setText(
            f"Copied {len(text)} characters to clipboard")

    def edit_select_all(self):
        self.edit_copy_text()

    # ── Find ──────────────────────────────────────────────────────────────────

    def show_find(self):
        if not self._find_dialog:
            self._find_dialog = FindDialog(self)
            self._find_dialog.find_requested.connect(self._on_find_requested)
        self._find_dialog.show()
        self._find_dialog.find_edit.setFocus()
        self._find_toolbar.setVisible(True)

    def _on_find_requested(self, text: str, case: bool, whole: bool):
        if text.startswith("__prev__"):
            text = text[8:]
            n = self.viewer.search(text, case)
            self.viewer.search_prev()
            return
        n = self.viewer.search(text, case)
        if self._find_dialog:
            self._find_dialog.set_result_count(n)
        if n > 0:
            self.viewer.search_next()
        self._find_result_label.setText(
            f"{n} found" if n >= 0 else "")

    def _quick_search(self, text: str):
        if not text:
            self.viewer.clear_search()
            self._find_result_label.setText("")
            return
        n = self.viewer.search(text)
        self._find_result_label.setText(f"{n} found")
        if n > 0:
            self.viewer.search_next()

    def _quick_search_next(self):
        text = self._find_toolbar_edit.text()
        if not text:
            return
        n = self.viewer.search(text)
        self.viewer.search_next()

    def _quick_search_prev(self):
        text = self._find_toolbar_edit.text()
        if not text:
            return
        self.viewer.search_prev()

    # ── Page operations ───────────────────────────────────────────────────────

    def page_insert(self):
        if not self._doc.doc:
            return
        cur = self.viewer.current_page
        w, h = self._doc.get_page_size(cur)
        dlg = InsertPageDialog(cur, self._doc.page_count, self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        params = dlg.get_params(w, h)
        self._doc.insert_blank_page(params["at"], params["width"], params["height"])
        self._rebuild_after_page_change()

    def page_delete(self):
        if not self._doc.doc:
            return
        cur = self.viewer.current_page
        reply = QMessageBox.question(
            self, "Delete Page",
            f"Delete page {cur + 1}?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if reply == QMessageBox.StandardButton.Yes:
            if self._doc.delete_page(cur):
                self._rebuild_after_page_change()
            else:
                QMessageBox.warning(self, "Cannot Delete",
                                     "Document must have at least one page.")

    def page_extract(self):
        if not self._doc.doc:
            return
        pages_str, ok = QInputDialog.getText(
            self, "Extract Pages",
            f"Pages to extract (e.g. 1,3,5-10, max {self._doc.page_count}):")
        if not ok or not pages_str:
            return
        from ui.dialogs import _parse_page_range
        pages = _parse_page_range(pages_str, self._doc.page_count)
        if not pages:
            QMessageBox.warning(self, "Invalid", "No valid pages specified.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Extract Pages To", "", "PDF files (*.pdf)")
        if path:
            if self._doc.extract_pages_to_file(pages, path):
                QMessageBox.information(
                    self, "Done",
                    f"Extracted {len(pages)} pages to:\n{path}")

    def _rebuild_after_page_change(self):
        self.viewer.load_document(self._doc)
        self.sidebar.load_document(self._doc)
        n = self._doc.page_count
        self._page_spin.setMaximum(n)
        self._page_label.setText(f" / {n}")
        self._on_doc_modified()

    # ── Document operations ───────────────────────────────────────────────────

    def doc_merge(self):
        if not self._doc.doc:
            QMessageBox.information(self, "Merge PDFs",
                                     "Please open a PDF first to merge into.")
            return
        dlg = MergeDialog(self._current_file, self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        files = dlg.get_files()
        out = dlg.get_output_path()
        # Files to merge = all except current (current is base)
        others = [f for f in files if f != self._current_file]
        if not others:
            QMessageBox.warning(self, "Merge", "No additional files selected.")
            return
        if self._doc.merge_from_paths(others):
            if out:
                self._doc.save(out)
                self.open_file(out)
            else:
                self._rebuild_after_page_change()
            QMessageBox.information(self, "Done",
                                     f"Merged {len(others)} file(s).")

    def doc_split(self):
        if not self._doc.doc:
            return
        dlg = SplitDialog(self._doc.page_count, self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        plan = dlg.get_split_plan()
        if not plan:
            QMessageBox.warning(self, "Split", "No ranges specified.")
            return
        for start, end, out_path in plan:
            if not out_path:
                continue
            self._doc.split_to_files([(start, end)], [out_path])
        QMessageBox.information(
            self, "Done", f"Split into {len(plan)} file(s).")

    def doc_watermark(self):
        if not self._doc.doc:
            return
        dlg = WatermarkDialog(self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        params = dlg.get_params()
        pages = None
        if not params["all_pages"] and params["custom_pages"]:
            from ui.dialogs import _parse_page_range
            pages = _parse_page_range(params["custom_pages"],
                                       self._doc.page_count)
        self._doc.add_watermark(
            params["text"], pages=pages,
            opacity=params["opacity"],
            font_size=params["font_size"],
            color=params["color"],
            rotation=params["rotation"])
        self.viewer.refresh_all()

    def doc_header_footer(self):
        if not self._doc.doc:
            return
        dlg = HeaderFooterDialog(self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        params = dlg.get_params()
        pages = None
        if not params["all_pages"] and params["custom_pages"]:
            from ui.dialogs import _parse_page_range
            pages = _parse_page_range(params["custom_pages"],
                                       self._doc.page_count)
        self._doc.add_header_footer(
            header=params["header"], footer=params["footer"],
            pages=pages, font_size=params["font_size"],
            margin=params["margin"])
        self.viewer.refresh_all()

    def doc_flatten_forms(self):
        if not self._doc.doc:
            return
        reply = QMessageBox.question(
            self, "Flatten Forms",
            "Flatten all form fields? This makes them non-editable.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if reply == QMessageBox.StandardButton.Yes:
            self._doc.flatten_forms()
            self.viewer.refresh_all()

    def doc_export_images(self):
        if not self._doc.doc:
            return
        dlg = ExportDialog(self._doc.page_count, self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        params = dlg.get_params(self.viewer.current_page)
        out_dir = params["output_dir"]
        if not out_dir:
            QMessageBox.warning(self, "Export", "Please specify an output folder.")
            return
        zoom = params["dpi"] / 72.0
        ok = self._doc.export_pages_as_images(
            out_dir, fmt=params["format"], zoom=zoom,
            pages=params["pages"])
        if ok:
            QMessageBox.information(
                self, "Export Done",
                f"Pages exported to:\n{out_dir}")

    def doc_ocr(self):
        if not self._doc.doc:
            return
        dlg = OCRDialog(self._doc.page_count, self)
        dlg.run_btn.clicked.connect(lambda: self._run_ocr(dlg))
        dlg.exec()

    def _run_ocr(self, dlg: "OCRDialog"):
        params = dlg.get_params(self.viewer.current_page)
        lang = params["language"]
        pages = params["pages"]
        dlg.result_text.setPlainText("Running OCR…")
        QApplication.processEvents()
        if pages is None:
            text = self._doc.ocr_all(lang)
        else:
            parts = []
            for p in pages:
                parts.append(f"--- Page {p+1} ---\n{self._doc.ocr_page(p, lang)}")
            text = "\n\n".join(parts)
        dlg.result_text.setPlainText(text)

    # ── View operations ───────────────────────────────────────────────────────

    def show_properties(self):
        if not self._doc.doc:
            return
        meta = self._doc.get_metadata()
        dlg = PropertiesDialog(meta, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            new_meta = dlg.get_metadata()
            self._doc.set_metadata(new_meta)

    def _rotate_current(self, angle: int):
        if not self._doc.doc:
            return
        self._doc.rotate_page(self.viewer.current_page, angle)
        # Rotation by 90/270 swaps page dimensions, so the canvas+wrapper
        # must be rebuilt, not just re-rendered.
        self._sync_structural()

    def _toggle_sidebar(self, checked: bool):
        self.sidebar.setVisible(checked)

    def _toggle_fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    # ── Tools operations ──────────────────────────────────────────────────────

    def tools_pick_stamp(self):
        dlg = StampPickerDialog(self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.viewer.stamp_index = dlg.get_index()
            self._activate_tool(Tool.STAMP)

    def tools_set_annot_color(self):
        col = QColorDialog.getColor(self.viewer.annotation_color, self,
                                     "Annotation Color")
        if col.isValid():
            self.viewer.annotation_color = col
            self._update_color_buttons()

    def tools_set_draw_color(self):
        col = QColorDialog.getColor(self.viewer.draw_color, self,
                                     "Draw Color")
        if col.isValid():
            self.viewer.draw_color = col
            self._update_color_buttons()

    def tools_set_line_width(self):
        val, ok = QInputDialog.getDouble(
            self, "Line Width", "Width (pt):",
            self.viewer.line_width, 0.5, 20.0, 1)
        if ok:
            self.viewer.line_width = val

    def tools_set_font_size(self):
        val, ok = QInputDialog.getInt(
            self, "Font Size", "Size (pt):",
            self.viewer.font_size, 6, 144)
        if ok:
            self.viewer.font_size = val

    def _update_color_buttons(self):
        dc = self.viewer.draw_color
        ac = self.viewer.annotation_color
        self._draw_color_btn.setStyleSheet(
            f"background: {dc.name()}; border: 1px solid #555;")
        self._annot_color_btn.setStyleSheet(
            f"background: {ac.name()}; border: 1px solid #555;")

    # ── Security ──────────────────────────────────────────────────────────────

    def security_set_password(self):
        if not self._doc.doc:
            return
        dlg = SecurityDialog(self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        user_pw, owner_pw = dlg.get_passwords()
        path, _ = QFileDialog.getSaveFileName(
            self, "Save Secured PDF", self._current_file or "",
            "PDF files (*.pdf)")
        if path:
            if self._doc.save(path, user_pw=user_pw, owner_pw=owner_pw):
                QMessageBox.information(
                    self, "Done", f"Secured PDF saved to:\n{path}")

    def security_remove_password(self):
        if not self._doc.doc:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Save Unprotected PDF", "", "PDF files (*.pdf)")
        if path:
            if self._doc.save(path):
                QMessageBox.information(
                    self, "Done", f"Unprotected PDF saved to:\n{path}")

    def security_signature(self):
        if not self._doc.doc:
            return
        dlg = SignatureDialog(self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        params = dlg.get_params()
        if params["type"] == "text" and params["text"]:
            # Add as a freetext annotation on current page
            cur = self.viewer.current_page
            w, h = self._doc.get_page_size(cur)
            rect = fitz.Rect(w - 200, h - 80, w - 20, h - 20)
            self._doc.add_freetext(
                cur, rect, params["text"],
                font_size=20,
                text_color=(0.0, 0.0, 0.5))
            self.viewer.refresh_page(cur)
        elif params["type"] == "image" and params["path"]:
            cur = self.viewer.current_page
            w, h = self._doc.get_page_size(cur)
            rect = fitz.Rect(w - 200, h - 80, w - 20, h - 20)
            self._doc.insert_image(cur, rect, params["path"])
            self.viewer.refresh_page(cur)

    # ── Help ─────────────────────────────────────────────────────────────────

    def help_shortcuts(self):
        shortcuts = """
Keyboard Shortcuts:

File:
  Ctrl+N       New document
  Ctrl+O       Open document
  Ctrl+S       Save
  Ctrl+Shift+S Save As
  Ctrl+P       Print
  Ctrl+Q       Quit

Edit:
  Ctrl+Z       Undo
  Ctrl+Y       Redo
  Ctrl+C       Copy page text
  Ctrl+F       Find/Replace

View:
  Ctrl++       Zoom In
  Ctrl+-       Zoom Out
  Ctrl+0       Fit Page
  Ctrl+1       Fit Width
  Alt+Left     Previous Page
  Alt+Right    Next Page
  Ctrl+Home    First Page
  Ctrl+End     Last Page
  F11          Full Screen
  Ctrl+B       Toggle Sidebar

Tools:
  V            Select
  H            Pan / Hand
  T            Insert Text
  Shift+T      Text Box
  U            Highlight
  Shift+U      Underline
  S            Sticky Note
  E            Eraser
  F            Form Fill

Mouse:
  Scroll       Navigate pages
  Ctrl+Scroll  Zoom in/out
        """
        dlg = QDialog(self)
        dlg.setWindowTitle("Keyboard Shortcuts")
        dlg.setMinimumSize(350, 450)
        layout = QVBoxLayout(dlg)
        text = QPlainTextEdit(shortcuts)
        text.setReadOnly(True)
        layout.addWidget(text)
        ok = QPushButton("Close")
        ok.clicked.connect(dlg.accept)
        layout.addWidget(ok, 0, Qt.AlignmentFlag.AlignRight)
        dlg.exec()

    def help_about(self):
        QMessageBox.about(
            self, "About PDF Editor",
            "<h2>PDF Editor</h2>"
            "<p>A fully featured PDF editor for Linux.</p>"
            "<p>Built with Python, PyQt6, and PyMuPDF.</p>"
            "<p>Features: view, annotate, edit, merge, split, OCR, forms, "
            "security, watermarks, signatures, and more.</p>"
            "<p style='color:gray'>Version 1.0</p>")

    # ── Preferences ───────────────────────────────────────────────────────────

    def show_preferences(self):
        dlg = PreferencesDialog(self._settings, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            new_settings = dlg.get_settings()
            self._settings.update(new_settings)
            self._save_settings()
            self._apply_theme()

    # ── Signals / callbacks ───────────────────────────────────────────────────

    def _on_page_changed(self, n: int):
        self._page_spin.blockSignals(True)
        self._page_spin.setValue(n + 1)
        self._page_spin.blockSignals(False)
        self.sidebar.select_page(n)
        if self._doc.doc:
            w, h = self._doc.get_page_size(n)
            self._page_info_label.setText(
                f"  Page {n+1} / {self._doc.page_count}  "
                f"({w:.0f}×{h:.0f} pt)")

    def _on_zoom_changed(self, zoom: float):
        pct = f"{zoom * 100:.0f}%"
        self._zoom_label.setText(f"  {pct}  ")
        self._zoom_combo.blockSignals(True)
        self._zoom_combo.setCurrentText(pct)
        self._zoom_combo.blockSignals(False)

    def _on_zoom_combo(self, text: str):
        try:
            pct = float(text.rstrip("%")) / 100.0
            self.viewer.set_zoom(pct)
        except ValueError:
            pass

    def _on_doc_modified(self):
        self._modified_label.setText(" ● Modified ")
        self._update_undo_redo()

    def _on_annotation_changed(self):
        self._on_doc_modified()
        self.sidebar.refresh_all()

    def _update_undo_redo(self):
        can_undo = self._doc.can_undo
        can_redo = self._doc.can_redo
        self._undo_action.setEnabled(can_undo)
        self._redo_action.setEnabled(can_redo)
        self._undo_tb.setEnabled(can_undo)
        self._redo_tb.setEnabled(can_redo)
        if can_undo:
            self._undo_action.setText(
                f"Undo: {self._doc.undo_description()}")
        else:
            self._undo_action.setText("Undo")
        if can_redo:
            self._redo_action.setText(
                f"Redo: {self._doc.redo_description()}")
        else:
            self._redo_action.setText("Redo")

    # ── Recent files ──────────────────────────────────────────────────────────

    def _update_recent(self, path: str):
        if path in self._recent_files:
            self._recent_files.remove(path)
        self._recent_files.insert(0, path)
        self._recent_files = self._recent_files[:RECENT_MAX]
        self._settings["recent_files"] = self._recent_files
        self._save_settings()
        self._refresh_recent_menu()

    def _refresh_recent_menu(self):
        self._recent_menu.clear()
        for path in self._recent_files:
            a = QAction(os.path.basename(path), self)
            a.setToolTip(path)
            a.triggered.connect(lambda checked, p=path: self.open_file(p))
            self._recent_menu.addAction(a)
        if not self._recent_files:
            self._recent_menu.addAction("(empty)").setEnabled(False)
        else:
            self._recent_menu.addSeparator()
            self._recent_menu.addAction(
                "Clear Recent Files",
                lambda: (self._recent_files.clear(),
                          self._refresh_recent_menu()))

    # ── Theme ─────────────────────────────────────────────────────────────────

    def _apply_theme(self):
        theme = self._settings.get("theme", "Dark")
        if theme == "Dark":
            self.setStyleSheet(DARK_THEME)
        elif theme == "Light":
            self.setStyleSheet(LIGHT_THEME)
        else:
            self.setStyleSheet("")

    # ── Settings persistence ──────────────────────────────────────────────────

    def _load_settings(self) -> Dict:
        try:
            if os.path.exists(SETTINGS_FILE):
                with open(SETTINGS_FILE) as f:
                    return json.load(f)
        except Exception:
            pass
        return {
            "restore_last": True,
            "remember_zoom": False,
            "recent_max": 10,
            "theme": "Dark",
            "recent_files": [],
        }

    def _save_settings(self):
        try:
            os.makedirs(os.path.dirname(SETTINGS_FILE), exist_ok=True)
            with open(SETTINGS_FILE, "w") as f:
                json.dump(self._settings, f, indent=2)
        except Exception:
            pass

    def _restore_window(self):
        geo = self._settings.get("window_geometry")
        if geo:
            try:
                from PyQt6.QtCore import QByteArray
                self.restoreGeometry(
                    QByteArray.fromHex(geo.encode()))
            except Exception:
                pass
        splitter = self._settings.get("splitter_sizes")
        if splitter:
            self.splitter.setSizes(splitter)

    def _save_window_state(self):
        self._settings["window_geometry"] = \
            self.saveGeometry().toHex().data().decode()
        self._settings["splitter_sizes"] = self.splitter.sizes()
        self._save_settings()

    # ── Close handling ────────────────────────────────────────────────────────

    def _confirm_close(self) -> bool:
        if not self._doc.is_modified:
            return True
        reply = QMessageBox.question(
            self, "Unsaved Changes",
            "The document has unsaved changes. Save before closing?",
            QMessageBox.StandardButton.Save |
            QMessageBox.StandardButton.Discard |
            QMessageBox.StandardButton.Cancel)
        if reply == QMessageBox.StandardButton.Save:
            self.file_save()
            return True
        elif reply == QMessageBox.StandardButton.Discard:
            return True
        return False

    def closeEvent(self, event):
        if not self._confirm_close():
            event.ignore()
            return
        self._save_window_state()
        self._doc.close()
        event.accept()

    # ── QPlainTextEdit import for shortcuts dialog ────────────────────────────


from PyQt6.QtWidgets import QPlainTextEdit  # noqa: E402


# ── Theme stylesheets ─────────────────────────────────────────────────────────

DARK_THEME = """
QMainWindow, QWidget {
    background-color: #2b2b2b;
    color: #ddd;
    font-family: 'Segoe UI', 'Ubuntu', sans-serif;
    font-size: 13px;
}
QMenuBar {
    background: #1e1e1e;
    color: #ddd;
    padding: 2px;
}
QMenuBar::item:selected { background: #3c3c3c; }
QMenu {
    background: #2b2b2b;
    color: #ddd;
    border: 1px solid #555;
}
QMenu::item:selected { background: #0078d4; }
QToolBar {
    background: #1e1e1e;
    border: none;
    spacing: 2px;
    padding: 2px;
}
QToolButton {
    background: transparent;
    border: none;
    padding: 4px;
    border-radius: 3px;
    color: #ddd;
}
QToolButton:hover { background: #3c3c3c; }
QToolButton:checked { background: #0078d4; }
QStatusBar {
    background: #1e1e1e;
    color: #aaa;
    border-top: 1px solid #555;
}
QStatusBar::item { border: none; }
QSplitter::handle { background: #444; }
QScrollBar:vertical {
    background: #1e1e1e;
    width: 12px;
    border-radius: 6px;
}
QScrollBar::handle:vertical {
    background: #555;
    border-radius: 6px;
    min-height: 20px;
}
QScrollBar::handle:vertical:hover { background: #777; }
QScrollBar:horizontal {
    background: #1e1e1e;
    height: 12px;
}
QScrollBar::handle:horizontal {
    background: #555;
    min-width: 20px;
}
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QSpinBox, QComboBox, QLineEdit {
    background: #3c3c3c;
    border: 1px solid #555;
    color: #ddd;
    padding: 2px 4px;
    border-radius: 3px;
}
QPushButton {
    background: #3c3c3c;
    border: 1px solid #555;
    color: #ddd;
    padding: 4px 12px;
    border-radius: 3px;
}
QPushButton:hover { background: #4c4c4c; }
QPushButton:pressed { background: #0078d4; }
QTabWidget::pane { border: 1px solid #444; }
QTabBar::tab {
    background: #2b2b2b;
    color: #aaa;
    padding: 6px 14px;
    border: none;
}
QTabBar::tab:selected { background: #3c3c3c; color: #fff; }
QDialog { background: #2b2b2b; }
QGroupBox {
    color: #ddd;
    border: 1px solid #555;
    border-radius: 4px;
    margin-top: 8px;
    padding-top: 8px;
}
QGroupBox::title { subcontrol-position: top left; left: 8px; }
QCheckBox, QRadioButton { color: #ddd; }
QLabel { color: #ddd; }
QTreeWidget, QListWidget {
    background: #2b2b2b;
    color: #ddd;
    border: 1px solid #444;
}
QHeaderView::section {
    background: #1e1e1e;
    color: #ccc;
    border: none;
    padding: 4px;
}
QTextEdit, QPlainTextEdit {
    background: #1e1e1e;
    color: #ddd;
    border: 1px solid #444;
}
QMessageBox { background: #2b2b2b; color: #ddd; }
QDialogButtonBox QPushButton { min-width: 80px; }
"""

LIGHT_THEME = """
QMainWindow, QWidget { background: #f5f5f5; color: #222; }
QMenuBar { background: #e0e0e0; }
QMenuBar::item:selected { background: #c0d8f0; }
QMenu { background: #fff; border: 1px solid #ccc; }
QMenu::item:selected { background: #0078d4; color: #fff; }
QToolBar { background: #e8e8e8; border-bottom: 1px solid #ccc; }
QStatusBar { background: #e0e0e0; }
QScrollBar:vertical { background: #e0e0e0; width: 12px; }
QScrollBar::handle:vertical { background: #aaa; border-radius: 6px; }
QSplitter::handle { background: #ccc; }
"""
