"""
PDF viewer canvas with tool system and annotation overlay.
"""
import math
from enum import Enum, auto
from typing import Optional, List, Tuple, Dict, Set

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

HANDLE_SIZE = 8  # px — resize handle squares


class PageCanvas(QLabel):
    """Renders one PDF page and handles all tool interaction."""

    annotation_added = pyqtSignal(int)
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

        # Search highlights
        self._highlight_rects: List[QRectF] = []

        # Annotation selection
        self._selected_annot_xref: Optional[int] = None

        # Annotation drag/resize state
        self._drag_annot_xref: Optional[int] = None
        self._drag_annot_orig_rect: Optional[fitz.Rect] = None
        self._drag_start_widget: Optional[QPointF] = None
        self._drag_overlay_rect: Optional[QRectF] = None
        self._resize_handle: Optional[int] = None  # 0-7 or None = move

        # Text selection state
        self._text_sel_start: Optional[QPointF] = None
        self._text_sel_rect: Optional[QRectF] = None
        self._text_sel_word_rects: List[QRectF] = []
        self._selected_text: str = ""

        # Shape-tool drawing state
        self._drag_start: Optional[QPointF] = None
        self._drag_current: Optional[QPointF] = None
        self._current_stroke: List[Tuple] = []

        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)

    # ── Pixmap ────────────────────────────────────────────────────────────────

    def set_pixmap(self, pixmap: QPixmap):
        self._pixmap = pixmap
        self.setFixedSize(pixmap.size())
        self.setPixmap(pixmap)
        self.update()

    def set_search_highlights(self, rects: List[QRectF]):
        self._highlight_rects = rects
        self.update()

    # ── Coordinate helpers ────────────────────────────────────────────────────

    def widget_to_pdf(self, pos: QPointF) -> fitz.Point:
        z = self.viewer.zoom
        return fitz.Point(pos.x() / z, pos.y() / z)

    def widget_rect_to_pdf(self, r: QRectF) -> fitz.Rect:
        z = self.viewer.zoom
        return fitz.Rect(r.left() / z, r.top() / z,
                         r.right() / z, r.bottom() / z)

    def pdf_rect_to_widget(self, r: fitz.Rect) -> QRectF:
        z = self.viewer.zoom
        return QRectF(r.x0 * z, r.y0 * z, r.width * z, r.height * z)

    # ── Handle geometry ───────────────────────────────────────────────────────

    def _handle_rects(self, annot_qrect: QRectF) -> List[QRectF]:
        """8 resize handles: TL TC TR ML MR BL BC BR."""
        r = annot_qrect
        cx, cy = r.center().x(), r.center().y()
        hh = HANDLE_SIZE / 2
        pts = [
            (r.left(), r.top()),    (cx, r.top()),    (r.right(), r.top()),
            (r.left(), cy),                            (r.right(), cy),
            (r.left(), r.bottom()), (cx, r.bottom()), (r.right(), r.bottom()),
        ]
        return [QRectF(x - hh, y - hh, HANDLE_SIZE, HANDLE_SIZE) for x, y in pts]

    def _hit_handle(self, pos: QPointF, annot_qrect: QRectF) -> Optional[int]:
        for i, hr in enumerate(self._handle_rects(annot_qrect)):
            if hr.contains(pos):
                return i
        return None

    def _selected_annot_qrect(self) -> Optional[QRectF]:
        if self._selected_annot_xref is None:
            return None
        for a in self.doc.get_annotations(self.page_num):
            if a["xref"] == self._selected_annot_xref:
                rx0, ry0, rx1, ry1 = a["rect"]
                z = self.viewer.zoom
                return QRectF(rx0 * z, ry0 * z, (rx1 - rx0) * z, (ry1 - ry0) * z)
        return None

    def _annot_at(self, pos: QPointF) -> Optional[Dict]:
        """Smallest annotation under pos."""
        z = self.viewer.zoom
        hits = []
        for a in self.doc.get_annotations(self.page_num):
            rx0, ry0, rx1, ry1 = a["rect"]
            r = QRectF(rx0 * z, ry0 * z, (rx1 - rx0) * z, (ry1 - ry0) * z)
            if r.contains(pos):
                hits.append((r.width() * r.height(), a))
        if hits:
            return min(hits, key=lambda x: x[0])[1]
        return None

    # ── Paint ─────────────────────────────────────────────────────────────────

    def paintEvent(self, event):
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

        # Text selection: word highlights or drag rect
        if self._text_sel_word_rects:
            painter.save()
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(0, 120, 215, 80))
            for r in self._text_sel_word_rects:
                painter.drawRect(r)
            painter.restore()
        elif self._text_sel_rect:
            painter.save()
            painter.setPen(QPen(QColor(0, 120, 215), 1, Qt.PenStyle.DashLine))
            painter.setBrush(QColor(0, 120, 215, 30))
            painter.drawRect(self._text_sel_rect)
            painter.restore()

        # Shape-tool rubber band
        tool = self.viewer.current_tool
        if self._drag_start and self._drag_current and tool not in (
                Tool.SELECT, Tool.PAN, Tool.FREEHAND):
            painter.save()
            pen = QPen(self.viewer.draw_color, 1.5, Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            if tool in (Tool.RECTANGLE, Tool.CIRCLE, Tool.REDACT, Tool.CROP,
                        Tool.TEXT_BOX, Tool.IMAGE_INSERT, Tool.HIGHLIGHT,
                        Tool.UNDERLINE, Tool.STRIKETHROUGH):
                painter.drawRect(
                    QRectF(self._drag_start, self._drag_current).normalized())
            elif tool in (Tool.LINE, Tool.ARROW):
                painter.drawLine(self._drag_start, self._drag_current)
            painter.restore()

        # Freehand live stroke
        if tool == Tool.FREEHAND and self._current_stroke:
            painter.save()
            pen = QPen(self.viewer.draw_color, self.viewer.line_width,
                       Qt.PenStyle.SolidLine,
                       Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            pts = [QPointF(*p) for p in self._current_stroke]
            for i in range(1, len(pts)):
                painter.drawLine(pts[i - 1], pts[i])
            painter.restore()

        # Annotation drag overlay (ghost rect during drag)
        if self._drag_overlay_rect is not None:
            painter.save()
            painter.setPen(QPen(QColor(0, 120, 255), 1.5, Qt.PenStyle.DashLine))
            painter.setBrush(QColor(0, 120, 255, 25))
            painter.drawRect(self._drag_overlay_rect)
            painter.restore()

        # Selected annotation: blue border + 8 handles
        sel_rect = self._selected_annot_qrect()
        if sel_rect is not None and self._drag_overlay_rect is None:
            painter.save()
            painter.setPen(QPen(QColor(0, 120, 255), 1.5))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(sel_rect)
            painter.setBrush(QBrush(QColor(255, 255, 255)))
            painter.setPen(QPen(QColor(0, 100, 200), 1))
            for hr in self._handle_rects(sel_rect):
                painter.drawRect(hr)
            painter.restore()

        painter.end()

    # ── Mouse: press ──────────────────────────────────────────────────────────

    def mousePressEvent(self, event):
        if not self.doc.doc:
            return
        pos = event.position()
        tool = self.viewer.current_tool

        if event.button() == Qt.MouseButton.LeftButton:
            if tool == Tool.SELECT:
                self._select_press(pos)
                return

            self._drag_start = pos

            if tool == Tool.PAN:
                self.viewer.scroll_start = event.globalPosition().toPoint()
                self.setCursor(Qt.CursorShape.ClosedHandCursor)

            elif tool == Tool.FREEHAND:
                self._current_stroke = [(pos.x(), pos.y())]

            elif tool == Tool.TEXT_INSERT:
                p = self.widget_to_pdf(pos)
                text, ok = QInputDialog.getText(self, "Insert Text", "Text:")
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
                self.doc.add_stamp_annot(
                    self.page_num,
                    fitz.Rect(p.x, p.y, p.x + 120, p.y + 50),
                    self.viewer.stamp_index)
                self.viewer.refresh_page(self.page_num)
                self.annotation_added.emit(self.page_num)

            elif tool == Tool.ERASER:
                a = self._annot_at(pos)
                if a:
                    self._delete_annotation(a["xref"])

            elif tool in (Tool.ZOOM_IN, Tool.ZOOM_OUT):
                delta = 0.25 if tool == Tool.ZOOM_IN else -0.25
                self.viewer.set_zoom(self.viewer.zoom + delta)

            elif tool == Tool.FORM_FILL:
                self._form_click(pos)

        elif event.button() == Qt.MouseButton.RightButton:
            self._context_menu(event.position().toPoint())

    def _select_press(self, pos: QPointF):
        sel_rect = self._selected_annot_qrect()

        # 1. Resize handle on selected annotation?
        if sel_rect is not None:
            h = self._hit_handle(pos, sel_rect)
            if h is not None:
                self._begin_annot_drag(self._selected_annot_xref, pos, h)
                return
            # 2. Click inside selected annotation body → move
            if sel_rect.contains(pos):
                self._begin_annot_drag(self._selected_annot_xref, pos, None)
                return

        # 3. Click on any annotation → select + start move
        a = self._annot_at(pos)
        if a:
            self._selected_annot_xref = a["xref"]
            self._begin_annot_drag(a["xref"], pos, None)
            self.update()
            return

        # 4. Empty area → clear selection, start text selection
        self._selected_annot_xref = None
        self._text_sel_start = pos
        self._text_sel_rect = None
        self._text_sel_word_rects = []
        self._selected_text = ""
        self.update()

    def _begin_annot_drag(self, xref: int, pos: QPointF,
                           handle: Optional[int]):
        for a in self.doc.get_annotations(self.page_num):
            if a["xref"] == xref:
                rx0, ry0, rx1, ry1 = a["rect"]
                self._drag_annot_xref = xref
                self._drag_annot_orig_rect = fitz.Rect(rx0, ry0, rx1, ry1)
                self._drag_start_widget = pos
                self._resize_handle = handle
                return

    # ── Mouse: move ───────────────────────────────────────────────────────────

    def mouseMoveEvent(self, event):
        if not self.doc.doc:
            return
        pos = event.position()
        tool = self.viewer.current_tool
        buttons = event.buttons()

        if buttons & Qt.MouseButton.LeftButton:
            if tool == Tool.SELECT:
                self._select_move(pos)
                return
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
        else:
            # Hover: update cursor for handles
            if tool == Tool.SELECT:
                self._update_select_cursor(pos)

    def _select_move(self, pos: QPointF):
        if self._drag_annot_xref is not None and self._drag_start_widget is not None:
            delta = pos - self._drag_start_widget
            z = self.viewer.zoom
            orig = self._drag_annot_orig_rect
            if self._resize_handle is None:
                # Move
                self._drag_overlay_rect = QRectF(
                    orig.x0 * z + delta.x(), orig.y0 * z + delta.y(),
                    orig.width * z, orig.height * z)
            else:
                # Resize
                dx, dy = delta.x() / z, delta.y() / z
                nr = self._compute_resize(orig, dx, dy, self._resize_handle)
                self._drag_overlay_rect = QRectF(
                    nr.x0 * z, nr.y0 * z, nr.width * z, nr.height * z)
            self.update()
        elif self._text_sel_start is not None:
            self._text_sel_rect = QRectF(self._text_sel_start, pos).normalized()
            self.update()

    def _compute_resize(self, orig: fitz.Rect, dx: float, dy: float,
                         h: int) -> fitz.Rect:
        x0, y0, x1, y1 = orig.x0, orig.y0, orig.x1, orig.y1
        if h == 0:   x0 += dx; y0 += dy
        elif h == 1: y0 += dy
        elif h == 2: x1 += dx; y0 += dy
        elif h == 3: x0 += dx
        elif h == 4: x1 += dx
        elif h == 5: x0 += dx; y1 += dy
        elif h == 6: y1 += dy
        elif h == 7: x1 += dx; y1 += dy
        if x1 - x0 < 5: x1 = x0 + 5
        if y1 - y0 < 5: y1 = y0 + 5
        return fitz.Rect(x0, y0, x1, y1)

    def _update_select_cursor(self, pos: QPointF):
        RESIZE_CURSORS = [
            Qt.CursorShape.SizeFDiagCursor, Qt.CursorShape.SizeVerCursor,
            Qt.CursorShape.SizeBDiagCursor, Qt.CursorShape.SizeHorCursor,
            Qt.CursorShape.SizeHorCursor,   Qt.CursorShape.SizeBDiagCursor,
            Qt.CursorShape.SizeVerCursor,   Qt.CursorShape.SizeFDiagCursor,
        ]
        sel_rect = self._selected_annot_qrect()
        if sel_rect is not None:
            h = self._hit_handle(pos, sel_rect)
            if h is not None:
                self.setCursor(RESIZE_CURSORS[h])
                return
            if sel_rect.contains(pos):
                self.setCursor(Qt.CursorShape.SizeAllCursor)
                return
        if self._annot_at(pos):
            self.setCursor(Qt.CursorShape.SizeAllCursor)
        else:
            self.setCursor(Qt.CursorShape.IBeamCursor)

    # ── Mouse: release ────────────────────────────────────────────────────────

    def mouseReleaseEvent(self, event):
        if not self.doc.doc:
            return
        pos = event.position()
        tool = self.viewer.current_tool

        if event.button() == Qt.MouseButton.LeftButton:
            if tool == Tool.SELECT:
                self._select_release(pos)
                return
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

    def _select_release(self, pos: QPointF):
        if self._drag_annot_xref is not None:
            # Commit annotation move/resize with undo
            delta = pos - self._drag_start_widget
            z = self.viewer.zoom
            orig = self._drag_annot_orig_rect
            if self._resize_handle is None:
                dx, dy = delta.x() / z, delta.y() / z
                new_rect = fitz.Rect(orig.x0 + dx, orig.y0 + dy,
                                     orig.x1 + dx, orig.y1 + dy)
            else:
                dx, dy = delta.x() / z, delta.y() / z
                new_rect = self._compute_resize(orig, dx, dy, self._resize_handle)

            if new_rect != orig:
                cmd = self.doc.begin_cmd("Move annotation")
                self.doc.move_annotation(self.page_num,
                                         self._drag_annot_xref, new_rect)
                self.doc.commit_cmd(cmd)
                self.viewer.refresh_page(self.page_num)
                self.annotation_added.emit(self.page_num)

            self._drag_annot_xref = None
            self._drag_annot_orig_rect = None
            self._drag_start_widget = None
            self._drag_overlay_rect = None
            self._resize_handle = None
            self.update()
            return

        # Text selection commit
        if self._text_sel_rect is not None and self._text_sel_rect.width() > 4:
            self._finalize_text_selection()
        else:
            self._text_sel_rect = None
            self._text_sel_word_rects = []
            self._selected_text = ""
        self.update()

    def _finalize_text_selection(self):
        page = self.doc.get_page(self.page_num)
        if not page:
            return
        sel_pdf = self.widget_rect_to_pdf(self._text_sel_rect)
        z = self.viewer.zoom
        word_rects = []
        texts = []
        for w in page.get_text("words"):
            wr = fitz.Rect(w[:4])
            if wr.intersects(sel_pdf):
                word_rects.append(
                    QRectF(wr.x0 * z, wr.y0 * z, wr.width * z, wr.height * z))
                texts.append(w[4])
        self._text_sel_word_rects = word_rects
        self._selected_text = " ".join(texts)
        self._text_sel_rect = None
        if self._selected_text:
            QApplication.clipboard().setText(self._selected_text)
            self.text_selected.emit(self._selected_text)
        self.update()

    # ── Shape tools finish ────────────────────────────────────────────────────

    def _finish_drag(self, p1: QPointF, p2: QPointF):
        tool = self.viewer.current_tool
        z = self.viewer.zoom
        r = fitz.Rect(
            min(p1.x(), p2.x()) / z, min(p1.y(), p2.y()) / z,
            max(p1.x(), p2.x()) / z, max(p1.y(), p2.y()) / z)
        fp1 = fitz.Point(p1.x() / z, p1.y() / z)
        fp2 = fitz.Point(p2.x() / z, p2.y() / z)
        sc = self._qt_to_fitz(self.viewer.draw_color)
        ac = self._qt_to_fitz(self.viewer.annotation_color)

        if abs(r.width) < 2 and abs(r.height) < 2:
            return

        if tool in (Tool.HIGHLIGHT, Tool.UNDERLINE, Tool.STRIKETHROUGH):
            page = self.doc.get_page(self.page_num)
            if not page:
                return
            quads = [fitz.Rect(w[:4]).quad
                     for w in page.get_text("words")
                     if fitz.Rect(w[:4]).intersects(r)] or [r.quad]
            if tool == Tool.HIGHLIGHT:
                self.doc.add_highlight(self.page_num, quads, color=ac[:3])
            elif tool == Tool.UNDERLINE:
                self.doc.add_underline(self.page_num, quads, color=sc)
            else:
                self.doc.add_strikethrough(self.page_num, quads, color=sc)

        elif tool == Tool.RECTANGLE:
            self.doc.add_rect_annot(self.page_num, r, stroke=sc,
                                    width=self.viewer.line_width)
        elif tool == Tool.CIRCLE:
            self.doc.add_circle_annot(self.page_num, r, stroke=sc,
                                      width=self.viewer.line_width)
        elif tool == Tool.LINE:
            self.doc.add_line_annot(self.page_num, fp1, fp2, color=sc,
                                    width=self.viewer.line_width, arrow=False)
        elif tool == Tool.ARROW:
            self.doc.add_line_annot(self.page_num, fp1, fp2, color=sc,
                                    width=self.viewer.line_width, arrow=True)
        elif tool == Tool.TEXT_BOX:
            text, ok = QInputDialog.getMultiLineText(
                self, "Add Text Box", "Enter text:")
            if ok and text:
                self.doc.add_freetext(self.page_num, r, text,
                                      font_size=self.viewer.font_size,
                                      text_color=(0, 0, 0))
        elif tool == Tool.REDACT:
            if QMessageBox.question(
                    self, "Redact",
                    "Permanently redact this area?",
                    QMessageBox.StandardButton.Yes |
                    QMessageBox.StandardButton.No
            ) == QMessageBox.StandardButton.Yes:
                self.doc.redact_areas(self.page_num, [r])
        elif tool == Tool.CROP:
            self.doc.crop_page(self.page_num, r)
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

    # ── Context menu ──────────────────────────────────────────────────────────

    def _context_menu(self, pos: QPoint):
        from PyQt6.QtWidgets import QMenu
        menu = QMenu(self)
        if self._selected_annot_xref is not None:
            xref = self._selected_annot_xref
            menu.addAction("Edit annotation",
                           lambda: self._edit_annotation(xref))
            menu.addAction("Delete annotation",
                           lambda: self._delete_annotation(xref))
            menu.addSeparator()
        if self._selected_text:
            label = (self._selected_text[:30] + "…"
                     if len(self._selected_text) > 30
                     else self._selected_text)
            menu.addAction(f'Copy "{label}"',
                           lambda: QApplication.clipboard().setText(
                               self._selected_text))
            menu.addSeparator()
        menu.addAction("Copy Page Text",
                       lambda: QApplication.clipboard().setText(
                           self.doc.get_text(self.page_num)))
        menu.addSeparator()
        menu.addAction("Copy Page", lambda: self.viewer.copy_current_page())
        menu.addAction("Rotate 90° CW",   lambda: self._rotate(90))
        menu.addAction("Rotate 90° CCW",  lambda: self._rotate(-90))
        menu.exec(self.mapToGlobal(pos))

    def _edit_annotation(self, xref: int):
        for a in self.doc.get_annotations(self.page_num):
            if a["xref"] == xref:
                text, ok = QInputDialog.getMultiLineText(
                    self, "Edit Annotation", "Content:", a["content"])
                if ok:
                    self.doc.update_annotation_content(self.page_num, xref, text)
                    self.viewer.refresh_page(self.page_num)
                return

    def _delete_annotation(self, xref: int):
        self.doc.delete_annotation(self.page_num, xref)
        if self._selected_annot_xref == xref:
            self._selected_annot_xref = None
        self.viewer.refresh_page(self.page_num)
        self.annotation_deleted.emit(self.page_num)

    def _form_click(self, pos: QPointF):
        z = self.viewer.zoom
        for f in self.doc.get_form_fields(self.page_num):
            rx0, ry0, rx1, ry1 = f["rect"]
            r = QRectF(rx0 * z, ry0 * z, (rx1 - rx0) * z, (ry1 - ry0) * z)
            if r.contains(pos):
                ft = f["field_type"]
                if ft in ("Text", "Tx"):
                    val, ok = QInputDialog.getText(
                        self, "Fill Field", f["name"],
                        text=str(f["value"] or ""))
                    if ok:
                        self.doc.set_field_value(self.page_num, f["name"], val)
                        self.viewer.refresh_page(self.page_num)
                elif ft in ("Btn", "Button"):
                    self.doc.set_field_value(
                        self.page_num, f["name"],
                        "Off" if f["value"] == "Yes" else "Yes")
                    self.viewer.refresh_page(self.page_num)
                return

    def _rotate(self, angle: int):
        self.doc.rotate_page(self.page_num, angle)
        self.viewer.reload()

    # ── Key events ────────────────────────────────────────────────────────────

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Delete:
            if self._selected_annot_xref is not None:
                self._delete_annotation(self._selected_annot_xref)
        elif (event.key() == Qt.Key.Key_C and
              event.modifiers() & Qt.KeyboardModifier.ControlModifier and
              self._selected_text):
            QApplication.clipboard().setText(self._selected_text)
        super().keyPressEvent(event)

    @staticmethod
    def _qt_to_fitz(col: QColor) -> Tuple:
        return (col.redF(), col.greenF(), col.blueF())


# ── PDF Viewer (scrollable, multi-page, lazy rendering) ───────────────────────

class PDFViewer(QWidget):
    """Multi-page PDF viewer. Pages render lazily as they scroll into view."""

    page_changed = pyqtSignal(int)
    zoom_changed = pyqtSignal(float)
    document_modified = pyqtSignal()
    annotation_changed = pyqtSignal()
    status_message = pyqtSignal(str)

    RENDER_BUFFER = 2  # pages to pre-render outside the visible area

    def __init__(self, parent=None):
        super().__init__(parent)
        self.doc = PDFDocument()
        self._canvases: List[PageCanvas] = []
        self._zoom: float = 1.0
        self._current_page: int = 0
        self._rendered_pages: Set[int] = set()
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

        # Debounced render trigger on scroll
        self._render_timer = QTimer()
        self._render_timer.setSingleShot(True)
        self._render_timer.timeout.connect(self._render_visible_pages)

        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(False)
        self.scroll_area.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.scroll_area.setStyleSheet(
            "QScrollArea { background: #404040; border: none; }")
        self.scroll_area.verticalScrollBar().valueChanged.connect(self._on_scroll)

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
        self._rendered_pages.clear()
        self._rebuild_pages()
        self.zoom_changed.emit(zoom)

    def zoom_in(self):   self.set_zoom(self._zoom * 1.25)
    def zoom_out(self):  self.set_zoom(self._zoom / 1.25)
    def zoom_actual_size(self): self.set_zoom(1.0)

    def zoom_fit_page(self):
        if not self.doc.doc:
            return
        w, h = self.doc.get_page_size(self._current_page)
        avail_w = self.scroll_area.viewport().width() - 40
        avail_h = self.scroll_area.viewport().height() - 40
        self.set_zoom(min(avail_w / w, avail_h / h))

    def zoom_fit_width(self):
        if not self.doc.doc:
            return
        w, _ = self.doc.get_page_size(self._current_page)
        avail_w = self.scroll_area.viewport().width() - 40
        self.set_zoom(avail_w / w)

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
            self.scroll_area.ensureWidgetVisible(self._canvases[n])
        self.page_changed.emit(n)
        self._render_visible_pages()

    def next_page(self):   self.go_to_page(self._current_page + 1)
    def prev_page(self):   self.go_to_page(self._current_page - 1)
    def first_page(self):  self.go_to_page(0)
    def last_page(self):   self.go_to_page(self.doc.page_count - 1)

    # ── Document load ─────────────────────────────────────────────────────────

    def load_document(self, doc: PDFDocument):
        self.doc = doc
        self._rendered_pages.clear()
        self._rebuild_pages()
        self.go_to_page(0)
        QTimer.singleShot(60, self.zoom_fit_width)

    def reload(self):
        keep = self._current_page
        self._rendered_pages.clear()
        self._rebuild_pages()
        if self.doc.doc:
            self.go_to_page(min(keep, self.doc.page_count - 1))

    def _rebuild_pages(self):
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
                lambda _p: self.annotation_changed.emit())
            canvas.annotation_deleted.connect(
                lambda _p: self.annotation_changed.emit())
            canvas.text_selected.connect(
                lambda t: self.status_message.emit(
                    f"Copied: {t[:50]}…" if len(t) > 50 else f"Copied: {t}"))

            pw, ph = self.doc.get_page_size(i)
            w, h = int(pw * self._zoom), int(ph * self._zoom)

            placeholder = QPixmap(w, h)
            placeholder.fill(QColor("#d8d8d8"))
            canvas.set_pixmap(placeholder)

            wrapper = QWidget()
            wrapper.setStyleSheet("background: #222; border-radius: 2px;")
            wrapper.setFixedSize(w + 4, h + 4)
            inner = QVBoxLayout(wrapper)
            inner.setContentsMargins(2, 2, 2, 2)
            inner.setSpacing(0)
            inner.addWidget(canvas)

            self.container_layout.addWidget(wrapper)
            self._canvases.append(canvas)
            self._apply_tool_cursor(canvas)

        if self._canvases:
            margins = self.container_layout.contentsMargins()
            spacing = self.container_layout.spacing()
            total_h = (margins.top() + margins.bottom() +
                       sum(c.parent().height() for c in self._canvases) +
                       spacing * (len(self._canvases) - 1))
            max_w = max(c.parent().width() for c in self._canvases)
            self.container.setFixedSize(
                margins.left() + margins.right() + max_w, total_h)

        QTimer.singleShot(10, self._render_visible_pages)

    # ── Lazy rendering ────────────────────────────────────────────────────────

    def _visible_range(self) -> Tuple[int, int]:
        if not self._canvases:
            return 0, 0
        scroll_y = self.scroll_area.verticalScrollBar().value()
        vp_h = self.scroll_area.viewport().height()
        vp_top, vp_bottom = scroll_y, scroll_y + vp_h

        first, last = len(self._canvases), 0
        for i, c in enumerate(self._canvases):
            top = c.mapTo(self.container, QPoint(0, 0)).y()
            if top + c.height() >= vp_top and top <= vp_bottom:
                first = min(first, i)
                last = max(last, i)

        if first > last:
            return self._current_page, self._current_page

        return (max(0, first - self.RENDER_BUFFER),
                min(len(self._canvases) - 1, last + self.RENDER_BUFFER))

    def _render_visible_pages(self):
        if not self.doc.doc or not self._canvases:
            return
        first, last = self._visible_range()
        for i in range(first, last + 1):
            if i not in self._rendered_pages:
                data = self.doc.render_page(i, zoom=self._zoom)
                if data:
                    img = QImage.fromData(data)
                    pix = QPixmap.fromImage(img)
                    if not pix.isNull():
                        self._canvases[i].set_pixmap(pix)
                self._rendered_pages.add(i)

    def refresh_page(self, page_num: int):
        if 0 <= page_num < len(self._canvases):
            self._rendered_pages.discard(page_num)
            data = self.doc.render_page(page_num, zoom=self._zoom)
            if data:
                img = QImage.fromData(data)
                pix = QPixmap.fromImage(img)
                if not pix.isNull():
                    self._canvases[page_num].set_pixmap(pix)
            self._rendered_pages.add(page_num)
            self._canvases[page_num].update()
            self.document_modified.emit()

    def refresh_all(self):
        self._rendered_pages.clear()
        self._render_visible_pages()
        self.document_modified.emit()

    def copy_current_page(self):
        self.doc.copy_page(self._current_page)
        self._rebuild_pages()
        self.document_modified.emit()

    # ── Scroll ────────────────────────────────────────────────────────────────

    def _on_scroll(self, value: int):
        if not self._canvases:
            return
        center_y = value + self.scroll_area.viewport().height() // 2
        best, best_dist = 0, float("inf")
        for i, c in enumerate(self._canvases):
            top = c.mapTo(self.container, QPoint(0, 0)).y()
            dist = abs(top + c.height() // 2 - center_y)
            if dist < best_dist:
                best_dist, best = dist, i
        if best != self._current_page:
            self._current_page = best
            self.page_changed.emit(best)
        self._render_timer.start(40)  # debounce: render 40ms after scroll stops

    # ── Tool management ───────────────────────────────────────────────────────

    def set_tool(self, tool: Tool):
        self.current_tool = tool
        for c in self._canvases:
            self._apply_tool_cursor(c)

    def _apply_tool_cursor(self, canvas: PageCanvas):
        canvas.setCursor(QCursor(
            TOOL_CURSORS.get(self.current_tool, Qt.CursorShape.ArrowCursor)))

    # ── Search ────────────────────────────────────────────────────────────────

    def search(self, query: str, case_sensitive: bool = False) -> int:
        self._search_results = self.doc.search_text(
            query, case_sensitive=case_sensitive)
        self._search_index = -1
        self._clear_search_highlights()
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
        self.go_to_page(self._search_results[self._search_index]["page"])

    def search_prev(self):
        if not self._search_results:
            return
        self._search_index = (self._search_index - 1) % len(self._search_results)
        self.go_to_page(self._search_results[self._search_index]["page"])

    def _clear_search_highlights(self):
        for c in self._canvases:
            c.set_search_highlights([])

    def clear_search(self):
        self._search_results = []
        self._search_index = -1
        self._clear_search_highlights()

    # ── Input ─────────────────────────────────────────────────────────────────

    def wheelEvent(self, event):
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            if event.angleDelta().y() > 0:
                self.zoom_in()
            else:
                self.zoom_out()
        else:
            super().wheelEvent(event)

    def keyPressEvent(self, event):
        key = event.key()
        if key == Qt.Key.Key_Home:          self.first_page()
        elif key == Qt.Key.Key_End:         self.last_page()
        elif key in (Qt.Key.Key_PageDown,
                     Qt.Key.Key_Right,
                     Qt.Key.Key_Down):      self.next_page()
        elif key in (Qt.Key.Key_PageUp,
                     Qt.Key.Key_Left,
                     Qt.Key.Key_Up):        self.prev_page()
        elif key == Qt.Key.Key_Plus:        self.zoom_in()
        elif key == Qt.Key.Key_Minus:       self.zoom_out()
        else:                               super().keyPressEvent(event)
