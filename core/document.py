"""
Core PDF document management using PyMuPDF.
All PDF read/write operations are centralised here.
"""
import os
import io
from typing import Optional, List, Dict, Tuple, Any
import fitz  # PyMuPDF


# ── Undo/Redo Command ─────────────────────────────────────────────────────────

class Command:
    """Base class for undoable operations (snapshot-based)."""
    def __init__(self, doc: "PDFDocument", description: str):
        self.description = description
        # Store full document bytes so undo is always exact
        self._before: bytes = doc.doc.tobytes(garbage=0)
        self._after: Optional[bytes] = None
        self._doc_ref = doc

    def capture_after(self):
        self._after = self._doc_ref.doc.tobytes(garbage=0)

    def undo(self):
        if self._before:
            self._doc_ref._load_bytes(self._before)

    def redo(self):
        if self._after:
            self._doc_ref._load_bytes(self._after)


# ── Main document class ───────────────────────────────────────────────────────

class PDFDocument:
    """High-level wrapper around fitz.Document."""

    # Snapshot-based undo keeps full document copies, so bound both the depth
    # and the total bytes held to avoid unbounded memory growth on large PDFs.
    MAX_UNDO_LEVELS = 40
    MAX_UNDO_BYTES = 256 * 1024 * 1024   # 256 MB total snapshot budget

    def __init__(self):
        self.doc: Optional[fitz.Document] = None
        self.path: Optional[str] = None
        self.is_modified = False
        self._undo_stack: List[Command] = []
        self._redo_stack: List[Command] = []

    # ── Life-cycle ────────────────────────────────────────────────────────────

    def open(self, path: str, password: str = "") -> bool:
        try:
            doc = fitz.open(path)
            if doc.needs_pass:
                if not password or not doc.authenticate(password):
                    doc.close()
                    return False
            self._close_internal()
            self.doc = doc
            self.path = path
            self.is_modified = False
            self._undo_stack.clear()
            self._redo_stack.clear()
            return True
        except Exception as e:
            print(f"open error: {e}")
            return False

    def new(self, width: float = 595, height: float = 842) -> bool:
        try:
            self._close_internal()
            self.doc = fitz.open()
            self.doc.new_page(width=width, height=height)
            self.path = None
            self.is_modified = True
            return True
        except Exception as e:
            print(f"new error: {e}")
            return False

    def save(self, path: Optional[str] = None,
             user_pw: str = "", owner_pw: str = "") -> bool:
        if not self.doc:
            return False
        save_path = path or self.path
        if not save_path:
            return False
        try:
            kwargs: Dict[str, Any] = {"garbage": 4, "deflate": True,
                                       "clean": True}
            if user_pw or owner_pw:
                kwargs.update({
                    "encryption": fitz.PDF_ENCRYPT_AES_256,
                    "user_pw": user_pw,
                    "owner_pw": owner_pw or user_pw,
                })
            self.doc.save(save_path, **kwargs)
            self.path = save_path
            self.is_modified = False
            return True
        except Exception as e:
            print(f"save error: {e}")
            return False

    def save_incremental(self) -> bool:
        """Fast incremental save to the original path."""
        if not self.doc or not self.path:
            return False
        try:
            self.doc.saveIncr()
            self.is_modified = False
            return True
        except Exception:
            return self.save()

    def close(self):
        self._close_internal()

    def _close_internal(self):
        if self.doc:
            try:
                self.doc.close()
            except Exception:
                pass
            self.doc = None
        self.path = None
        self.is_modified = False
        self._undo_stack.clear()
        self._redo_stack.clear()

    def _load_bytes(self, data: bytes):
        """Replace internal document from bytes (used by undo/redo)."""
        if self.doc:
            self.doc.close()
        self.doc = fitz.open(stream=data, filetype="pdf")
        self.is_modified = True

    # ── Undo / Redo ───────────────────────────────────────────────────────────

    def _begin_command(self, description: str) -> Command:
        cmd = Command(self, description)
        self._redo_stack.clear()
        return cmd

    def _commit_command(self, cmd: Command):
        cmd.capture_after()
        self._undo_stack.append(cmd)
        self._trim_undo_stack()

    def _trim_undo_stack(self):
        """Drop the oldest history entries until both the depth and the total
        snapshot byte budget are satisfied."""
        while len(self._undo_stack) > self.MAX_UNDO_LEVELS:
            self._undo_stack.pop(0)

        def _cmd_bytes(c: Command) -> int:
            return (len(c._before) if c._before else 0) + \
                   (len(c._after) if c._after else 0)

        total = sum(_cmd_bytes(c) for c in self._undo_stack)
        # Always keep at least one level so undo of the latest op still works.
        while total > self.MAX_UNDO_BYTES and len(self._undo_stack) > 1:
            dropped = self._undo_stack.pop(0)
            total -= _cmd_bytes(dropped)

    def undo(self) -> bool:
        if not self._undo_stack:
            return False
        cmd = self._undo_stack.pop()
        self._redo_stack.append(cmd)
        cmd.undo()
        return True

    def redo(self) -> bool:
        if not self._redo_stack:
            return False
        cmd = self._redo_stack.pop()
        self._undo_stack.append(cmd)
        cmd.redo()
        return True

    @property
    def can_undo(self) -> bool:
        return bool(self._undo_stack)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo_stack)

    def undo_description(self) -> str:
        return self._undo_stack[-1].description if self._undo_stack else ""

    def redo_description(self) -> str:
        return self._redo_stack[-1].description if self._redo_stack else ""

    # ── Properties ────────────────────────────────────────────────────────────

    @property
    def page_count(self) -> int:
        return len(self.doc) if self.doc else 0

    def get_page(self, n: int) -> Optional[fitz.Page]:
        if self.doc and 0 <= n < len(self.doc):
            return self.doc[n]
        return None

    def get_page_size(self, n: int) -> Tuple[float, float]:
        p = self.get_page(n)
        if p:
            return p.rect.width, p.rect.height
        return 595.0, 842.0

    # ── Rendering ─────────────────────────────────────────────────────────────

    def render_page(self, n: int, zoom: float = 1.0,
                    rotation: int = 0) -> Optional[bytes]:
        p = self.get_page(n)
        if not p:
            return None
        mat = fitz.Matrix(zoom, zoom).prerotate(rotation)
        pix = p.get_pixmap(matrix=mat, alpha=False)
        return pix.tobytes("png")

    def get_thumbnail(self, n: int, size: int = 150) -> bytes:
        p = self.get_page(n)
        if not p:
            return b""
        w, h = p.rect.width, p.rect.height
        zoom = size / max(w, h)
        mat = fitz.Matrix(zoom, zoom)
        pix = p.get_pixmap(matrix=mat, alpha=False)
        return pix.tobytes("png")

    # ── Text Search ───────────────────────────────────────────────────────────

    def search_text(self, query: str,
                    page_num: Optional[int] = None,
                    case_sensitive: bool = False) -> List[Dict]:
        if not self.doc or not query:
            return []
        results = []
        pages = [page_num] if page_num is not None else range(len(self.doc))
        for p_idx in pages:
            page = self.doc[p_idx]
            # search_for is always case-insensitive in PyMuPDF.
            hits = page.search_for(query)
            for rect in hits:
                if case_sensitive:
                    # Verify exact case by reading the text under the hit.
                    found = page.get_textbox(rect)
                    if query not in found:
                        continue
                results.append({"page": p_idx, "rect": rect})
        return results

    def get_text(self, n: int, mode: str = "text") -> str:
        p = self.get_page(n)
        return p.get_text(mode) if p else ""

    def get_text_blocks(self, n: int) -> List:
        p = self.get_page(n)
        return p.get_text("blocks") if p else []

    # ── Outline / Bookmarks ───────────────────────────────────────────────────

    def get_outline(self) -> List[Dict]:
        if not self.doc:
            return []
        toc = self.doc.get_toc()
        return [{"level": t[0], "title": t[1], "page": t[2] - 1} for t in toc]

    def set_outline(self, toc: List) -> bool:
        if not self.doc:
            return False
        cmd = self._begin_command("Edit bookmarks")
        self.doc.set_toc(toc)
        self.is_modified = True
        self._commit_command(cmd)
        return True

    # ── Annotations ───────────────────────────────────────────────────────────

    def get_annotations(self, n: int) -> List[Dict]:
        p = self.get_page(n)
        if not p:
            return []
        out = []
        for a in p.annots():
            info = a.info
            out.append({
                "xref": a.xref,
                "type": a.type[0],
                "type_name": a.type[1],
                "rect": tuple(a.rect),
                "content": info.get("content", ""),
                "author": info.get("title", ""),
                "color": a.colors,
            })
        return out

    def delete_annotation(self, n: int, xref: int) -> bool:
        p = self.get_page(n)
        if not p:
            return False
        cmd = self._begin_command("Delete annotation")
        for a in p.annots():
            if a.xref == xref:
                p.delete_annot(a)
                self.is_modified = True
                self._commit_command(cmd)
                return True
        return False

    def add_highlight(self, n: int, quads,
                      color: Tuple = (1.0, 1.0, 0.0)) -> Optional[int]:
        p = self.get_page(n)
        if not p:
            return None
        cmd = self._begin_command("Highlight")
        a = p.add_highlight_annot(quads)
        a.set_colors(stroke=color)
        a.update()
        self.is_modified = True
        self._commit_command(cmd)
        return a.xref

    def add_underline(self, n: int, quads,
                      color: Tuple = (0.0, 0.0, 1.0)) -> Optional[int]:
        p = self.get_page(n)
        if not p:
            return None
        cmd = self._begin_command("Underline")
        a = p.add_underline_annot(quads)
        a.set_colors(stroke=color)
        a.update()
        self.is_modified = True
        self._commit_command(cmd)
        return a.xref

    def add_strikethrough(self, n: int, quads,
                          color: Tuple = (1.0, 0.0, 0.0)) -> Optional[int]:
        p = self.get_page(n)
        if not p:
            return None
        cmd = self._begin_command("Strikethrough")
        a = p.add_strikeout_annot(quads)
        a.set_colors(stroke=color)
        a.update()
        self.is_modified = True
        self._commit_command(cmd)
        return a.xref

    def add_sticky_note(self, n: int, point,
                        content: str, color: Tuple = (1.0, 1.0, 0.0)) -> Optional[int]:
        p = self.get_page(n)
        if not p:
            return None
        cmd = self._begin_command("Add note")
        a = p.add_text_annot(fitz.Point(point), content)
        a.set_colors(stroke=color, fill=color)
        a.update()
        self.is_modified = True
        self._commit_command(cmd)
        return a.xref

    def add_freetext(self, n: int, rect, text: str,
                     font_size: int = 12, font_name: str = "Helvetica",
                     text_color: Tuple = (0.0, 0.0, 0.0),
                     fill_color: Tuple = (1.0, 1.0, 1.0)) -> Optional[int]:
        p = self.get_page(n)
        if not p:
            return None
        cmd = self._begin_command("Add text box")
        a = p.add_freetext_annot(
            fitz.Rect(rect), text,
            fontsize=font_size, fontname=font_name,
            text_color=text_color, fill_color=fill_color,
        )
        a.update()
        self.is_modified = True
        self._commit_command(cmd)
        return a.xref

    def add_rect_annot(self, n: int, rect,
                       stroke: Tuple = (1.0, 0.0, 0.0),
                       fill: Optional[Tuple] = None,
                       width: float = 1.5) -> Optional[int]:
        p = self.get_page(n)
        if not p:
            return None
        cmd = self._begin_command("Add rectangle")
        a = p.add_rect_annot(fitz.Rect(rect))
        a.set_colors(stroke=stroke, fill=fill)
        a.set_border(width=width)
        a.update()
        self.is_modified = True
        self._commit_command(cmd)
        return a.xref

    def add_circle_annot(self, n: int, rect,
                         stroke: Tuple = (1.0, 0.0, 0.0),
                         fill: Optional[Tuple] = None,
                         width: float = 1.5) -> Optional[int]:
        p = self.get_page(n)
        if not p:
            return None
        cmd = self._begin_command("Add ellipse")
        a = p.add_circle_annot(fitz.Rect(rect))
        a.set_colors(stroke=stroke, fill=fill)
        a.set_border(width=width)
        a.update()
        self.is_modified = True
        self._commit_command(cmd)
        return a.xref

    def add_line_annot(self, n: int, p1, p2,
                       color: Tuple = (1.0, 0.0, 0.0),
                       width: float = 1.5,
                       arrow: bool = False) -> Optional[int]:
        p = self.get_page(n)
        if not p:
            return None
        cmd = self._begin_command("Add line")
        a = p.add_line_annot(fitz.Point(p1), fitz.Point(p2))
        a.set_colors(stroke=color)
        a.set_border(width=width)
        if arrow:
            a.set_line_ends(fitz.PDF_ANNOT_LE_NONE,
                            fitz.PDF_ANNOT_LE_OPEN_ARROW)
        a.update()
        self.is_modified = True
        self._commit_command(cmd)
        return a.xref

    def add_ink_annot(self, n: int, ink_list: List[List],
                      color: Tuple = (0.0, 0.0, 0.0),
                      width: float = 2.0) -> Optional[int]:
        p = self.get_page(n)
        if not p:
            return None
        cmd = self._begin_command("Freehand draw")
        a = p.add_ink_annot(ink_list)
        a.set_colors(stroke=color)
        a.set_border(width=width)
        a.update()
        self.is_modified = True
        self._commit_command(cmd)
        return a.xref

    def add_stamp_annot(self, n: int, rect, stamp_id: int = 0) -> Optional[int]:
        p = self.get_page(n)
        if not p:
            return None
        cmd = self._begin_command("Add stamp")
        stamps = [
            fitz.PDF_STAMP_APPROVED, fitz.PDF_STAMP_AS_IS,
            fitz.PDF_STAMP_CONFIDENTIAL, fitz.PDF_STAMP_DEPARTMENTAL,
            fitz.PDF_STAMP_DRAFT, fitz.PDF_STAMP_EXPERIMENTAL,
            fitz.PDF_STAMP_EXPIRED, fitz.PDF_STAMP_FINAL,
            fitz.PDF_STAMP_FOR_COMMENT, fitz.PDF_STAMP_FOR_PUBLIC_RELEASE,
            fitz.PDF_STAMP_NOT_APPROVED, fitz.PDF_STAMP_NOT_FOR_PUBLIC_RELEASE,
            fitz.PDF_STAMP_SOLD, fitz.PDF_STAMP_TOP_SECRET,
        ]
        sid = stamps[stamp_id % len(stamps)]
        a = p.add_stamp_annot(fitz.Rect(rect), stamp=sid)
        a.update()
        self.is_modified = True
        self._commit_command(cmd)
        return a.xref

    def move_annotation(self, n: int, xref: int,
                        new_rect: "fitz.Rect") -> bool:
        """Move/resize an annotation. No undo snapshot — caller manages undo."""
        p = self.get_page(n)
        if not p:
            return False
        for a in p.annots():
            if a.xref == xref:
                a.set_rect(new_rect)
                a.update()
                self.is_modified = True
                return True
        return False

    def begin_cmd(self, description: str) -> "Command":
        return self._begin_command(description)

    def commit_cmd(self, cmd: "Command"):
        self._commit_command(cmd)

    def update_annotation_content(self, n: int, xref: int,
                                   content: str) -> bool:
        p = self.get_page(n)
        if not p:
            return False
        cmd = self._begin_command("Edit annotation")
        for a in p.annots():
            if a.xref == xref:
                info = a.info
                info["content"] = content
                a.set_info(info)
                a.update()
                self.is_modified = True
                self._commit_command(cmd)
                return True
        return False

    # ── Redaction ─────────────────────────────────────────────────────────────

    def redact_areas(self, n: int, rects: List,
                     fill_color: Tuple = (0.0, 0.0, 0.0)) -> bool:
        p = self.get_page(n)
        if not p:
            return False
        cmd = self._begin_command("Redact")
        for r in rects:
            a = p.add_redact_annot(fitz.Rect(r))
            a.set_colors(fill=fill_color)
            a.update()
        p.apply_redactions()
        self.is_modified = True
        self._commit_command(cmd)
        return True

    # ── Page Operations ───────────────────────────────────────────────────────

    def insert_blank_page(self, at: int = -1,
                          width: float = 595, height: float = 842) -> bool:
        if not self.doc:
            return False
        cmd = self._begin_command("Insert page")
        self.doc.new_page(pno=at, width=width, height=height)
        self.is_modified = True
        self._commit_command(cmd)
        return True

    def delete_page(self, n: int) -> bool:
        if not self.doc or self.page_count <= 1:
            return False
        cmd = self._begin_command("Delete page")
        self.doc.delete_page(n)
        self.is_modified = True
        self._commit_command(cmd)
        return True

    def delete_pages(self, page_list: List[int]) -> bool:
        if not self.doc:
            return False
        cmd = self._begin_command("Delete pages")
        for n in sorted(set(page_list), reverse=True):
            if 0 <= n < len(self.doc) and len(self.doc) > 1:
                self.doc.delete_page(n)
        self.is_modified = True
        self._commit_command(cmd)
        return True

    def move_page(self, from_n: int, to_n: int) -> bool:
        if not self.doc:
            return False
        cmd = self._begin_command("Move page")
        self.doc.move_page(from_n, to_n)
        self.is_modified = True
        self._commit_command(cmd)
        return True

    def rotate_page(self, n: int, rotation: int) -> bool:
        p = self.get_page(n)
        if not p:
            return False
        cmd = self._begin_command(f"Rotate page {rotation}°")
        cur = p.rotation
        p.set_rotation((cur + rotation) % 360)
        self.is_modified = True
        self._commit_command(cmd)
        return True

    def crop_page(self, n: int, rect) -> bool:
        p = self.get_page(n)
        if not p:
            return False
        cmd = self._begin_command("Crop page")
        p.set_cropbox(fitz.Rect(rect))
        self.is_modified = True
        self._commit_command(cmd)
        return True

    def copy_page(self, from_n: int, to_n: int = -1) -> bool:
        if not self.doc:
            return False
        cmd = self._begin_command("Copy page")
        # to_n=-1 means append at end; PyMuPDF needs the explicit last index
        if to_n < 0:
            to_n = len(self.doc) - 1
        self.doc.copy_page(from_n, to_n)
        self.is_modified = True
        self._commit_command(cmd)
        return True

    # ── Content Insertion ─────────────────────────────────────────────────────

    def insert_image(self, n: int, rect, image_path: str) -> bool:
        p = self.get_page(n)
        if not p:
            return False
        cmd = self._begin_command("Insert image")
        try:
            p.insert_image(fitz.Rect(rect), filename=image_path)
            self.is_modified = True
            self._commit_command(cmd)
            return True
        except Exception as e:
            print(f"insert_image error: {e}")
            return False

    def insert_text(self, n: int, point, text: str,
                    font_name: str = "helv", font_size: int = 12,
                    color: Tuple = (0.0, 0.0, 0.0)) -> bool:
        p = self.get_page(n)
        if not p:
            return False
        cmd = self._begin_command("Insert text")
        try:
            p.insert_text(fitz.Point(point), text,
                          fontname=font_name, fontsize=font_size, color=color)
            self.is_modified = True
            self._commit_command(cmd)
            return True
        except Exception as e:
            print(f"insert_text error: {e}")
            return False

    # ── Watermark / Header-Footer ─────────────────────────────────────────────

    def add_watermark(self, text: str,
                      pages: Optional[List[int]] = None,
                      opacity: float = 0.3, font_size: int = 60,
                      color: Tuple = (0.7, 0.7, 0.7),
                      rotation: int = 45) -> bool:
        if not self.doc:
            return False
        cmd = self._begin_command("Add watermark")
        page_list = pages if pages is not None else list(range(len(self.doc)))
        try:
            for i in page_list:
                page = self.doc[i]
                w, h = page.rect.width, page.rect.height
                shape = page.new_shape()
                pivot = fitz.Point(w / 2, h / 2)
                mat = fitz.Matrix(1, 0, 0, 1, 0, 0).prerotate(rotation)
                shape.insert_text(
                    fitz.Point(w * 0.15, h * 0.55), text,
                    fontsize=font_size, color=color,
                    morph=(pivot, mat),
                    fill_opacity=opacity, stroke_opacity=opacity,
                )
                shape.commit()
            self.is_modified = True
            self._commit_command(cmd)
            return True
        except Exception as e:
            print(f"watermark error: {e}")
            return False

    def add_header_footer(self, header: str = "", footer: str = "",
                          pages: Optional[List[int]] = None,
                          font_size: int = 10, margin: float = 30) -> bool:
        if not self.doc:
            return False
        cmd = self._begin_command("Add header/footer")
        page_list = pages if pages is not None else list(range(len(self.doc)))
        try:
            for i in page_list:
                page = self.doc[i]
                w, h = page.rect.width, page.rect.height
                if header:
                    page.insert_text(fitz.Point(w / 2 - 50, margin),
                                     header, fontsize=font_size, color=(0, 0, 0))
                if footer:
                    txt = footer.replace("{page}", str(i + 1)).replace(
                        "{total}", str(len(self.doc)))
                    page.insert_text(fitz.Point(w / 2 - 50, h - margin / 2),
                                     txt, fontsize=font_size, color=(0, 0, 0))
            self.is_modified = True
            self._commit_command(cmd)
            return True
        except Exception as e:
            print(f"header_footer error: {e}")
            return False

    # ── Document-level Operations ─────────────────────────────────────────────

    def merge_from_paths(self, paths: List[str],
                          insert_at: int = -1) -> bool:
        if not self.doc:
            return False
        cmd = self._begin_command("Merge PDFs")
        try:
            at = insert_at
            for path in paths:
                other = fitz.open(path)
                if at == -1:
                    self.doc.insert_pdf(other)
                else:
                    self.doc.insert_pdf(other, start_at=at)
                    at += len(other)
                other.close()
            self.is_modified = True
            self._commit_command(cmd)
            return True
        except Exception as e:
            print(f"merge error: {e}")
            return False

    def split_to_files(self, ranges: List[Tuple[int, int]],
                        output_paths: List[str]) -> bool:
        if not self.doc:
            return False
        try:
            for (start, end), out_path in zip(ranges, output_paths):
                new_doc = fitz.open()
                new_doc.insert_pdf(self.doc, from_page=start, to_page=end)
                new_doc.save(out_path, garbage=4, deflate=True)
                new_doc.close()
            return True
        except Exception as e:
            print(f"split error: {e}")
            return False

    def extract_pages_to_file(self, page_list: List[int],
                               output_path: str) -> bool:
        if not self.doc:
            return False
        try:
            new_doc = fitz.open()
            for n in sorted(set(page_list)):
                new_doc.insert_pdf(self.doc, from_page=n, to_page=n)
            new_doc.save(output_path, garbage=4, deflate=True)
            new_doc.close()
            return True
        except Exception as e:
            print(f"extract error: {e}")
            return False

    # ── Metadata ──────────────────────────────────────────────────────────────

    def get_metadata(self) -> Dict:
        if not self.doc:
            return {}
        m = self.doc.metadata
        return {
            "title": m.get("title", ""),
            "author": m.get("author", ""),
            "subject": m.get("subject", ""),
            "keywords": m.get("keywords", ""),
            "creator": m.get("creator", ""),
            "producer": m.get("producer", ""),
            "creation_date": m.get("creationDate", ""),
            "mod_date": m.get("modDate", ""),
            "page_count": self.page_count,
            "encrypted": self.doc.is_encrypted,
            "file_size": os.path.getsize(self.path) if self.path else 0,
            "pdf_version": self.doc.pdf_version() if hasattr(self.doc, "pdf_version") else "",
        }

    def set_metadata(self, meta: Dict) -> bool:
        if not self.doc:
            return False
        cmd = self._begin_command("Edit properties")
        try:
            self.doc.set_metadata(meta)
            self.is_modified = True
            self._commit_command(cmd)
            return True
        except Exception as e:
            print(f"set_metadata error: {e}")
            return False

    # ── Export ────────────────────────────────────────────────────────────────

    # PyMuPDF's Pixmap.save only handles these natively; anything else
    # (tiff, bmp, gif, …) is routed through Pillow.
    _NATIVE_IMAGE_FORMATS = {"png", "jpg", "jpeg", "pnm", "pgm",
                             "ppm", "pbm", "pam", "psd", "ps"}

    def export_pages_as_images(self, output_dir: str,
                                fmt: str = "png", zoom: float = 2.0,
                                pages: Optional[List[int]] = None) -> bool:
        if not self.doc:
            return False
        os.makedirs(output_dir, exist_ok=True)
        mat = fitz.Matrix(zoom, zoom)
        page_list = pages if pages is not None else range(len(self.doc))
        fmt = fmt.lower().lstrip(".")
        native = fmt in self._NATIVE_IMAGE_FORMATS
        try:
            for i in page_list:
                pix = self.doc[i].get_pixmap(matrix=mat)
                out = os.path.join(output_dir, f"page_{i+1:04d}.{fmt}")
                if native:
                    pix.save(out)
                else:
                    # Route through Pillow for tiff/bmp/gif/etc.
                    from PIL import Image
                    img = Image.frombytes(
                        "RGB", (pix.width, pix.height), pix.samples)
                    img.save(out)
            return True
        except Exception as e:
            print(f"export error: {e}")
            return False

    # ── Forms ─────────────────────────────────────────────────────────────────

    def get_form_fields(self, n: int) -> List[Dict]:
        p = self.get_page(n)
        if not p:
            return []
        result = []
        for w in p.widgets():
            result.append({
                "xref": w.xref,
                "field_type": w.field_type_string,
                "name": w.field_name,
                "value": w.field_value,
                "rect": tuple(w.rect),
                "flags": w.field_flags,
                "choices": w.choice_values if hasattr(w, "choice_values") else [],
            })
        return result

    def set_field_value(self, n: int, field_name: str, value) -> bool:
        p = self.get_page(n)
        if not p:
            return False
        cmd = self._begin_command("Fill form field")
        for w in p.widgets():
            if w.field_name == field_name:
                w.field_value = value
                w.update()
                self.is_modified = True
                self._commit_command(cmd)
                return True
        return False

    def get_all_form_fields(self) -> List[Dict]:
        all_fields = []
        for i in range(self.page_count):
            for f in self.get_form_fields(i):
                f["page"] = i
                all_fields.append(f)
        return all_fields

    def flatten_forms(self) -> bool:
        """Bake form-field appearances into page content and remove the
        interactive widgets, making the values non-editable."""
        if not self.doc:
            return False
        cmd = self._begin_command("Flatten forms")
        try:
            for page in self.doc:
                # Iterate over a snapshot since we delete while iterating
                for w in list(page.widgets()):
                    rect = w.rect
                    value = w.field_value
                    if value:
                        # Stamp the current value as static text
                        try:
                            page.insert_textbox(
                                rect, str(value), fontsize=10,
                                color=(0, 0, 0), align=0)
                        except Exception:
                            pass
                    page.delete_widget(w)
            self.is_modified = True
            self._commit_command(cmd)
            return True
        except Exception as e:
            print(f"flatten_forms error: {e}")
            return False

    # ── OCR ───────────────────────────────────────────────────────────────────

    def ocr_page(self, n: int, language: str = "eng+por") -> str:
        try:
            import pytesseract
            from PIL import Image
            p = self.get_page(n)
            if not p:
                return ""
            mat = fitz.Matrix(2.0, 2.0)
            pix = p.get_pixmap(matrix=mat)
            img = Image.open(io.BytesIO(pix.tobytes("png")))
            return pytesseract.image_to_string(img, lang=language)
        except ImportError:
            return "(OCR requires pytesseract + Pillow)"
        except Exception as e:
            return f"OCR error: {e}"

    def ocr_all(self, language: str = "eng") -> str:
        return "\n\n".join(
            f"--- Page {i+1} ---\n{self.ocr_page(i, language)}"
            for i in range(self.page_count)
        )

    # ── Digital Signatures (basic) ────────────────────────────────────────────

    def get_signature_fields(self) -> List[Dict]:
        fields = []
        for i in range(self.page_count):
            p = self.get_page(i)
            if p:
                for w in p.widgets():
                    if w.field_type_string == "Sig":
                        fields.append({
                            "page": i, "name": w.field_name,
                            "rect": tuple(w.rect), "xref": w.xref,
                        })
        return fields
