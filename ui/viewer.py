"""
PDF viewer canvas with tool system and annotation overlay.
"""
import math
from enum import Enum, auto
from typing import Optional, List, Tuple, Dict

import fitz
from PyQt6.QtWidgets import (
    QWidget, QScrollArea, QVBoxLayout, QLabel, QSizePolicy,
    QApplication, QInputDialog, QColorDialog, QMessageBox,
    QRubberBand,
)
from PyQt6.QtCore import (
    Qt, QPoint, QPointF, QRect, QRectF, QSize, QSizeF,
    pyqtSignal, QTimer,
)
from PyQt6.QtGui import (
    QPixmap, QPainter, QColor, QPen, QBrush, QCursor, QImage,
    QFont, QFontMetrics, QPainterPath, QTransform,
)

from core.document import PDFDocument


class Tool(Enum):
    SELECT = auto()
    PAN = auto()
    ZOOM_IN = auto()
    ZOOM_OUT = auto()
    TEXT_INSERT = auto()
    TEXT_BOX = auto()
    HIGHLIGHT = auto()
    UNDERLINE = auto()
    STRIKETHROUGH = auto()
    STICKY_NOTE = auto()
    RECTANGLE = auto()
    CIRCLE = auto()
    LINE = auto()
    ARROW = auto()
    FREEHAND = auto()
    ERASER = auto()
    STAMP = auto()
    REDACT = auto()
    CROP = auto()
    FORM_FILL = auto()
    IMAGE_INSERT = auto()


TOOL_CURSORS: Dict[Tool, Qt.CursorShape] = {
    Tool.SELECT: Qt.CursorShape.ArrowCursor,
    Tool.PAN: Qt.CursorShape.OpenHandCursor,
    Tool.ZOOM_IN: Qt.CursorShape.CrossCursor,
    Tool.ZOOM_OUT: Qt.CursorShape.CrossCursor,
    Tool.TEXT_INSERT: Qt.CursorShape.IBeamCursor,
    Tool.TEXT_BOX: Qt.CursorShape.CrossCursor,
    Tool.HIGHLIGHT: Qt.CursorShape.IBeamCursor,
    Tool.UNDERLINE: Qt.CursorShape.IBeamCursor,
    Tool.STRIKETHROUGH: Qt.CursorShape.IBeamCursor,
    Tool.STICKY_NOTE: Qt.CursorShape.PointingHandCursor,
    Tool.RECTANGLE: Qt.CursorShape.CrossCursor,
    Tool.CIRCLE: Qt.CursorShape.CrossCursor,
    Tool.LINE: Qt.CursorShape.CrossCursor,
    Tool.ARROW: Qt.CursorShape.CrossCursor,
    Tool.FREEHAND: Qt.CursorShape.CrossCursor,
    Tool.ERASER: Qt.CursorShape.CrossCursor,
    Tool.STAMP: Qt.CursorShape.PointingHandCursor,
    Tool.REDACT: Qt.CursorShape.CrossCursor,
    Tool.CROP: Qt.CursorShape.CrossCursor,
    Tool.FORM_FILL: Qt.CursorShape.IBeamCursor,
    Tool.IMAGE_INSERT: Qt.CursorShape.CrossCursor,
}


class PageCanvas(QLabel):
    """Widget that renders one PDF page and handles tool interaction."""

    annotation_added = pyqtSignal(int)    # page_num
    annotation_deleted = pyqtSignal(int)
    text_selected = pyqtSignal(str)
    page_clicked = pyqtSignal(int)

    STAMP_NAMES = [
        "Approved", "As Is", "Confidential", "Departmental",
        "Draft", "Experimental", "Expired", "Final",
        "For Comment", "For Public Release", "Not Approved",
        "Not For Public Release", "Sold", "Top Secret",
    ]

    def __init__(self, doc: PDFDocument, page_num: int,
                 viewer: "PDFViewer", parent=None):
        super().__init__(parent)
        self.doc = doc
        self.page_num = page_num
        self.viewer = viewer
        self._pixmap: Optional[QPixmap] = None
        self._base_pixmap: Optional[QPixmap] = None  # clean page without overlays
        self._highlight_rects: List[QRectF] = []  # search highlights
        self._selected_annot_xref: Optional[int] = None

        # drawing state
        self._drag_start: Optional[QPointF] = None
        self._drag_current: Optional[QPointF] = None
        self._ink_path: List[List[Tuple]] = []
        self._current_stroke: List[Tuple] = []
        self._text_cursor_pos: Optional[QPointF] = None
        self._rubber_band: Optional[QRubberBand] = None

        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)

    def set_pixmap(self, pixmap: QPixmap):
        self._pixmap = pixmap
        self._base_pixmap = pixmap
        self.setFixedSize(pixmap.size())
        self.setPixmap(pixmap)  # QLabel native display
        self.update()

    def set_search_highlights(self, rects: List[QRectF]):
        self._highlight_rects = rects
        self.update()

    # ── Coordinate mapping ────────────────────────────────────────────────────

    def widget_to_pdf(self, pos: QPointF) -> fitz.Point:
        """Map widget pixel position to PDF-space coordinates."""
        zoom = self.viewer.zoom
        pw, ph = self.doc.get_page_size(self.page_num)
        x = pos.x() / zoom
        y = pos.y() / zoom
        return fitz.Point(x, y)

    def pdf_rect_to_widget(self, r) -> QRectF:
        zoom = self.viewer.zoom
        return QRectF(r.x0 * zoom, r.y0 * zoom,
                      r.width * zoom, r.height * zoom)

    def widget_rect_to_pdf(self, r: QRectF) -> fitz.Rect:
        zoom = self.viewer.zoom
        return fitz.Rect(r.left() / zoom, r.top() / zoom,
                         r.right() / zoom, r.bottom() / zoom)

    # ── Paint (QLabel draws the page; we draw overlays on top) ───────────────

    def paintEvent(self, event):
        # QLabel renders the pixmap natively
        super().paintEvent(event)

        if not self._pixmap:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Search highlights
        if self._highlight_rects:
            painter.save()
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(255, 165, 0, 100))
            for r in self._highlight_rects:
                painter.drawRect(r)
            painter.restore()

        # Draw rubber band for drag tools
        tool = self.viewer.current_tool
        if self._drag_start and self._drag_current:
            painter.save()
            col = self.viewer.draw_color
            pen = QPen(col, 1.5, Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            if tool in (Tool.RECTANGLE, Tool.CIRCLE, Tool.REDACT,
                        Tool.CROP, Tool.TEXT_BOX, Tool.IMAGE_INSERT,
                        Tool.HIGHLIGHT, Tool.UNDERLINE, Tool.STRIKETHROUGH):
                rect = QRectF(self._drag_start, self._drag_current).normalized()
                painter.drawRect(rect)
            elif tool in (Tool.LINE, Tool.ARROW):
                painter.drawLine(self._drag_start, self._drag_current)
            painter.restore()

        # Live freehand strokes
        if tool == Tool.FREEHAND and self._current_stroke:
            painter.save()
            col = self.viewer.draw_color
            pen = QPen(col, self.viewer.line_width, Qt.PenStyle.SolidLine,
                       Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            pts = [QPointF(*p) for p in self._current_stroke]
            for i in range(1, len(pts)):
                painter.drawLine(pts[i - 1], pts[i])
            painter.restore()

        # Selected annotation highlight
        if self._selected_annot_xref is not None:
            annots = self.doc.get_annotations(self.page_num)
            for a in annots:
                if a["xref"] == self._selected_annot_xref:
                    r = QRectF(*[v * self.viewer.zoom for v in [
                        a["rect"][0], a["rect"][1],
                        a["rect"][2] - a["rect"][0],
                        a["rect"][3] - a["rect"][1]]])
                    painter.save()
                    pen = QPen(QColor(0, 120, 255), 2,
                               Qt.PenStyle.SolidLine)
                    painter.setPen(pen)
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.drawRect(r)
                    painter.restore()

        painter.end()

    # ── Mouse events ──────────────────────────────────────────────────────────

    def mousePressEvent(self, event):
        if not self.doc.doc:
            return
        pos = event.position()
        tool = self.viewer.current_tool

        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_start = pos

            if tool == Tool.PAN:
                self.viewer.scroll_start = event.globalPosition().toPoint()
                self.setCursor(Qt.CursorShape.ClosedHandCursor)

            elif tool == Tool.FREEHAND:
                self._current_stroke = [(pos.x(), pos.y())]

            elif tool == Tool.TEXT_INSERT:
                p = self.widget_to_pdf(pos)
                text, ok = QInputDialog.getText(
                    self, "Insert Text", "Text:")
                if ok and text:
                    self.doc.insert_text(self.page_num, p, text,
                                         font_size=self.viewer.font_size)
                    self.viewer.refresh_page(self.page_num)
                    self.annotation_added.emit(self.page_num)

            elif tool == Tool.STICKY_NOTE:
                p = self.widget_to_pdf(pos)
                text, ok = QInputDialog.getMultiLineText(
                    self, "Add Note", "Note text:")
                if ok and text:
                    self.doc.add_sticky_note(
                        self.page_num, p, text,
                        color=self._qt_to_fitz(self.viewer.annotation_color))
                    self.viewer.refresh_page(self.page_num)
                    self.annotation_added.emit(self.page_num)

            elif tool == Tool.STAMP:
                p = self.widget_to_pdf(pos)
                stamp_rect = fitz.Rect(p.x, p.y, p.x + 120, p.y + 50)
                self.doc.add_stamp_annot(
                    self.page_num, stamp_rect, self.viewer.stamp_index)
                self.viewer.refresh_page(self.page_num)
                self.annotation_added.emit(self.page_num)

            elif tool == Tool.SELECT:
                self._check_annot_click(pos)

            elif tool == Tool.ERASER:
                self._erase_annot_at(pos)

            elif tool in (Tool.ZOOM_IN, Tool.ZOOM_OUT):
                delta = 0.25 if tool == Tool.ZOOM_IN else -0.25
                self.viewer.set_zoom(self.viewer.zoom + delta)

            elif tool == Tool.FORM_FILL:
                self._handle_form_click(pos)

        elif event.button() == Qt.MouseButton.RightButton:
            self._show_context_menu(event.position().toPoint())

    def mouseMoveEvent(self, event):
        if not self.doc.doc:
            return
        pos = event.position()
        tool = self.viewer.current_tool

        if event.buttons() & Qt.MouseButton.LeftButton:
            if tool == Tool.PAN:
                delta = event.globalPosition().toPoint() - self.viewer.scroll_start
                self.viewer.scroll_start = event.globalPosition().toPoint()
                sa = self.viewer.scroll_area
                sa.horizontalScrollBar().setValue(
                    sa.horizontalScrollBar().value() - delta.x())
                sa.verticalScrollBar().setValue(
                    sa.verticalScrollBar().value() - delta.y())

            elif tool == Tool.FREEHAND:
                self._current_stroke.append((pos.x(), pos.y()))
                self.update()

            elif self._drag_start:
                self._drag_current = pos
                self.update()

    def mouseReleaseEvent(self, event):
        if not self.doc.doc:
            return
        pos = event.position()
        tool = self.viewer.current_tool

        if event.button() == Qt.MouseButton.LeftButton:
            if tool == Tool.PAN:
                self.setCursor(Qt.CursorShape.OpenHandCursor)

            elif tool == Tool.FREEHAND:
                if len(self._current_stroke) > 1:
                    ink = [[(x / self.viewer.zoom, y / self.viewer.zoom)
                             for x, y in self._current_stroke]]
                    self.doc.add_ink_annot(
                        self.page_num, ink,
                        color=self._qt_to_fitz(self.viewer.draw_color),
                        width=self.viewer.line_width)
                    self.viewer.refresh_page(self.page_num)
                    self.annotation_added.emit(self.page_num)
                self._current_stroke = []
                self.update()

            elif self._drag_start and self._drag_current:
                self._finish_drag(self._drag_start, pos)
                self._drag_start = None
                self._drag_current = None
                self.update()
            else:
                self._drag_start = None
                self._drag_current = None

    # ── Tool finishing ────────────────────────────────────────────────────────

    def _finish_drag(self, p1: QPointF, p2: QPointF):
        tool = self.viewer.current_tool
        r = fitz.Rect(
            min(p1.x(), p2.x()) / self.viewer.zoom,
            min(p1.y(), p2.y()) / self.viewer.zoom,
            max(p1.x(), p2.x()) / self.viewer.zoom,
            max(p1.y(), p2.y()) / self.viewer.zoom,
        )
        fp1 = fitz.Point(p1.x() / self.viewer.zoom, p1.y() / self.viewer.zoom)
        fp2 = fitz.Point(p2.x() / self.viewer.zoom, p2.y() / self.viewer.zoom)
        sc = self._qt_to_fitz(self.viewer.draw_color)
        ac = self._qt_to_fitz(self.viewer.annotation_color)

        if abs(r.width) < 2 and abs(r.height) < 2:
            return  # too small

        if tool in (Tool.HIGHLIGHT, Tool.UNDERLINE, Tool.STRIKETHROUGH):
            # Get text quads from the rect
            page = self.doc.get_page(self.page_num)
            if not page:
                return
            words = page.get_text("words")
            quads = []
            for w in words:
                wr = fitz.Rect(w[:4])
                if wr.intersects(r):
                    quads.append(wr.quad)
            if not quads:
                quads = [r.quad]
            if tool == Tool.HIGHLIGHT:
                self.doc.add_highlight(self.page_num, quads,
                                       color=ac[:3])
            elif tool == Tool.UNDERLINE:
                self.doc.add_underline(self.page_num, quads, color=sc)
            elif tool == Tool.STRIKETHROUGH:
                self.doc.add_strikethrough(self.page_num, quads, color=sc)

        elif tool == Tool.RECTANGLE:
            self.doc.add_rect_annot(
                self.page_num, r, stroke=sc,
                fill=None, width=self.viewer.line_width)

        elif tool == Tool.CIRCLE:
            self.doc.add_circle_annot(
                self.page_num, r, stroke=sc,
                fill=None, width=self.viewer.line_width)

        elif tool == Tool.LINE:
            self.doc.add_line_annot(
                self.page_num, fp1, fp2, color=sc,
                width=self.viewer.line_width, arrow=False)

        elif tool == Tool.ARROW:
            self.doc.add_line_annot(
                self.page_num, fp1, fp2, color=sc,
                width=self.viewer.line_width, arrow=True)

        elif tool == Tool.TEXT_BOX:
            text, ok = QInputDialog.getMultiLineText(
                self, "Add Text Box", "Enter text:")
            if ok and text:
                self.doc.add_freetext(
                    self.page_num, r, text,
                    font_size=self.viewer.font_size,
                    text_color=(0, 0, 0))

        elif tool == Tool.REDACT:
            reply = QMessageBox.question(
                self, "Redact",
                "Permanently redact this area?\nThis cannot be undone after save.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            if reply == QMessageBox.StandardButton.Yes:
                self.doc.redact_areas(self.page_num, [r])

        elif tool == Tool.CROP:
            self.doc.crop_page(self.page_num, r)
            # Crop changes page dimensions -> canvas/wrapper must rebuild
            self.viewer.reload()
            self.annotation_added.emit(self.page_num)
            return

        elif tool == Tool.IMAGE_INSERT:
            from PyQt6.QtWidgets import QFileDialog
            path, _ = QFileDialog.getOpenFileName(
                self, "Select Image", "",
                "Images (*.png *.jpg *.jpeg *.bmp *.tiff *.gif)")
            if path:
                self.doc.insert_image(self.page_num, r, path)

        self.viewer.refresh_page(self.page_num)
        self.annotation_added.emit(self.page_num)

    # ── Annotation selection / context menu ───────────────────────────────────

    def _check_annot_click(self, pos: QPointF):
        if not self.doc.doc:
            return
        annots = self.doc.get_annotations(self.page_num)
        for a in annots:
            r = QRectF(
                a["rect"][0] * self.viewer.zoom, a["rect"][1] * self.viewer.zoom,
                (a["rect"][2] - a["rect"][0]) * self.viewer.zoom,
                (a["rect"][3] - a["rect"][1]) * self.viewer.zoom)
            if r.contains(pos):
                self._selected_annot_xref = a["xref"]
                self.update()
                return
        self._selected_annot_xref = None
        self.update()

    def _erase_annot_at(self, pos: QPointF):
        """Delete the topmost annotation under the cursor (eraser tool).
        Checks innermost (smallest) hits first so overlapping annotations
        erase predictably."""
        if not self.doc.doc:
            return
        annots = self.doc.get_annotations(self.page_num)
        hits = []
        for a in annots:
            r = QRectF(
                a["rect"][0] * self.viewer.zoom, a["rect"][1] * self.viewer.zoom,
                (a["rect"][2] - a["rect"][0]) * self.viewer.zoom,
                (a["rect"][3] - a["rect"][1]) * self.viewer.zoom)
            if r.contains(pos):
                hits.append((r.width() * r.height(), a["xref"]))
        if hits:
            hits.sort()  # smallest area first
            self._delete_annotation(hits[0][1])

    def _handle_form_click(self, pos: QPointF):
        fields = self.doc.get_form_fields(self.page_num)
        for f in fields:
            r = QRectF(
                f["rect"][0] * self.viewer.zoom, f["rect"][1] * self.viewer.zoom,
                (f["rect"][2] - f["rect"][0]) * self.viewer.zoom,
                (f["rect"][3] - f["rect"][1]) * self.viewer.zoom)
            if r.contains(pos):
                ft = f["field_type"]
                if ft in ("Text", "Tx"):
                    val, ok = QInputDialog.getText(
                        self, "Fill Field", f["name"],
                        text=str(f["value"] or ""))
                    if ok:
                        self.doc.set_field_value(
                            self.page_num, f["name"], val)
                        self.viewer.refresh_page(self.page_num)
                elif ft in ("Btn", "Button"):
                    cur = f["value"]
                    new_val = "Off" if cur == "Yes" else "Yes"
                    self.doc.set_field_value(
                        self.page_num, f["name"], new_val)
                    self.viewer.refresh_page(self.page_num)
                return

    def _show_context_menu(self, pos: QPoint):
        from PyQt6.QtWidgets import QMenu
        menu = QMenu(self)
        if self._selected_annot_xref is not None:
            xref = self._selected_annot_xref
            menu.addAction("Edit annotation",
                           lambda: self._edit_annotation(xref))
            menu.addAction("Delete annotation",
                           lambda: self._delete_annotation(xref))
            menu.addSeparator()
        menu.addAction("Select All Text",
                       lambda: QApplication.clipboard().setText(
                           self.doc.get_text(self.page_num)))
        menu.addSeparator()
        menu.addAction("Copy Page", lambda: self.viewer.copy_current_page())
        menu.addAction("Rotate Page 90° CW",
                       lambda: self._rotate(90))
        menu.addAction("Rotate Page 90° CCW",
                       lambda: self._rotate(-90))
        menu.exec(self.mapToGlobal(pos))

    def _edit_annotation(self, xref: int):
        annots = self.doc.get_annotations(self.page_num)
        for a in annots:
            if a["xref"] == xref:
                text, ok = QInputDialog.getMultiLineText(
                    self, "Edit Annotation", "Content:", a["content"])
                if ok:
                    self.doc.update_annotation_content(
                        self.page_num, xref, text)
                    self.viewer.refresh_page(self.page_num)
                return

    def _delete_annotation(self, xref: int):
        self.doc.delete_annotation(self.page_num, xref)
        self._selected_annot_xref = None
        self.viewer.refresh_page(self.page_num)
        self.annotation_deleted.emit(self.page_num)

    def _rotate(self, angle: int):
        self.doc.rotate_page(self.page_num, angle)
        # 90/270 swaps page dimensions -> rebuild rather than re-render
        self.viewer.reload()

    # ── Helpers ───────────────────────────────────────────────────────────────

    @staticmethod
    def _qt_to_fitz(col: QColor) -> Tuple:
        return (col.redF(), col.greenF(), col.blueF())

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Delete:
            if self._selected_annot_xref is not None:
                self._delete_annotation(self._selected_annot_xref)
        super().keyPressEvent(event)


# ── PDF Viewer (scrollable, multi-page) ───────────────────────────────────────

class PDFViewer(QWidget):
    """Multi-page PDF viewer with tool support."""

    page_changed = pyqtSignal(int)
    zoom_changed = pyqtSignal(float)
    document_modified = pyqtSignal()
    annotation_changed = pyqtSignal()
    status_message = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.doc = PDFDocument()
        self._canvases: List[PageCanvas] = []
        self._zoom: float = 1.0
        self._current_page: int = 0
        self._search_results: List[Dict] = []
        self._search_index: int = -1

        # Tool state
        self.current_tool: Tool = Tool.SELECT
        self.draw_color: QColor = QColor(255, 0, 0)
        self.annotation_color: QColor = QColor(255, 255, 0)
        self.line_width: float = 1.5
        self.font_size: int = 12
        self.stamp_index: int = 0
        self.scroll_start: QPoint = QPoint()

        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(False)
        self.scroll_area.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.scroll_area.setStyleSheet(
            "QScrollArea { background: #404040; border: none; }")
        self.scroll_area.verticalScrollBar().valueChanged.connect(
            self._on_scroll)

        self.container = QWidget()
        self.container.setStyleSheet("background: #404040;")
        self.container_layout = QVBoxLayout(self.container)
        self.container_layout.setContentsMargins(20, 20, 20, 20)
        self.container_layout.setSpacing(10)
        self.container_layout.setAlignment(Qt.AlignmentFlag.AlignHCenter)

        self.scroll_area.setWidget(self.container)
        layout.addWidget(self.scroll_area)

    # ── Zoom ──────────────────────────────────────────────────────────────────

    @property
    def zoom(self) -> float:
        return self._zoom

    def set_zoom(self, zoom: float):
        zoom = max(0.1, min(zoom, 10.0))
        self._zoom = zoom
        self._rebuild_pages()
        self.zoom_changed.emit(zoom)

    def zoom_in(self):
        self.set_zoom(self._zoom * 1.25)

    def zoom_out(self):
        self.set_zoom(self._zoom / 1.25)

    def zoom_fit_page(self):
        if not self.doc.doc:
            return
        w, h = self.doc.get_page_size(self._current_page)
        avail_w = self.scroll_area.viewport().width() - 40
        avail_h = self.scroll_area.viewport().height() - 40
        zoom_w = avail_w / w
        zoom_h = avail_h / h
        self.set_zoom(min(zoom_w, zoom_h))

    def zoom_fit_width(self):
        if not self.doc.doc:
            return
        w, _ = self.doc.get_page_size(self._current_page)
        avail_w = self.scroll_area.viewport().width() - 40
        self.set_zoom(avail_w / w)

    def zoom_actual_size(self):
        self.set_zoom(1.0)

    # ── Page navigation ───────────────────────────────────────────────────────

    @property
    def current_page(self) -> int:
        return self._current_page

    def go_to_page(self, n: int):
        if not self.doc.doc:
            return
        n = max(0, min(n, self.doc.page_count - 1))
        self._current_page = n
        if n < len(self._canvases):
            canvas = self._canvases[n]
            self.scroll_area.ensureWidgetVisible(canvas)
        self.page_changed.emit(n)

    def next_page(self):
        self.go_to_page(self._current_page + 1)

    def prev_page(self):
        self.go_to_page(self._current_page - 1)

    def first_page(self):
        self.go_to_page(0)

    def last_page(self):
        self.go_to_page(self.doc.page_count - 1)

    # ── Document load ─────────────────────────────────────────────────────────

    def load_document(self, doc: PDFDocument):
        self.doc = doc
        self._rebuild_pages()
        self.go_to_page(0)

    def reload(self):
        """Rebuild all page canvases from the current document, preserving
        the current page as closely as possible. Use after any structural
        change (page count, rotation, crop) where refresh_all is insufficient
        because the canvas list or page geometry changed."""
        keep = self._current_page
        self._rebuild_pages()
        if self.doc.doc:
            self.go_to_page(min(keep, self.doc.page_count - 1))

    def _rebuild_pages(self):
        # Clear old widgets. Reparent canvases off the wrappers first so
        # deleting the wrappers doesn't also try to delete live canvases,
        # then schedule the canvases themselves for deletion (avoids the
        # orphaned-widget leak of relying on Python GC alone).
        for c in self._canvases:
            c.setParent(None)
            c.deleteLater()
        self._canvases.clear()

        while self.container_layout.count():
            item = self.container_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        if not self.doc.doc:
            return

        for i in range(self.doc.page_count):
            canvas = PageCanvas(self.doc, i, self)
            canvas.annotation_added.connect(
                lambda p: self.annotation_changed.emit())
            canvas.annotation_deleted.connect(
                lambda p: self.annotation_changed.emit())

            # Render page and size canvas immediately from page dimensions
            data = self.doc.render_page(i, zoom=self._zoom)
            if data:
                img = QImage.fromData(data)
                pix = QPixmap.fromImage(img)
                if not pix.isNull():
                    canvas.set_pixmap(pix)
                    pw, ph = pix.width(), pix.height()
                else:
                    pw, ph = int(self.doc.get_page_size(i)[0] * self._zoom), \
                              int(self.doc.get_page_size(i)[1] * self._zoom)
            else:
                pw, ph = int(self.doc.get_page_size(i)[0] * self._zoom), \
                          int(self.doc.get_page_size(i)[1] * self._zoom)

            wrapper = QWidget()
            wrapper.setStyleSheet("background: #222; border-radius: 2px;")
            wrapper.setFixedSize(pw + 4, ph + 4)
            inner = QVBoxLayout(wrapper)
            inner.setContentsMargins(2, 2, 2, 2)
            inner.setSpacing(0)
            inner.addWidget(canvas)

            self.container_layout.addWidget(wrapper)
            self._canvases.append(canvas)
            self._apply_tool_cursor(canvas)

        # Manually compute total container size (adjustSize doesn't always
        # work in offscreen / pre-show contexts)
        if self._canvases:
            margins = self.container_layout.contentsMargins()
            spacing = self.container_layout.spacing()
            total_h = (margins.top() + margins.bottom() +
                       sum(c.parent().height() for c in self._canvases) +
                       spacing * (len(self._canvases) - 1))
            max_w = max(c.parent().width() for c in self._canvases)
            total_w = margins.left() + margins.right() + max_w
            self.container.setFixedSize(total_w, total_h)

    def _render_canvas(self, canvas: PageCanvas, page_num: int):
        data = self.doc.render_page(page_num, zoom=self._zoom)
        if data:
            img = QImage.fromData(data)
            pix = QPixmap.fromImage(img)
            if not pix.isNull():
                canvas.set_pixmap(pix)

    def refresh_page(self, page_num: int):
        if 0 <= page_num < len(self._canvases):
            self._render_canvas(self._canvases[page_num], page_num)
            self._canvases[page_num].update()
            self.document_modified.emit()

    def refresh_all(self):
        for i in range(len(self._canvases)):
            self._render_canvas(self._canvases[i], i)
        self.document_modified.emit()

    def copy_current_page(self):
        self.doc.copy_page(self._current_page)
        self._rebuild_pages()
        self.document_modified.emit()

    # ── Scroll detection ──────────────────────────────────────────────────────

    def _on_scroll(self, value: int):
        if not self._canvases:
            return
        vp_h = self.scroll_area.viewport().height()
        center_y = value + vp_h // 2
        # Find the page whose vertical centre is closest to the viewport
        # centre. Each canvas position must be mapped into container space
        # (canvas.y() alone is relative to its 2px wrapper, not the column).
        best = 0
        best_dist = float("inf")
        for i, canvas in enumerate(self._canvases):
            top = canvas.mapTo(self.container, QPoint(0, 0)).y()
            cy = top + canvas.height() // 2
            dist = abs(cy - center_y)
            if dist < best_dist:
                best_dist = dist
                best = i
        if best != self._current_page:
            self._current_page = best
            self.page_changed.emit(best)

    # ── Tool management ───────────────────────────────────────────────────────

    def set_tool(self, tool: Tool):
        self.current_tool = tool
        for canvas in self._canvases:
            self._apply_tool_cursor(canvas)

    def _apply_tool_cursor(self, canvas: PageCanvas):
        cursor_shape = TOOL_CURSORS.get(
            self.current_tool, Qt.CursorShape.ArrowCursor)
        canvas.setCursor(QCursor(cursor_shape))

    # ── Search ────────────────────────────────────────────────────────────────

    def search(self, query: str, case_sensitive: bool = False) -> int:
        self._search_results = self.doc.search_text(
            query, case_sensitive=case_sensitive)
        self._search_index = -1
        self._clear_search_highlights()
        # Highlight all
        page_results: Dict[int, List[QRectF]] = {}
        for r in self._search_results:
            pr = r["rect"]
            qr = QRectF(pr.x0 * self._zoom, pr.y0 * self._zoom,
                        pr.width * self._zoom, pr.height * self._zoom)
            page_results.setdefault(r["page"], []).append(qr)
        for p, rects in page_results.items():
            if p < len(self._canvases):
                self._canvases[p].set_search_highlights(rects)
        return len(self._search_results)

    def search_next(self):
        if not self._search_results:
            return
        self._search_index = (self._search_index + 1) % len(self._search_results)
        self._go_to_search_result(self._search_index)

    def search_prev(self):
        if not self._search_results:
            return
        self._search_index = (self._search_index - 1) % len(self._search_results)
        self._go_to_search_result(self._search_index)

    def _go_to_search_result(self, idx: int):
        r = self._search_results[idx]
        self.go_to_page(r["page"])

    def _clear_search_highlights(self):
        for c in self._canvases:
            c.set_search_highlights([])

    def clear_search(self):
        self._search_results = []
        self._search_index = -1
        self._clear_search_highlights()

    # ── Keyboard shortcuts ────────────────────────────────────────────────────

    def wheelEvent(self, event):
        mods = event.modifiers()
        if mods & Qt.KeyboardModifier.ControlModifier:
            delta = event.angleDelta().y()
            if delta > 0:
                self.zoom_in()
            else:
                self.zoom_out()
        else:
            super().wheelEvent(event)

    def keyPressEvent(self, event):
        key = event.key()
        if key == Qt.Key.Key_Home:
            self.first_page()
        elif key == Qt.Key.Key_End:
            self.last_page()
        elif key in (Qt.Key.Key_PageDown, Qt.Key.Key_Right, Qt.Key.Key_Down):
            self.next_page()
        elif key in (Qt.Key.Key_PageUp, Qt.Key.Key_Left, Qt.Key.Key_Up):
            self.prev_page()
        elif key == Qt.Key.Key_Plus:
            self.zoom_in()
        elif key == Qt.Key.Key_Minus:
            self.zoom_out()
        else:
            super().keyPressEvent(event)
