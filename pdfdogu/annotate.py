"""보기 창에서 형광펜·밑줄·메모·서명·도장을 넣는 부분.

표시는 PDF 주석으로 넣으므로 나중에 지우거나 고칠 수 있고, 다른 PDF 프로그램에서도 보인다.
표시할 때만 움직이므로 PDF를 그냥 볼 때는 아무 일도 하지 않는다.
"""
from __future__ import annotations

import os
import time
from pathlib import Path

import pymupdf as fitz
from PySide6.QtCore import QObject, QPointF, QRectF, QStandardPaths, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel,
                               QMenu, QMessageBox, QPlainTextEdit, QPushButton, QToolButton, QVBoxLayout,
                               QWidget)

APP_NAME = "SkonPDF"
HL_COLORS = [("노랑", (1.0, 0.92, 0.23), "#fde047"), ("연두", (0.6, 0.93, 0.45), "#a3e635"),
             ("분홍", (1.0, 0.62, 0.82), "#f9a8d4"), ("하늘", (0.55, 0.82, 1.0), "#7dd3fc")]
LINE_COLORS = [("빨강", (0.86, 0.15, 0.15), "#dc2626"), ("파랑", (0.15, 0.35, 0.9), "#2563eb"),
               ("검정", (0.1, 0.1, 0.1), "#111827")]
MEMO_FILL = (1.0, 0.97, 0.72)
MEMO_SIZE = 11
TAG = "SkonPDF"                       # 이 프로그램이 넣은 표시라는 이름표


# ───────────────────────────── 서명·도장 보관함 ─────────────────────────────

def sign_dir() -> Path:
    base = QStandardPaths.writableLocation(QStandardPaths.AppDataLocation) or str(Path.home() / ".skonpdf")
    d = Path(base) / "signs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def saved_signs() -> list[Path]:
    try:
        return sorted(sign_dir().glob("*.png"), key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        return []


def _new_sign_path(kind: str) -> Path:
    return sign_dir() / f"{kind}_{time.strftime('%Y%m%d_%H%M%S')}_{int(time.time() * 1000) % 1000:03d}.png"


def import_sign_image(src: str) -> Path:
    """그림 파일을 보관함에 넣는다. 배경이 흰 그림(스캔한 도장 등)은 흰 부분을 투명하게 만든다."""
    from PIL import Image
    im = Image.open(src)
    im.load()
    had_alpha = im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info)
    im = im.convert("RGBA")
    big = max(im.size)
    if big > 1200:                                   # 휴대폰 사진도 가볍게
        im = im.resize((max(1, im.width * 1200 // big), max(1, im.height * 1200 // big)), Image.LANCZOS)
    if not had_alpha or im.getextrema()[3][0] == 255:
        from PIL import ImageChops
        r, g, b, a = im.split()
        lo = ImageChops.darker(r, ImageChops.darker(g, b))
        fade = lo.point(lambda v: 0 if v > 235 else 255 if v <= 200 else int(255 * (235 - v) / 35))
        im.putalpha(ImageChops.multiply(a, fade))       # 흰 바탕은 투명하게, 가장자리는 살짝 비치게
    box = im.getchannel("A").getbbox()
    if box:
        im = im.crop(box)
    out = _new_sign_path("img")
    im.save(out)
    return out


class SignPad(QDialog):
    """마우스나 펜으로 서명을 그리는 창."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("서명 그리기")
        self.saved: Path | None = None
        v = QVBoxLayout(self)
        tip = QLabel("아래 칸에 마우스나 펜으로 서명을 그려 주세요. 한 번 만들어 두면 다음부터 바로 고를 수 있어요.")
        tip.setWordWrap(True)
        tip.setObjectName("muted")
        v.addWidget(tip)
        self.canvas = _PadCanvas()
        v.addWidget(self.canvas, 1)
        row = QHBoxLayout()
        row.addWidget(QLabel("색"))
        self.color = QComboBox()
        for name, c in (("검정", "#111827"), ("파랑", "#1d4ed8"), ("빨강(도장 느낌)", "#dc2626")):
            self.color.addItem(name, c)
        self.color.currentIndexChanged.connect(lambda _: self.canvas.set_color(self.color.currentData()))
        row.addWidget(self.color)
        row.addStretch()
        clear = QPushButton("다시 그리기")
        clear.setObjectName("small")
        clear.clicked.connect(self.canvas.clear)
        cancel = QPushButton("닫기")
        cancel.setObjectName("ghost")
        cancel.clicked.connect(self.reject)
        ok = QPushButton("보관하고 쓰기")
        ok.setObjectName("primary")
        ok.clicked.connect(self._save)
        for b in (clear, cancel, ok):
            row.addWidget(b)
        v.addLayout(row)
        self.resize(720, 400)

    def _save(self):
        img = self.canvas.cropped()
        if img is None:
            QMessageBox.information(self, APP_NAME, "아직 그린 서명이 없어요.")
            return
        out = _new_sign_path("sign")
        img.save(str(out))
        self.saved = out
        self.accept()


class _PadCanvas(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumSize(560, 240)
        self.setCursor(Qt.CrossCursor)
        self.strokes: list[list[QPointF]] = []
        self.pen_color = QColor("#111827")

    def set_color(self, c: str):
        self.pen_color = QColor(c)
        self.update()

    def clear(self):
        self.strokes = []
        self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.strokes.append([e.position()])
            self.update()

    def mouseMoveEvent(self, e):
        if self.strokes and e.buttons() & Qt.LeftButton:
            self.strokes[-1].append(e.position())
            self.update()

    def _draw(self, p: QPainter, scale: float = 1.0, off: QPointF = QPointF(0, 0)):
        p.setRenderHint(QPainter.Antialiasing, True)
        pen = QPen(self.pen_color, 3.2 * scale, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        p.setPen(pen)
        for s in self.strokes:
            if len(s) == 1:
                p.drawPoint((s[0] - off) * scale)
                continue
            path = QPainterPath((s[0] - off) * scale)
            for q in s[1:]:
                path.lineTo((q - off) * scale)
            p.drawPath(path)

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), Qt.white)
        p.setPen(QPen(QColor("#cbd5e1"), 1, Qt.DashLine))
        p.drawRect(self.rect().adjusted(0, 0, -1, -1))
        base = self.height() * 0.72
        p.drawLine(20, int(base), self.width() - 20, int(base))
        self._draw(p)
        p.end()

    def cropped(self) -> QImage | None:
        pts = [q for s in self.strokes for q in s]
        if not pts:
            return None
        x0 = min(q.x() for q in pts) - 6
        y0 = min(q.y() for q in pts) - 6
        x1 = max(q.x() for q in pts) + 6
        y1 = max(q.y() for q in pts) + 6
        k = 3.0                                     # 인쇄해도 또렷하게 3배로
        img = QImage(int((x1 - x0) * k) + 1, int((y1 - y0) * k) + 1, QImage.Format_ARGB32)
        img.fill(Qt.transparent)
        p = QPainter(img)
        self._draw(p, k, QPointF(x0, y0))
        p.end()
        return img


# ───────────────────────────── 표시 도구 ─────────────────────────────

def _safe(fn):
    """표시하다 문제가 생겨도 프로그램이 멈추지 않고 안내만 하게."""
    import functools

    @functools.wraps(fn)
    def run(self, *a, **k):
        try:
            return fn(self, *a, **k)
        except Exception as e:
            self.set_mode("")
            QMessageBox.warning(self.win, APP_NAME, f"표시하지 못했어요.\n\n({e})")
            return None
    return run


class Annotator(QObject):
    """보기 창의 쪽 화면 위에서 표시를 넣고, 지우고, 저장한다."""
    changed = Signal()            # 표시가 바뀌었을 때(저장 안 된 상태가 됨)
    mode_changed = Signal(str)

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.view = win.view
        self.mode = ""                         # "" 보기 | highlight | underline | memo | place
        self.hl_color = HL_COLORS[0][1]
        self.line_color = LINE_COLORS[0][1]
        self.dirty = False
        self.undo: list[tuple[int, int]] = []  # (쪽, 주석 번호)
        self._press: QPointF | None = None
        self._cur: QPointF | None = None
        self._words: dict[int, list] = {}
        self.place_path: Path | None = None
        self.place_pix: QPixmap | None = None
        self.place_w = 120.0                   # 찍을 너비(pt)
        self.view.tool = self
        self.view.viewport().setMouseTracking(True)

    # ── 상태 ──
    def reset(self):
        self.dirty = False
        self.undo.clear()
        self._words.clear()
        self.set_mode("")

    def set_mode(self, mode: str):
        self.mode = mode
        self._press = self._cur = None
        if mode != "place":
            self.place_path = self.place_pix = None
        cur = {"": Qt.OpenHandCursor, "highlight": Qt.IBeamCursor, "underline": Qt.IBeamCursor,
               "memo": Qt.CrossCursor, "place": Qt.CrossCursor}.get(mode, Qt.OpenHandCursor)
        self.view.viewport().setCursor(cur)
        self.view.viewport().update()
        self.mode_changed.emit(mode)

    def start_place(self, path: Path):
        pm = QPixmap(str(path))
        if pm.isNull():
            QMessageBox.warning(self.win, APP_NAME, "그림을 열지 못했어요.")
            return
        self.set_mode("place")
        self.place_path, self.place_pix = path, pm
        ratio = pm.width() / max(1, pm.height())
        self.place_w = 120.0 if ratio >= 1.6 else 60.0      # 서명은 넓게, 도장은 2cm쯤
        self.win.msg.setText("찍을 곳을 누르세요. 휠로 크기를 바꿀 수 있어요. 그만두려면 Esc")

    # ── 좌표 ──
    def _page(self, pno: int) -> fitz.Page:
        return self.win.doc.load_page(pno)

    def _hit(self, pos: QPointF):
        """화면 위 한 점 → (쪽, 보이는 방향 pt 좌표). 쪽 밖이면 None."""
        pno = self.view.page_at(pos)
        if pno is None:
            return None
        return pno, self.view.to_page(pno, pos)

    @staticmethod
    def _unrot(page: fitz.Page, r: fitz.Rect) -> fitz.Rect:
        q = fitz.Rect(r) * page.derotation_matrix
        q.normalize()
        return q

    # ── 마우스(쪽 화면이 부른다. True면 쪽 화면은 아무것도 안 한다) ──
    def press(self, e) -> bool:
        if not self.mode or not self.win.doc or e.button() != Qt.LeftButton:
            return False
        pos = e.position()
        if self.mode in ("highlight", "underline"):
            if self.view.page_at(pos) is not None:
                self._press = self._cur = pos
            return True
        if self.mode == "memo":
            hit = self._hit(pos)
            if hit:
                self.add_memo(*hit)
            return True
        if self.mode == "place":
            hit = self._hit(pos)
            if hit:
                self.place(*hit)
            return True
        return False

    def move(self, e) -> bool:
        if not self.mode:
            return False
        self._cur = e.position()
        self.view.viewport().update()
        return True

    def release(self, e) -> bool:
        if not self.mode:
            return False
        if self.mode in ("highlight", "underline") and self._press is not None:
            a, b = self._press, e.position()
            self._press = self._cur = None
            self.mark_between(a, b)
            self.view.viewport().update()
        return True

    def double(self, e) -> bool:
        if not self.win.doc:
            return False
        hit = self._hit(e.position())
        if not hit:
            return False
        a = self.annot_at(*hit)
        if a is not None and a[1] == fitz.PDF_ANNOT_FREE_TEXT:
            self.edit_memo(hit[0], a[0])
            return True
        return False

    def wheel(self, e) -> bool:
        if self.mode != "place" or e.modifiers() & Qt.ControlModifier:
            return False
        d = e.angleDelta().y()
        if d:
            self.place_w = max(20.0, min(400.0, self.place_w * (1.1 if d > 0 else 1 / 1.1)))
            self.view.viewport().update()
        return True

    def key(self, e) -> bool:
        if e.key() == Qt.Key_Escape and self.mode:
            self.set_mode("")
            self.win.msg.setText("표시를 멈췄어요.")
            return True
        return False

    # ── 화면 위에 미리 그리기 ──
    def paint(self, p: QPainter):
        if self.mode in ("highlight", "underline") and self._press is not None and self._cur is not None:
            r = QRectF(self._press, self._cur).normalized()
            p.fillRect(r, QColor(253, 224, 71, 70) if self.mode == "highlight" else QColor(37, 99, 235, 40))
            p.setPen(QPen(QColor("#f59e0b") if self.mode == "highlight" else QColor("#2563eb"), 1, Qt.DashLine))
            p.drawRect(r)
        elif self.mode == "place" and self.place_pix is not None and self._cur is not None:
            pno = self.view.page_at(self._cur)
            if pno is None:
                return
            s = self.view.zoom * self.view.px_per_pt()
            w = self.place_w * s
            h = w * self.place_pix.height() / max(1, self.place_pix.width())
            p.setOpacity(0.75)
            p.drawPixmap(QRectF(self._cur.x() - w / 2, self._cur.y() - h / 2, w, h), self.place_pix,
                         QRectF(self.place_pix.rect()))
            p.setOpacity(1.0)
            p.setPen(QPen(QColor("#db2777"), 1, Qt.DashLine))
            p.drawRect(QRectF(self._cur.x() - w / 2, self._cur.y() - h / 2, w, h))

    # ── 넣기 ──
    def _words_of(self, pno: int) -> list:
        if pno not in self._words:
            try:
                self._words[pno] = self._page(pno).get_text("words")
            except Exception:
                self._words[pno] = []
        return self._words[pno]

    @_safe
    def mark_between(self, a: QPointF, b: QPointF):
        pno = self.view.page_at(a)
        if pno is None:
            return
        page = self._page(pno)
        p1, p2 = self.view.to_page(pno, a), self.view.to_page(pno, b)
        tiny = (a - b).manhattanLength() < 4
        vis = fitz.Rect(p1, p2)
        vis.normalize()
        if tiny:
            vis = fitz.Rect(p1.x - 1, p1.y - 1, p1.x + 1, p1.y + 1)
        vis &= page.rect
        sel = self._unrot(page, vis)
        lines: dict[tuple, fitz.Rect] = {}
        for w in self._words_of(pno):
            wr = fitz.Rect(w[:4])
            inter = fitz.Rect(wr) & sel
            if inter.is_empty or wr.is_empty:
                continue
            if not tiny and inter.get_area() < wr.get_area() * 0.3:
                continue
            k = (w[5], w[6])
            lines[k] = lines[k] | wr if k in lines else wr
        rects = list(lines.values())
        if not rects:
            if tiny or sel.width < 4 or sel.height < 4:
                self.win.msg.setText("글자 위를 끌어서 칠해 주세요. 스캔한 쪽은 칠할 곳을 네모로 끌면 돼요.")
                return
            rects = [sel]                       # 글자가 없는 쪽(스캔)은 끈 네모 그대로
        if self.mode == "underline":
            annot = page.add_underline_annot(rects)
            annot.set_colors(stroke=self.line_color)
        else:
            annot = page.add_highlight_annot(rects)
            annot.set_colors(stroke=self.hl_color)
        annot.set_info(title=TAG)
        annot.update()
        self._added(pno, annot.xref, "형광펜을 칠했어요." if self.mode == "highlight" else "밑줄을 그었어요.")

    @staticmethod
    def _memo_rect(x: float, y: float, text: str) -> fitz.Rect:
        lines = text.split("\n") or [""]

        def wid(t: str) -> float:
            return sum(MEMO_SIZE if ord(c) > 0x2E80 else MEMO_SIZE * 0.55 for c in t)
        w = max(70.0, min(240.0, max(wid(t) for t in lines) + 18))
        inner = w - 12
        n = sum(max(1, -(-int(wid(t)) // int(inner))) for t in lines)
        h = n * MEMO_SIZE * 1.3 + 10
        return fitz.Rect(x, y, x + w, y + h)

    def _ask_text(self, title: str, text: str = "") -> str | None:
        dlg = QDialog(self.win)
        dlg.setWindowTitle(title)
        v = QVBoxLayout(dlg)
        ed = QPlainTextEdit(text)
        ed.setPlaceholderText("메모할 내용을 적어 주세요. (Enter로 줄 바꿈)")
        v.addWidget(ed)
        row = QHBoxLayout()
        row.addStretch()
        c = QPushButton("닫기")
        c.setObjectName("ghost")
        c.clicked.connect(dlg.reject)
        ok = QPushButton("넣기" if not text else "고치기")
        ok.setObjectName("primary")
        ok.clicked.connect(dlg.accept)
        row.addWidget(c)
        row.addWidget(ok)
        v.addLayout(row)
        dlg.resize(420, 220)
        ed.setFocus()
        if dlg.exec() != QDialog.Accepted:
            return None
        t = ed.toPlainText().strip()
        return t or None

    def _put_memo(self, page: fitz.Page, vis_x: float, vis_y: float, text: str):
        vis = self._memo_rect(vis_x, vis_y, text)
        pr = page.rect
        if vis.x1 > pr.x1:
            vis.x0, vis.x1 = max(pr.x0, pr.x1 - vis.width), pr.x1
        if vis.y1 > pr.y1:
            vis.y0, vis.y1 = max(pr.y0, pr.y1 - vis.height), pr.y1
        import html
        body = "".join(f'<p style="margin:0;text-indent:0">{html.escape(t) or "&#160;"}</p>' for t in text.split("\n"))
        annot = page.add_freetext_annot(self._unrot(page, vis), body, fontsize=MEMO_SIZE, richtext=True,
                                        style=f"margin:0;padding:3px 4px;line-height:1.3;font-size:{MEMO_SIZE}pt;",
                                        text_color=(0.1, 0.1, 0.1), fill_color=MEMO_FILL, rotate=page.rotation)
        annot.set_info(title=TAG, content=text)
        annot.update()
        return annot

    @_safe
    def add_memo(self, pno: int, pt: fitz.Point):
        text = self._ask_text("메모 넣기")
        if not text:
            return
        page = self._page(pno)
        annot = self._put_memo(page, pt.x, pt.y, text)
        self._added(pno, annot.xref, "메모를 넣었어요. 두 번 누르면 고칠 수 있어요.")

    @_safe
    def edit_memo(self, pno: int, xref: int):
        page = self._page(pno)
        a = page.load_annot(xref)
        if a is None:
            return
        text = self._ask_text("메모 고치기", a.info.get("content", ""))
        if text is None:
            return
        vis = fitz.Rect(a.rect) * page.rotation_matrix
        vis.normalize()
        page.delete_annot(a)
        self.undo = [(p, x) for p, x in self.undo if (p, x) != (pno, xref)]
        annot = self._put_memo(page, vis.x0, vis.y0, text)
        self._added(pno, annot.xref, "메모를 고쳤어요.")

    @_safe
    def place(self, pno: int, pt: fitz.Point):
        page = self._page(pno)
        ratio = self.place_pix.height() / max(1, self.place_pix.width())
        w, h = self.place_w, self.place_w * ratio
        vis = fitz.Rect(pt.x - w / 2, pt.y - h / 2, pt.x + w / 2, pt.y + h / 2)
        src = str(self.place_path)
        tmp = None
        if page.rotation:                         # 돌아간 쪽에서도 똑바로 보이게 그림을 미리 돌린다
            from PIL import Image
            import tempfile
            im = Image.open(src).rotate(page.rotation, expand=True)
            fd, tmp = tempfile.mkstemp(suffix=".png")
            os.close(fd)
            im.save(tmp)
            src = tmp
        try:
            annot = page.add_stamp_annot(self._unrot(page, vis), stamp=src)
        finally:
            if tmp:
                try:
                    os.remove(tmp)
                except OSError:
                    pass
        annot.set_info(title=TAG)
        annot.update()
        self.set_mode("")
        self._added(pno, annot.xref, "찍었어요. 잘못 찍었으면 Ctrl+Z로 되돌릴 수 있어요.")

    def _added(self, pno: int, xref: int, msg: str):
        self.undo.append((pno, xref))
        self._touched(pno)
        self.win.msg.setText(msg + "  (저장해야 파일에 남아요)")

    def _touched(self, pno: int):
        self.dirty = True
        self.view.invalidate(pno)
        self.win.page_touched(pno)
        self.changed.emit()

    # ── 지우기·되돌리기 ──
    def annot_at(self, pno: int, vis_pt: fitz.Point):
        """그 점에 있는 표시 → (주석 번호, 종류 번호). 없으면 None."""
        page = self._page(pno)
        u = vis_pt * page.derotation_matrix
        found = None
        for a in page.annots():
            r = fitz.Rect(a.rect)
            if r.contains(u) or (r + (-2, -2, 2, 2)).contains(u):
                found = (a.xref, a.type[0])
        return found

    @_safe
    def delete(self, pno: int, xref: int):
        page = self._page(pno)
        a = page.load_annot(xref)
        if a is None:
            return
        page.delete_annot(a)
        self.undo = [(p, x) for p, x in self.undo if (p, x) != (pno, xref)]
        self._touched(pno)
        self.win.msg.setText("표시를 지웠어요.  (저장해야 파일에 남아요)")

    @_safe
    def undo_last(self):
        while self.undo:
            pno, xref = self.undo.pop()
            page = self._page(pno)
            a = page.load_annot(xref)
            if a is None:
                continue
            page.delete_annot(a)
            self._touched(pno)
            self.win.msg.setText("방금 넣은 표시를 되돌렸어요.")
            return
        self.win.msg.setText("되돌릴 표시가 없어요.")

    # ── 저장 ──
    def save(self) -> bool:
        """원래 파일에 저장. 안 되면 다른 이름으로 저장을 권한다."""
        doc = self.win.doc
        if doc is None:
            return False
        try:
            if doc.can_save_incrementally():
                doc.saveIncr()
                self._saved(Path(self.win.path).name)
                return True
        except Exception:
            pass
        QMessageBox.information(self.win, APP_NAME,
                                "이 파일에는 바로 저장할 수 없어요(다른 프로그램에서 열려 있거나 보호된 파일).\n"
                                "다른 이름으로 저장할게요.")
        return self.save_as()

    def save_as(self) -> bool:
        doc = self.win.doc
        if doc is None:
            return False
        src = Path(self.win.path)
        out, _ = QFileDialog.getSaveFileName(self.win, "다른 이름으로 저장", str(src.with_name(src.stem + "_표시.pdf")),
                                             "PDF (*.pdf)")
        if not out:
            return False
        if not out.lower().endswith(".pdf"):
            out += ".pdf"
        if Path(out).resolve() == src.resolve():
            return self.save()
        try:
            doc.save(out, garbage=1, deflate=True)
        except Exception as e:
            QMessageBox.warning(self.win, APP_NAME, f"저장하지 못했어요.\n\n({e})")
            return False
        self.dirty = False
        self.win.reopen_as(out)
        self.win.msg.setText(f"저장했어요: {Path(out).name}")
        return True

    def _saved(self, name: str):
        self.dirty = False
        self.undo.clear()
        self.changed.emit()
        self.win.msg.setText(f"저장했어요: {name}")

    def ask_save(self, what: str) -> bool:
        """저장 안 한 표시가 있으면 물어본다. 계속해도 되면 True."""
        if not self.dirty:
            return True
        box = QMessageBox(self.win)
        box.setWindowTitle(APP_NAME)
        box.setText(f"넣은 표시를 아직 저장하지 않았어요. {what} 전에 저장할까요?")
        save = box.addButton("저장", QMessageBox.AcceptRole)
        drop = box.addButton("저장 안 함", QMessageBox.DestructiveRole)
        box.addButton("취소", QMessageBox.RejectRole)
        box.setDefaultButton(save)
        box.exec()
        if box.clickedButton() is save:
            return self.save()
        if box.clickedButton() is drop:
            self.dirty = False
            return True
        return False


# ───────────────────────────── 표시 도구 줄 ─────────────────────────────

class AnnotBar(QFrame):
    """보기 창 위쪽에 나오는 표시 도구 줄."""

    def __init__(self, ann: Annotator):
        super().__init__()
        self.ann = ann
        self.setObjectName("card")
        h = QHBoxLayout(self)
        h.setContentsMargins(10, 5, 10, 5)
        h.setSpacing(6)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.btns: dict[str, QPushButton] = {}
        for mode, text, tip in (("", "✋ 보기", "끌어서 옮기기(표시 안 함)"),
                                ("highlight", "🖍 형광펜", "글자 위를 끌어서 칠하기. 한 번 누르면 그 낱말만"),
                                ("underline", "＿ 밑줄", "글자 위를 끌어서 밑줄 긋기"),
                                ("memo", "📝 메모", "메모를 넣을 곳을 누르기. 넣은 메모는 두 번 눌러 고치기")):
            b = QPushButton(text)
            b.setObjectName("small")
            b.setCheckable(True)
            b.setToolTip(tip)
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet("QPushButton:checked { background: #fce7f3; border: 1px solid #ec4899; color: #9d174d;"
                            " font-weight: 700; }")
            b.clicked.connect(lambda _=False, m=mode: ann.set_mode(m))
            self.group.addButton(b)
            self.btns[mode] = b
            h.addWidget(b)
        self.hl_box = QComboBox()
        for name, rgb, hexc in HL_COLORS:
            pm = QPixmap(14, 14)
            pm.fill(QColor(hexc))
            self.hl_box.addItem(QIcon(pm), name, rgb)
        self.hl_box.setToolTip("형광펜 색")
        self.hl_box.setFixedWidth(104)
        self.hl_box.currentIndexChanged.connect(lambda _: setattr(ann, "hl_color", self.hl_box.currentData()))
        self.line_box = QComboBox()
        for name, rgb, hexc in LINE_COLORS:
            pm = QPixmap(14, 14)
            pm.fill(QColor(hexc))
            self.line_box.addItem(QIcon(pm), name, rgb)
        self.line_box.setToolTip("밑줄 색")
        self.line_box.setFixedWidth(104)
        self.line_box.currentIndexChanged.connect(lambda _: setattr(ann, "line_color", self.line_box.currentData()))
        h.insertWidget(3, self.hl_box)
        h.insertWidget(5, self.line_box)

        self.sign_btn = QToolButton()
        self.sign_btn.setText("✒ 서명·도장 ▾")
        self.sign_btn.setToolTip("보관한 서명·도장을 골라 원하는 곳을 눌러 찍기")
        self.sign_btn.setPopupMode(QToolButton.InstantPopup)
        self.sign_btn.setCursor(Qt.PointingHandCursor)
        self.sign_btn.setStyleSheet("QToolButton { background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px;"
                                    " padding: 5px 12px; font-size: 13px; }"
                                    " QToolButton::menu-indicator { image: none; width: 0; }")
        self.sign_menu = QMenu(self.sign_btn)
        self.sign_menu.aboutToShow.connect(self._fill_sign_menu)
        self.sign_btn.setMenu(self.sign_menu)
        h.addWidget(self.sign_btn)

        h.addStretch()
        self.undo_btn = QPushButton("↶ 되돌리기")
        self.undo_btn.setObjectName("small")
        self.undo_btn.setToolTip("방금 넣은 표시 없애기 (Ctrl+Z)")
        self.undo_btn.clicked.connect(ann.undo_last)
        self.state = QLabel("")
        self.state.setObjectName("muted")
        self.save_btn = QPushButton("저장")
        self.save_btn.setObjectName("primary")
        self.save_btn.setStyleSheet("padding: 6px 20px;")
        self.save_btn.setToolTip("표시를 이 PDF 파일에 저장 (Ctrl+S)")
        self.save_btn.clicked.connect(ann.save)
        self.saveas_btn = QPushButton("다른 이름으로")
        self.saveas_btn.setObjectName("small")
        self.saveas_btn.setToolTip("원본은 그대로 두고 표시한 PDF를 새 파일로 저장")
        self.saveas_btn.clicked.connect(ann.save_as)
        for w in (self.undo_btn, self.state, self.saveas_btn, self.save_btn):
            h.addWidget(w)
        ann.mode_changed.connect(self._mode)
        ann.changed.connect(self._state)
        self._mode("")
        self._state()

    def _mode(self, mode: str):
        b = self.btns.get(mode)
        if b is not None:
            b.setChecked(True)
        else:
            for x in self.btns.values():
                if x.isChecked():
                    self.group.setExclusive(False)
                    x.setChecked(False)
                    self.group.setExclusive(True)

    def _state(self):
        self.state.setText("저장 안 한 표시 있음" if self.ann.dirty else "")
        self.save_btn.setEnabled(self.ann.dirty)

    def _fill_sign_menu(self):
        m = self.sign_menu
        m.clear()
        signs = saved_signs()
        for p in signs[:12]:
            pm = QPixmap(str(p))
            if pm.isNull():
                continue
            icon = QIcon(pm.scaled(96, 40, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            a = m.addAction(icon, "  이것 찍기")
            a.triggered.connect(lambda _=False, q=p: self.ann.start_place(q))
        if signs:
            m.addSeparator()
        m.addAction("서명 직접 그려서 만들기…", self._draw)
        m.addAction("그림 파일(서명·도장 사진)에서 가져오기…", self._import)
        if signs:
            sub = m.addMenu("보관한 그림 지우기")
            for p in signs[:12]:
                pm = QPixmap(str(p))
                icon = QIcon(pm.scaled(96, 40, Qt.KeepAspectRatio, Qt.SmoothTransformation)) if not pm.isNull() else QIcon()
                a = sub.addAction(icon, "  지우기")
                a.triggered.connect(lambda _=False, q=p: self._remove(q))
        m.addSeparator()
        note = m.addAction("보관한 서명·도장은 이 컴퓨터에만 있어요")
        note.setEnabled(False)

    def _draw(self):
        dlg = SignPad(self.window())
        if dlg.exec() == QDialog.Accepted and dlg.saved:
            self.ann.start_place(dlg.saved)

    def _import(self):
        src, _ = QFileDialog.getOpenFileName(self.window(), "서명·도장 그림 고르기", "",
                                             "그림 (*.png *.jpg *.jpeg *.bmp *.gif *.webp)")
        if not src:
            return
        try:
            out = import_sign_image(src)
        except Exception as e:
            QMessageBox.warning(self.window(), APP_NAME, f"그림을 가져오지 못했어요.\n\n({e})")
            return
        self.ann.start_place(out)

    def _remove(self, p: Path):
        if QMessageBox.question(self.window(), APP_NAME, "이 그림을 보관함에서 지울까요?\n(이미 찍은 PDF에는 그대로 남아요)") \
                == QMessageBox.Yes:
            try:
                p.unlink()
            except OSError:
                pass
