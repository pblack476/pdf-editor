"""
Sidebar: thumbnails panel + bookmarks panel + annotations panel.
"""
from typing import Optional, List

from PyQt6.QtWidgets import (
    QWidget, QTabWidget, QVBoxLayout, QHBoxLayout,
    QListWidget, QListWidgetItem, QTreeWidget, QTreeWidgetItem,
    QLabel, QScrollArea, QSizePolicy, QFrame, QPushButton,
    QLineEdit, QToolBar, QToolButton, QMenu, QMessageBox,
    QInputDialog, QAbstractItemView,
)
from PyQt6.QtCore import Qt, QSize, pyqtSignal, QTimer
from PyQt6.QtGui import QPixmap, QImage, QIcon, QColor, QFont

from core.document import PDFDocument


class ThumbnailWidget(QListWidget):
    """Scrollable thumbnail list."""
    page_selected = pyqtSignal(int)
    structure_changed = pyqtSignal()   # pages inserted/deleted/rotated

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setViewMode(QListWidget.ViewMode.IconMode)
        self.setIconSize(QSize(120, 160))
        self.setGridSize(QSize(140, 185))
        self.setMovement(QListWidget.Movement.Static)
        self.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setSpacing(5)
        self.setStyleSheet("""
            QListWidget {
                background: #353535;
                border: none;
                color: #ddd;
            }
            QListWidget::item:selected {
                background: #0078d4;
                border-radius: 4px;
            }
            QListWidget::item:hover {
                background: #505050;
                border-radius: 4px;
            }
        """)
        self.currentRowChanged.connect(self.page_selected)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_menu)
        self._doc: Optional[PDFDocument] = None

    def load_document(self, doc: PDFDocument):
        self._doc = doc
        self.clear()
        for i in range(doc.page_count):
            item = QListWidgetItem(f"  {i + 1}")
            item.setSizeHint(QSize(140, 185))
            # Placeholder while loading
            placeholder = QPixmap(120, 160)
            placeholder.fill(QColor("#555"))
            item.setIcon(QIcon(placeholder))
            self.addItem(item)
        # Load thumbnails lazily
        QTimer.singleShot(0, self._load_thumbnails)

    def _load_thumbnails(self):
        if not self._doc or not self._doc.doc:
            return
        for i in range(self._doc.page_count):
            data = self._doc.get_thumbnail(i, 120)
            if data:
                img = QImage.fromData(data)
                pix = QPixmap.fromImage(img)
                if i < self.count():
                    self.item(i).setIcon(QIcon(pix))

    def refresh_page(self, n: int):
        if not self._doc or not self._doc.doc:
            return
        data = self._doc.get_thumbnail(n, 120)
        if data and n < self.count():
            img = QImage.fromData(data)
            pix = QPixmap.fromImage(img)
            self.item(n).setIcon(QIcon(pix))

    def select_page(self, n: int):
        self.blockSignals(True)
        self.setCurrentRow(n)
        self.blockSignals(False)

    def _show_menu(self, pos):
        if not self._doc:
            return
        menu = QMenu(self)
        sel = [self.row(i) for i in self.selectedItems()]
        menu.addAction("Insert Page Before",
                       lambda: self._insert_before(sel[0] if sel else 0))
        menu.addAction("Insert Page After",
                       lambda: self._insert_after(sel[-1] if sel else 0))
        menu.addSeparator()
        menu.addAction("Delete Selected Pages",
                       lambda: self._delete_pages(sel))
        menu.addSeparator()
        menu.addAction("Rotate 90° CW",
                       lambda: self._rotate_pages(sel, 90))
        menu.addAction("Rotate 90° CCW",
                       lambda: self._rotate_pages(sel, -90))
        menu.addAction("Rotate 180°",
                       lambda: self._rotate_pages(sel, 180))
        menu.addSeparator()
        menu.addAction("Extract Pages...",
                       lambda: self._extract_pages(sel))
        menu.exec(self.mapToGlobal(pos))

    def _insert_before(self, n: int):
        if self._doc:
            self._doc.insert_blank_page(at=n)
            self.load_document(self._doc)
            self.structure_changed.emit()

    def _insert_after(self, n: int):
        if self._doc:
            self._doc.insert_blank_page(at=n + 1)
            self.load_document(self._doc)
            self.structure_changed.emit()

    def _delete_pages(self, pages: List[int]):
        if not self._doc or not pages:
            return
        if self._doc.page_count - len(pages) < 1:
            QMessageBox.warning(self, "Cannot Delete",
                                "Document must have at least one page.")
            return
        self._doc.delete_pages(pages)
        self.load_document(self._doc)
        self.structure_changed.emit()

    def _rotate_pages(self, pages: List[int], angle: int):
        if not self._doc:
            return
        for p in pages:
            self._doc.rotate_page(p, angle)
        self._load_thumbnails()
        self.structure_changed.emit()

    def _extract_pages(self, pages: List[int]):
        if not self._doc or not pages:
            return
        from PyQt6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getSaveFileName(
            self, "Extract Pages", "", "PDF files (*.pdf)")
        if path:
            ok = self._doc.extract_pages_to_file(pages, path)
            if ok:
                QMessageBox.information(self, "Done",
                                        f"Extracted {len(pages)} page(s).")


class BookmarksWidget(QTreeWidget):
    """Outline / bookmarks tree view."""
    page_requested = pyqtSignal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setHeaderHidden(True)
        self.setAnimated(True)
        self.setStyleSheet("""
            QTreeWidget {
                background: #353535;
                border: none;
                color: #ddd;
                font-size: 13px;
            }
            QTreeWidget::item:selected { background: #0078d4; }
            QTreeWidget::item:hover { background: #505050; }
        """)
        self.itemClicked.connect(self._on_click)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_menu)
        self._doc: Optional[PDFDocument] = None

    def load_document(self, doc: PDFDocument):
        self._doc = doc
        self._reload()

    def _reload(self):
        self.clear()
        if not self._doc:
            return
        outline = self._doc.get_outline()
        stack = [self.invisibleRootItem()]
        prev_level = 0
        for item_data in outline:
            level = item_data["level"]
            tw_item = QTreeWidgetItem([item_data["title"]])
            tw_item.setData(0, Qt.ItemDataRole.UserRole, item_data["page"])
            tw_item.setToolTip(0, f"Page {item_data['page'] + 1}")
            if level <= prev_level:
                for _ in range(prev_level - level + 1):
                    if len(stack) > 1:
                        stack.pop()
            stack[-1].addChild(tw_item)
            stack.append(tw_item)
            prev_level = level
        self.expandAll()

    def _on_click(self, item: QTreeWidgetItem, col: int):
        page = item.data(0, Qt.ItemDataRole.UserRole)
        if page is not None:
            self.page_requested.emit(page)

    def _show_menu(self, pos):
        if not self._doc:
            return
        menu = QMenu(self)
        menu.addAction("Add Bookmark", self._add_bookmark)
        item = self.itemAt(pos)
        if item:
            menu.addAction("Rename Bookmark",
                           lambda: self._rename_bookmark(item))
            menu.addAction("Delete Bookmark",
                           lambda: self._delete_bookmark(item))
        menu.exec(self.mapToGlobal(pos))

    def _add_bookmark(self):
        title, ok = QInputDialog.getText(
            self, "Add Bookmark", "Bookmark title:")
        if ok and title and self._doc:
            # Get current page from parent
            # We emit a request to parent to get the page
            toc = self._doc.get_outline()
            # We don't know current page here — use first page as placeholder
            toc.append((1, title, 1))
            self._doc.set_outline(
                [[t["level"], t["title"], t["page"] + 1]
                 for t in toc])
            self._reload()

    def _rename_bookmark(self, item: QTreeWidgetItem):
        old = item.text(0)
        new, ok = QInputDialog.getText(
            self, "Rename Bookmark", "New title:", text=old)
        if ok and new and self._doc:
            toc = self._doc.get_outline()
            for t in toc:
                if t["title"] == old:
                    t["title"] = new
            self._doc.set_outline(
                [[t["level"], t["title"], t["page"] + 1] for t in toc])
            self._reload()

    def _delete_bookmark(self, item: QTreeWidgetItem):
        title = item.text(0)
        if self._doc:
            toc = self._doc.get_outline()
            toc = [t for t in toc if t["title"] != title]
            self._doc.set_outline(
                [[t["level"], t["title"], t["page"] + 1] for t in toc])
            self._reload()


class AnnotationsPanel(QWidget):
    """List of all annotations in the document."""
    annotation_selected = pyqtSignal(int, int)  # page, xref

    ANNOT_TYPE_ICONS = {
        "Highlight": "🟡", "Underline": "🔵",
        "StrikeOut": "🔴", "Text": "📌", "FreeText": "📝",
        "Square": "🟥", "Circle": "⭕", "Line": "📏",
        "Ink": "✏️", "Stamp": "🏷️",
    }

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        toolbar = QWidget()
        tb_layout = QHBoxLayout(toolbar)
        tb_layout.setContentsMargins(4, 4, 4, 4)
        refresh_btn = QPushButton("↻ Refresh")
        refresh_btn.clicked.connect(self._reload)
        tb_layout.addWidget(refresh_btn)
        tb_layout.addStretch()
        layout.addWidget(toolbar)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Type", "Page", "Content"])
        self.tree.setColumnWidth(0, 100)
        self.tree.setColumnWidth(1, 50)
        self.tree.setStyleSheet("""
            QTreeWidget {
                background: #353535;
                border: none;
                color: #ddd;
                font-size: 12px;
            }
            QHeaderView::section {
                background: #2a2a2a;
                color: #ccc;
                border: none;
                padding: 4px;
            }
            QTreeWidget::item:selected { background: #0078d4; }
        """)
        self.tree.itemClicked.connect(self._on_click)
        layout.addWidget(self.tree)

        self._doc: Optional[PDFDocument] = None

    def load_document(self, doc: PDFDocument):
        self._doc = doc
        self._reload()

    def _reload(self):
        self.tree.clear()
        if not self._doc:
            return
        for p in range(self._doc.page_count):
            annots = self._doc.get_annotations(p)
            for a in annots:
                icon = self.ANNOT_TYPE_ICONS.get(a["type_name"], "•")
                item = QTreeWidgetItem([
                    f"{icon} {a['type_name']}",
                    str(p + 1),
                    a["content"][:50] if a["content"] else "",
                ])
                item.setData(0, Qt.ItemDataRole.UserRole,
                             {"page": p, "xref": a["xref"]})
                self.tree.addTopLevelItem(item)

    def _on_click(self, item: QTreeWidgetItem, _col):
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if data:
            self.annotation_selected.emit(data["page"], data["xref"])


class Sidebar(QWidget):
    """Left sidebar with tabbed panels."""
    page_selected = pyqtSignal(int)
    annotation_selected = pyqtSignal(int, int)
    structure_changed = pyqtSignal()   # page count/order changed via sidebar

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumWidth(180)
        self.setMaximumWidth(320)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.tabs = QTabWidget()
        self.tabs.setTabPosition(QTabWidget.TabPosition.South)
        self.tabs.setStyleSheet("""
            QTabWidget::pane {
                border: none;
                background: #353535;
            }
            QTabBar::tab {
                background: #2a2a2a;
                color: #aaa;
                padding: 6px 12px;
                border: none;
            }
            QTabBar::tab:selected {
                background: #353535;
                color: #fff;
            }
        """)

        self.thumbnails = ThumbnailWidget()
        self.bookmarks = BookmarksWidget()
        self.annotations_panel = AnnotationsPanel()

        self.tabs.addTab(self.thumbnails, "Pages")
        self.tabs.addTab(self.bookmarks, "Bookmarks")
        self.tabs.addTab(self.annotations_panel, "Annotations")

        layout.addWidget(self.tabs)

        self.thumbnails.page_selected.connect(self.page_selected)
        self.thumbnails.structure_changed.connect(self.structure_changed)
        self.bookmarks.page_requested.connect(self.page_selected)
        self.annotations_panel.annotation_selected.connect(
            self.annotation_selected)

    def load_document(self, doc: PDFDocument):
        self.thumbnails.load_document(doc)
        self.bookmarks.load_document(doc)
        self.annotations_panel.load_document(doc)

    def refresh_page(self, n: int):
        self.thumbnails.refresh_page(n)

    def refresh_all(self):
        if hasattr(self.thumbnails, "_doc") and self.thumbnails._doc:
            self.thumbnails._load_thumbnails()
        if hasattr(self.bookmarks, "_doc") and self.bookmarks._doc:
            self.bookmarks._reload()
        if hasattr(self.annotations_panel, "_doc") and self.annotations_panel._doc:
            self.annotations_panel._reload()

    def select_page(self, n: int):
        self.thumbnails.select_page(n)
