"""PDF 보기 창 — 가볍게 열어 보고, 확대·축소하고, 찾고, 인쇄한다.

버벅이지 않게 하는 방법
- 쪽마다 위젯을 만들지 않고 한 화면(QAbstractScrollArea)에 직접 그린다.
- 화면에 보이는 쪽(과 바로 앞뒤 쪽)만, 그때 크기에 맞춰 한 번에 한 쪽씩 그린다.
  한 쪽을 그린 뒤에는 화면 이벤트를 먼저 처리하므로 스크롤·확대가 멈추지 않는다.
- 확대·축소하는 동안에는 이미 그린 그림을 늘려 보여 주고, 손을 멈추면 또렷하게 다시 그린다.
- 그린 그림은 정해 둔 용량까지만 기억하고 오래된 것부터 버린다.
- 쪽 그림 목록도 보이는 것만 작게 그린다. 글자 찾기도 조금씩 나눠서 한다.
"""
from __future__ import annotations

import bisect
import os
import time
from collections import OrderedDict
from pathlib import Path

import pymupdf as fitz
from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSettings, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QIcon, QImage, QKeySequence, QPainter, QPixmap, QShortcut,
                           QTransform)
from PySide6.QtWidgets import (QAbstractItemView, QAbstractScrollArea, QApplication, QComboBox,
                               QFileDialog, QFrame, QHBoxLayout, QInputDialog, QLabel, QLayout, QLineEdit,
                               QListWidget, QListWidgetItem, QMenu, QMessageBox, QProgressDialog,
                               QPushButton, QSplitter, QToolButton, QVBoxLayout, QWidget)

APP_NAME = "SkonPDF"
PX_PER_PT = 96 / 72          # 100%일 때 1pt를 화면 몇 px로 볼지
ZOOM_STEPS = [0.25, 0.33, 0.5, 0.67, 0.75, 0.9, 1.0, 1.1, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0, 4.0, 5.0]
GAP, MARGIN = 14, 18
CACHE_BYTES = 160 * 1024 * 1024
MAX_SIDE = 6000              # 너무 크게 확대했을 때는 이 크기까지만 그리고 늘려 보인다
THUMB_W, THUMB_H = 118, 150
SEND_TARGETS = [("redact", "개인정보 가리기"), ("paste", "한글에 붙여넣기"),
                ("organize", "페이지 정리"), ("ocr", "글자 인식(OCR)")]


def _pix_to_qpixmap(pix: "fitz.Pixmap", dpr: float) -> QPixmap:
    img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888).copy()
    pm = QPixmap.fromImage(img)
    pm.setDevicePixelRatio(dpr)
    return pm


def open_document(path: str, parent=None) -> "fitz.Document | None":
    """PDF를 연다. 암호가 걸려 있으면 물어본다. 못 열면 안내하고 None."""
    try:
        doc = fitz.open(path)
    except Exception as e:
        QMessageBox.warning(parent, APP_NAME, f"PDF를 열지 못했어요.\n{Path(path).name}\n\n({e})")
        return None
    if not doc.is_pdf:
        doc.close()
        QMessageBox.warning(parent, APP_NAME, "PDF 파일만 열 수 있어요.")
        return None
    tries = 0
    while doc.needs_pass:
        pw, ok = QInputDialog.getText(parent, APP_NAME,
                                      ("암호가 맞지 않아요. 다시 넣어 주세요." if tries else
                                       f"'{Path(path).name}'은(는) 암호가 걸려 있어요. 여는 암호를 넣어 주세요."),
                                      QLineEdit.Password)
        if not ok:
            doc.close()
            return None
        doc.authenticate(pw)
        tries += 1
    if doc.page_count == 0:
        doc.close()
        QMessageBox.warning(parent, APP_NAME, "쪽이 하나도 없는 PDF예요.")
        return None
    return doc


# ───────────────────────────── 쪽 화면 ─────────────────────────────

class PagesView(QAbstractScrollArea):
    """모든 쪽을 위아래로 이어 보여 주는 화면. 보이는 쪽만 그린다."""
    page_changed = Signal(int)
    zoom_changed = Signal(float)
    menu_requested = Signal(int, QPoint)        # 오른쪽 단추를 누른 쪽, 화면 위치

    def __init__(self):
        super().__init__()
        self.setObjectName("pagesView")
        self.setFrameShape(QFrame.NoFrame)
        self.viewport().setStyleSheet("background: #e5e7eb;")
        self.viewport().setCursor(Qt.OpenHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.doc: fitz.Document | None = None
        self.sizes: list[tuple[float, float]] = []   # 쪽 크기(pt, 보이는 방향)
        self.zoom = 1.0
        self.fit = "width"                           # "width" | "page" | None
        self.rot = 0                                 # 보기만 돌리기(파일은 그대로)
        self.tops: list[int] = []
        self.dims: list[tuple[int, int]] = []        # 화면 크기(논리 px)
        self.total_h = self.max_w = 0
        self.cache: OrderedDict = OrderedDict()      # (pno, scale, rot) -> QPixmap
        self.cache_bytes = 0
        self.best: dict[int, tuple] = {}             # pno -> 가장 최근 그린 키(확대 중 임시로 늘려 보이기)
        self.hits: dict[int, list] = {}              # pno -> [화면 좌표로 바꾸기 전 사각형(보이는 방향 pt)]
        self.current_hit: tuple | None = None        # (pno, idx)
        self.cur = 0
        self._want: list[int] = []
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(0)
        self._timer.timeout.connect(self._render_next)
        self._settle = QTimer(self)                  # 확대 멈춘 뒤 또렷하게
        self._settle.setSingleShot(True)
        self._settle.setInterval(120)
        self._settle.timeout.connect(self._schedule)
        self._drag: QPoint | None = None
        self.verticalScrollBar().valueChanged.connect(self._scrolled)
        self.horizontalScrollBar().valueChanged.connect(lambda _: self.viewport().update())
        self.verticalScrollBar().setSingleStep(40)
        self.horizontalScrollBar().setSingleStep(40)

    # ── 문서 ──
    def set_document(self, doc: "fitz.Document | None"):
        self.doc = doc
        self.cache.clear()
        self.cache_bytes = 0
        self.best.clear()
        self.hits.clear()
        self.current_hit = None
        self.rot = 0
        self.cur = 0
        self.sizes = [(doc[i].rect.width, doc[i].rect.height) for i in range(doc.page_count)] if doc else []
        self.relayout(keep=False)
        self.verticalScrollBar().setValue(0)
        self.page_changed.emit(0)

    def page_count(self) -> int:
        return len(self.sizes)

    # ── 배치 ──
    def _dpr(self) -> float:
        return self.devicePixelRatioF() or 1.0

    def _fit_zoom(self) -> float:
        if not self.sizes:
            return 1.0
        vw = max(100, self.viewport().width() - 2 * MARGIN)
        vh = max(100, self.viewport().height() - 2 * MARGIN)
        swap = self.rot in (90, 270)
        w, h = self.sizes[min(self.cur, len(self.sizes) - 1)]
        if swap:
            w, h = h, w
        widths = sorted((s[1] if swap else s[0]) for s in self.sizes)
        usual = widths[len(widths) // 2]            # 대부분 쪽의 너비에 맞춘다(가로 쪽이 한두 장 섞여도)
        zw = vw / (usual * PX_PER_PT)
        if self.fit == "page":
            return max(0.1, min(zw, vh / (h * PX_PER_PT), vw / (w * PX_PER_PT)))
        return max(0.1, zw)

    def relayout(self, keep: bool = True, anchor: QPointF | None = None):
        """쪽 위치를 다시 계산한다. keep이면 보고 있던 곳(또는 anchor 지점)을 그대로 둔다."""
        old = self._doc_point(anchor) if keep and self.tops else None
        at_top = self.verticalScrollBar().value() == 0 and anchor is None
        if self.fit:
            self.zoom = self._fit_zoom()
        s = self.zoom * PX_PER_PT
        swap = self.rot in (90, 270)
        self.tops, self.dims = [], []
        y = MARGIN
        mw = 0
        for w, h in self.sizes:
            if swap:
                w, h = h, w
            dw, dh = max(1, round(w * s)), max(1, round(h * s))
            self.tops.append(y)
            self.dims.append((dw, dh))
            y += dh + GAP
            mw = max(mw, dw)
        self.total_h = y - GAP + MARGIN if self.sizes else 0
        self.max_w = mw + 2 * MARGIN
        self._update_bars()
        if old is not None:
            self._restore_point(old, anchor)
            if at_top:                      # 맨 위에서 보고 있었으면 맨 위 그대로
                self.verticalScrollBar().setValue(0)
        self.zoom_changed.emit(self.zoom)
        self.viewport().update()
        self._settle.start()

    def _update_bars(self):
        vs, hs = self.verticalScrollBar(), self.horizontalScrollBar()
        vs.setRange(0, max(0, self.total_h - self.viewport().height()))
        vs.setPageStep(self.viewport().height())
        hs.setRange(0, max(0, self.max_w - self.viewport().width()))
        hs.setPageStep(self.viewport().width())

    def _page_x(self, pno: int) -> int:
        vw = self.viewport().width()
        if self.max_w <= vw:
            return (vw - self.dims[pno][0]) // 2
        return MARGIN + (self.max_w - 2 * MARGIN - self.dims[pno][0]) // 2 - self.horizontalScrollBar().value()

    def _doc_point(self, anchor: QPointF | None):
        """화면의 한 점(없으면 화면 가운데 위쪽)을 (쪽, 쪽 안 가로 비율, 세로 비율)로."""
        if not self.tops:
            return None
        vp = anchor or QPointF(self.viewport().width() / 2, self.viewport().height() * 0.3)
        y = vp.y() + self.verticalScrollBar().value()
        i = max(0, bisect.bisect_right(self.tops, y) - 1)
        dw, dh = self.dims[i]
        fx = (vp.x() - self._page_x(i)) / dw
        fy = (y - self.tops[i]) / dh
        return i, fx, fy

    def _restore_point(self, old, anchor: QPointF | None):
        i, fx, fy = old
        i = min(i, len(self.tops) - 1)
        vp = anchor or QPointF(self.viewport().width() / 2, self.viewport().height() * 0.3)
        dw, dh = self.dims[i]
        self.verticalScrollBar().setValue(round(self.tops[i] + fy * dh - vp.y()))
        if self.max_w > self.viewport().width():
            cur_x = self._page_x(i) + self.horizontalScrollBar().value()
            self.horizontalScrollBar().setValue(round(cur_x + fx * dw - vp.x()))

    # ── 확대·축소·돌리기 ──
    def set_zoom(self, z: float, anchor: QPointF | None = None):
        self.fit = None
        self.zoom = max(0.1, min(8.0, z))
        self.relayout(anchor=anchor)

    def step_zoom(self, d: int, anchor: QPointF | None = None):
        z = self.zoom
        if d > 0:
            nz = next((s for s in ZOOM_STEPS if s > z + 0.005), ZOOM_STEPS[-1])
        else:
            nz = next((s for s in reversed(ZOOM_STEPS) if s < z - 0.005), ZOOM_STEPS[0])
        self.set_zoom(nz, anchor)

    def set_fit(self, mode: str):
        self.fit = mode
        self.relayout()
        if mode == "page":
            self.go_to(self.cur)

    def rotate_view(self, d: int):
        self.rot = (self.rot + d) % 360
        self.relayout()

    # ── 쪽 이동 ──
    def go_to(self, pno: int, frac_y: float = 0.0):
        if not self.tops:
            return
        pno = max(0, min(pno, len(self.tops) - 1))
        y = self.tops[pno] + frac_y * self.dims[pno][1] - (MARGIN if frac_y == 0 else self.viewport().height() * 0.35)
        self.verticalScrollBar().setValue(round(y))
        self._set_cur(pno)

    def _visible_range(self) -> tuple[int, int]:
        if not self.tops:
            return 0, -1
        top = self.verticalScrollBar().value()
        bot = top + self.viewport().height()
        a = max(0, bisect.bisect_right(self.tops, top) - 1)
        b = max(a, bisect.bisect_right(self.tops, bot) - 1)
        return a, min(b, len(self.tops) - 1)

    def _set_cur(self, pno: int):
        if pno != self.cur:
            self.cur = pno
            self.page_changed.emit(pno)

    def _scrolled(self, _=None):
        if self.tops:
            vs = self.verticalScrollBar()
            if vs.maximum() > 0 and vs.value() >= vs.maximum():
                self._set_cur(self._visible_range()[1])   # 맨 끝까지 내리면 마지막 쪽
            else:
                y = vs.value() + self.viewport().height() * 0.35
                self._set_cur(max(0, bisect.bisect_right(self.tops, y) - 1))
        self.viewport().update()
        self._schedule()

    # ── 그리기 ──
    def _key(self, pno: int):
        dpr = self._dpr()
        s = self.zoom * PX_PER_PT * dpr
        w, h = self.dims[pno]
        big = max(w, h) * dpr
        if big > MAX_SIDE:
            s *= MAX_SIDE / big
        return pno, round(s, 4), self.rot

    def _schedule(self):
        a, b = self._visible_range()
        if b < a:
            return
        order = list(range(a, b + 1))
        for extra in (b + 1, a - 1, b + 2):           # 바로 다음·앞 쪽은 미리
            if 0 <= extra < len(self.tops):
                order.append(extra)
        self._want = [p for p in order if self._key(p) not in self.cache]
        if self._want and not self._timer.isActive():
            self._timer.start()

    def _render_next(self):
        if not self.doc or not self._want:
            return
        t0 = time.perf_counter()
        while self._want and time.perf_counter() - t0 < 0.025:
            pno = self._want.pop(0)
            key = self._key(pno)
            if key in self.cache:
                continue
            try:
                page = self.doc.load_page(pno)
                mat = fitz.Matrix(key[1], key[1]).prerotate(self.rot)
                pix = page.get_pixmap(matrix=mat, alpha=False, annots=True)
                pm = _pix_to_qpixmap(pix, self._dpr())
            except Exception:
                pm = None
            if pm is not None:
                self._remember(key, pm)
            self.viewport().update()
        if self._want:
            self._timer.start()

    def _remember(self, key, pm: QPixmap):
        n = pm.width() * pm.height() * 4
        self.cache[key] = pm
        self.cache_bytes += n
        self.best[key[0]] = key
        while self.cache_bytes > CACHE_BYTES and len(self.cache) > 1:
            k, old = self.cache.popitem(last=False)
            self.cache_bytes -= old.width() * old.height() * 4
            if self.best.get(k[0]) == k:
                del self.best[k[0]]

    def _lookup(self, pno: int):
        key = self._key(pno)
        pm = self.cache.get(key)
        if pm is not None:
            self.cache.move_to_end(key)
            return pm, True
        k = self.best.get(pno)
        if k is not None and k[2] == self.rot and k in self.cache:
            return self.cache[k], False
        return None, False

    def page_rect(self, pno: int) -> QRect:
        dw, dh = self.dims[pno]
        return QRect(self._page_x(pno), self.tops[pno] - self.verticalScrollBar().value(), dw, dh)

    def _to_view(self, pno: int, r: "fitz.Rect") -> QRectF:
        """쪽의 사각형(보이는 방향 pt)을 화면 좌표로."""
        w, h = self.sizes[pno]
        s = self.zoom * PX_PER_PT
        m = fitz.Matrix(s, s).prerotate(self.rot)
        box = fitz.Rect(0, 0, w, h) * m
        q = fitz.Rect(r) * m
        pr = self.page_rect(pno)
        return QRectF(pr.x() + q.x0 - box.x0, pr.y() + q.y0 - box.y0, q.width, q.height)

    def paintEvent(self, e):
        p = QPainter(self.viewport())
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        a, b = self._visible_range()
        for pno in range(a, b + 1):
            r = self.page_rect(pno)
            p.fillRect(r.translated(2, 3), QColor(0, 0, 0, 40))
            p.fillRect(r, Qt.white)
            pm, exact = self._lookup(pno)
            if pm is not None:
                p.drawPixmap(r, pm)
            else:
                p.setPen(QColor("#94a3b8"))
                p.drawText(r, Qt.AlignCenter, f"{pno + 1}쪽")
            for i, hr in enumerate(self.hits.get(pno, ())):
                cur = self.current_hit == (pno, i)
                p.fillRect(self._to_view(pno, hr).adjusted(-1, -1, 1, 1),
                           QColor(249, 115, 22, 120) if cur else QColor(250, 204, 21, 110))
        p.end()

    # ── 마우스·크기 ──
    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.fit and self.sizes:
            self.relayout()
        else:
            self._update_bars()
            self._schedule()

    def wheelEvent(self, e):
        if e.modifiers() & Qt.ControlModifier:
            d = e.angleDelta().y()
            if d:
                self.step_zoom(1 if d > 0 else -1, e.position())
            e.accept()
            return
        super().wheelEvent(e)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._drag = e.position().toPoint()
            self.viewport().setCursor(Qt.ClosedHandCursor)
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._drag is not None:
            pt = e.position().toPoint()
            d = pt - self._drag
            self._drag = pt
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - d.x())
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - d.y())
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        self._drag = None
        self.viewport().setCursor(Qt.OpenHandCursor)
        super().mouseReleaseEvent(e)

    def contextMenuEvent(self, e):
        if not self.tops:
            return
        y = e.pos().y() + self.verticalScrollBar().value()
        pno = max(0, bisect.bisect_right(self.tops, y) - 1)
        self.menu_requested.emit(pno, e.globalPos())

    def keyPressEvent(self, e):
        k = e.key()
        if k in (Qt.Key_PageDown, Qt.Key_Space) and not e.modifiers() & Qt.ShiftModifier:
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() + int(self.viewport().height() * 0.9))
        elif k == Qt.Key_PageUp or (k == Qt.Key_Space and e.modifiers() & Qt.ShiftModifier):
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - int(self.viewport().height() * 0.9))
        elif k == Qt.Key_Home:
            self.go_to(0)
        elif k == Qt.Key_End:
            self.go_to(self.page_count() - 1)
        elif k == Qt.Key_Right and self.max_w <= self.viewport().width():
            self.go_to(self.cur + 1)
        elif k == Qt.Key_Left and self.max_w <= self.viewport().width():
            self.go_to(self.cur - 1)
        else:
            super().keyPressEvent(e)


# ───────────────────────────── 인쇄 ─────────────────────────────

def print_document(parent, doc: "fitz.Document", current: int, title: str, only: bool = False) -> str | None:
    """인쇄 창을 띄워 고른 쪽을 인쇄한다. only면 지금 쪽만 고른 채로 연다. 결과 안내 문구(취소면 None)."""
    from PySide6.QtPrintSupport import QAbstractPrintDialog, QPrintDialog, QPrinter
    printer = QPrinter(QPrinter.HighResolution)
    printer.setDocName(title)
    n = doc.page_count
    printer.setFromTo(1, n)
    if only:
        printer.setPrintRange(QPrinter.CurrentPage)
    dlg = QPrintDialog(printer, parent)
    dlg.setWindowTitle(f"{APP_NAME} — 인쇄")
    dlg.setOptions(QAbstractPrintDialog.PrintPageRange | QAbstractPrintDialog.PrintCurrentPage
                   | QAbstractPrintDialog.PrintToFile | QAbstractPrintDialog.PrintShowPageSize
                   | QAbstractPrintDialog.PrintCollateCopies)
    dlg.setMinMax(1, n)
    if dlg.exec() != QPrintDialog.Accepted:
        return None
    return print_pages(parent, doc, printer, pages_from_printer(printer, n, current))


def pages_from_printer(printer, n: int, current: int) -> list[int]:
    from PySide6.QtPrintSupport import QPrinter
    rng = printer.printRange()
    if rng == QPrinter.CurrentPage:
        return [current]
    if rng == QPrinter.PageRange and printer.fromPage() > 0:
        a, b = printer.fromPage(), printer.toPage() or n
        return list(range(max(1, a) - 1, min(n, b)))
    return list(range(n))


def print_pages(parent, doc, printer, pages: list[int]) -> str:
    """쪽마다 프린터 해상도(최대 300dpi)로 그려 용지에 맞춰 찍는다. 가로 쪽은 용지 방향에 맞게 돌린다."""
    dpi = max(150, min(300, printer.resolution()))
    prog = QProgressDialog("인쇄할 쪽을 준비하는 중…", "취소", 0, len(pages), parent)
    prog.setWindowTitle(APP_NAME)
    prog.setWindowModality(Qt.WindowModal)
    prog.setMinimumDuration(300)
    painter = QPainter()
    if not painter.begin(printer):
        prog.close()
        raise RuntimeError("프린터를 시작하지 못했어요. 프린터가 켜져 있는지 확인해 주세요.")
    try:
        for i, pno in enumerate(pages):
            if prog.wasCanceled():
                printer.abort()
                return "인쇄를 취소했어요."
            prog.setValue(i)
            prog.setLabelText(f"{i + 1}/{len(pages)}쪽 보내는 중…")
            QApplication.processEvents()
            if i:
                printer.newPage()
            page = doc.load_page(pno)
            pix = page.get_pixmap(matrix=fitz.Matrix(dpi / 72, dpi / 72), alpha=False, annots=True)
            img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888).copy()
            area = painter.viewport()
            if (img.width() > img.height()) != (area.width() > area.height()) and img.width() != img.height():
                img = img.transformed(QTransform().rotate(90))
            sz = img.size().scaled(area.size(), Qt.KeepAspectRatio)
            target = QRect(area.x() + (area.width() - sz.width()) // 2,
                           area.y() + (area.height() - sz.height()) // 2, sz.width(), sz.height())
            painter.drawImage(target, img)
        prog.setValue(len(pages))
    finally:
        painter.end()
        prog.close()
    return f"{len(pages)}쪽을 인쇄로 보냈어요."


# ───────────────────────────── 보기 창 ─────────────────────────────

class ViewerWindow(QWidget):
    """PDF 보기 전용 큰 창. 여러 개를 함께 띄울 수 있다."""
    send_to = Signal(str, str)          # (기능, 파일 경로)
    opened = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent, Qt.Window)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.setAcceptDrops(True)
        self.setMinimumSize(760, 520)
        self.setWindowTitle(f"{APP_NAME} — PDF 보기")
        self.setStyleSheet("ViewerWindow { background: #fff7fb; }")
        self.path: str | None = None
        self.doc: fitz.Document | None = None
        scr = QApplication.primaryScreen()
        if scr is not None:
            g = scr.availableGeometry()
            self.resize(int(g.width() * 0.9), int(g.height() * 0.9))

        v = QVBoxLayout(self)
        v.setSizeConstraint(QLayout.SetNoConstraint)   # 도구 줄이 길어도 창을 줄일 수 있게(좁으면 두 줄로)
        v.setContentsMargins(10, 8, 10, 8)
        v.setSpacing(6)
        v.addWidget(self._toolbar())

        self.split = QSplitter(Qt.Horizontal)
        self.thumbs = QListWidget()
        self.thumbs.setObjectName("thumbs")
        self.thumbs.setViewMode(QListWidget.IconMode)
        self.thumbs.setFlow(QListWidget.TopToBottom)
        self.thumbs.setWrapping(False)
        self.thumbs.setMovement(QListWidget.Static)
        self.thumbs.setResizeMode(QListWidget.Adjust)
        self.thumbs.setSpacing(4)
        self.thumbs.setIconSize(QSize(THUMB_W, THUMB_H))
        self.thumbs.setUniformItemSizes(True)
        self.thumbs.setSelectionMode(QAbstractItemView.SingleSelection)
        self.thumbs.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.thumbs.setMinimumWidth(170)
        self.thumbs.setMaximumWidth(260)
        self.thumbs.currentRowChanged.connect(self._thumb_clicked)
        self.thumbs.verticalScrollBar().valueChanged.connect(lambda _: self._thumb_timer.start())
        self.view = PagesView()
        self.view.page_changed.connect(self._page_changed)
        self.view.zoom_changed.connect(self._zoom_changed)
        self.view.menu_requested.connect(self._page_menu)
        self.split.addWidget(self.thumbs)
        self.split.addWidget(self.view)
        self.split.setStretchFactor(1, 1)
        self.split.setSizes([200, 1200])
        v.addWidget(self.split, 1)

        self.msg = QLabel("PDF 파일을 이 창에 끌어다 놓거나 '열기'를 누르세요.")
        self.msg.setObjectName("muted")
        v.addWidget(self.msg)

        self._thumb_timer = QTimer(self)
        self._thumb_timer.setSingleShot(True)
        self._thumb_timer.setInterval(30)
        self._thumb_timer.timeout.connect(self._render_thumbs)
        self._thumb_done: set[int] = set()
        self._search_timer = QTimer(self)
        self._search_timer.setInterval(0)
        self._search_timer.timeout.connect(self._search_step)
        self._search_q = ""
        self._search_next = 0
        self._hit_list: list[tuple[int, int]] = []
        self._want_hit = False

        for seq, fn in [(QKeySequence.Find, self._focus_search), (QKeySequence.Print, self.print_doc),
                        (QKeySequence.Open, self.open_dialog), (QKeySequence.ZoomIn, lambda: self.view.step_zoom(1)),
                        ("Ctrl+=", lambda: self.view.step_zoom(1)), (QKeySequence.ZoomOut, lambda: self.view.step_zoom(-1)),
                        ("Ctrl+0", lambda: self.view.set_fit("width")), ("F11", self.toggle_full),
                        ("F3", lambda: self.find_step(1)), ("Shift+F3", lambda: self.find_step(-1)),
                        ("Ctrl+W", self.close)]:
            QShortcut(QKeySequence(seq), self, activated=fn)
        QShortcut(QKeySequence(Qt.Key_Escape), self, activated=self._escape)
        self._set_enabled(False)

    # ── 도구 줄 ──
    def _btn(self, text: str, tip: str, fn, name="small") -> QPushButton:
        b = QPushButton(text)
        b.setObjectName(name)
        b.setToolTip(tip)
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(fn)
        return b

    def _toolbar(self) -> QWidget:
        """도구 줄. 창이 좁으면 오른쪽 묶음(찾기·인쇄 등)이 둘째 줄로 내려간다."""
        bar = QFrame()
        bar.setObjectName("card")
        rows = QVBoxLayout(bar)
        rows.setContentsMargins(10, 6, 10, 6)
        rows.setSpacing(6)
        self._row1, self._row2 = QHBoxLayout(), QHBoxLayout()
        rows.addLayout(self._row1)
        rows.addLayout(self._row2)

        left = QWidget()
        h = QHBoxLayout(left)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(6)
        h.addWidget(self._btn("열기", "다른 PDF 열기 (Ctrl+O)", self.open_dialog, "ghost"))
        self.side_btn = self._btn("쪽 목록", "왼쪽 쪽 그림 목록 보이기·숨기기", self._toggle_side)
        h.addWidget(self.side_btn)
        h.addSpacing(6)
        self.prev_btn = self._btn("◀", "앞 쪽 (←, PageUp)", lambda: self.view.go_to(self.view.cur - 1))
        self.page_edit = QLineEdit("")
        self.page_edit.setFixedWidth(56)
        self.page_edit.setAlignment(Qt.AlignCenter)
        self.page_edit.setToolTip("쪽 번호를 넣고 Enter")
        self.page_edit.returnPressed.connect(self._jump)
        self.page_total = QLabel("/ 0")
        self.next_btn = self._btn("▶", "다음 쪽 (→, PageDown)", lambda: self.view.go_to(self.view.cur + 1))
        for w in (self.prev_btn, self.page_edit, self.page_total, self.next_btn):
            h.addWidget(w)
        h.addSpacing(6)
        self.zout_btn = self._btn("－", "축소 (Ctrl -, Ctrl+휠)", lambda: self.view.step_zoom(-1))
        self.zoom_box = QComboBox()
        self.zoom_box.setEditable(True)
        self.zoom_box.setFixedWidth(112)
        self.zoom_box.addItems(["너비 맞춤", "쪽 맞춤"] + [f"{round(z * 100)}%" for z in ZOOM_STEPS])
        self.zoom_box.setInsertPolicy(QComboBox.NoInsert)
        self.zoom_box.activated.connect(lambda _: self._zoom_chosen(self.zoom_box.currentText()))
        self.zoom_box.lineEdit().returnPressed.connect(lambda: self._zoom_chosen(self.zoom_box.currentText()))
        self.zin_btn = self._btn("＋", "확대 (Ctrl +, Ctrl+휠)", lambda: self.view.step_zoom(1))
        self.rot_btn = self._btn("↻ 돌려 보기", "보기만 90° 돌리기(파일은 그대로)", lambda: self.view.rotate_view(90))
        for w in (self.zout_btn, self.zoom_box, self.zin_btn, self.rot_btn):
            h.addWidget(w)

        right = QWidget()
        h = QHBoxLayout(right)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(6)
        self.find_edit = QLineEdit()
        self.find_edit.setPlaceholderText("글자 찾기 (Ctrl+F)")
        self.find_edit.setClearButtonEnabled(True)
        self.find_edit.setFixedWidth(170)
        self.find_edit.returnPressed.connect(self._find_enter)
        self.find_edit.textChanged.connect(lambda _: self._clear_search())
        self.fprev_btn = self._btn("▲", "앞에서 찾기 (Shift+F3)", lambda: self.find_step(-1))
        self.fnext_btn = self._btn("▼", "다음 찾기 (F3, Enter)", lambda: self.find_step(1))
        self.find_lbl = QLabel("")
        self.find_lbl.setObjectName("muted")
        self.find_lbl.setMinimumWidth(64)
        for w in (self.find_edit, self.fprev_btn, self.fnext_btn, self.find_lbl):
            h.addWidget(w)
        h.addStretch()
        self.full_btn = self._btn("전체 화면", "화면 가득 보기 (F11, 나갈 때 Esc)", self.toggle_full)
        h.addWidget(self.full_btn)
        self.send_btn = QToolButton()
        self.send_btn.setText("다른 기능으로 ▾")
        self.send_btn.setToolTip("지금 보는 PDF를 다른 기능으로 바로 보내기")
        self.send_btn.setPopupMode(QToolButton.InstantPopup)
        self.send_btn.setCursor(Qt.PointingHandCursor)
        self.send_btn.setStyleSheet("QToolButton { background: white; color: #db2777; border: 1px solid #f9a8d4;"
                                    " border-radius: 10px; padding: 7px 12px; font-weight: 700; }"
                                    " QToolButton::menu-indicator { image: none; width: 0; }")
        menu = QMenu(self.send_btn)
        for key, label in SEND_TARGETS:
            menu.addAction(label, lambda k=key: self._send(k))
        self.send_btn.setMenu(menu)
        h.addWidget(self.send_btn)
        self.print_btn = self._btn("인쇄", "인쇄 (Ctrl+P)", self.print_doc, "primary")
        self.print_btn.setStyleSheet("padding: 7px 22px;")
        h.addWidget(self.print_btn)

        self._left, self._right = left, right
        self._row1.addWidget(left)
        self._row1.addStretch()
        self._row1.addWidget(right)
        self._two_rows = False
        return bar

    def resizeEvent(self, e):
        super().resizeEvent(e)
        need = self._left.sizeHint().width() + self._right.sizeHint().width() + 60
        two = self.width() < need
        if two != self._two_rows:
            self._two_rows = two
            (self._row1 if two else self._row2).removeWidget(self._right)
            (self._row2 if two else self._row1).addWidget(self._right)

    def _set_enabled(self, on: bool):
        for w in (self.prev_btn, self.page_edit, self.next_btn, self.zout_btn, self.zoom_box, self.zin_btn,
                  self.rot_btn, self.find_edit, self.fprev_btn, self.fnext_btn, self.send_btn, self.print_btn,
                  self.side_btn, self.full_btn):
            w.setEnabled(on)

    # ── 열기 ──
    def open_dialog(self):
        start = str(Path(self.path).parent) if self.path else str(Path.home())
        f, _ = QFileDialog.getOpenFileName(self, "PDF 열기", start, "PDF 파일 (*.pdf)")
        if f:
            self.open_file(f)

    def open_file(self, path: str) -> bool:
        doc = open_document(path, self)
        if doc is None:
            return False
        if self.doc is not None:
            self.doc.close()
        self.doc, self.path = doc, str(path)
        self._clear_search()
        self.view.set_document(doc)
        self.view.fit = "width"
        self.view.relayout(keep=False)
        if self.view.zoom > 1.5:          # 큰 화면에서는 너무 커지지 않게 150%로 시작
            self.view.set_zoom(1.5)
            self.view.verticalScrollBar().setValue(0)
        self._fill_thumbs()
        n = doc.page_count
        self.page_total.setText(f"/ {n}")
        self.setWindowTitle(f"{Path(path).name} — {APP_NAME}")
        self.msg.setText(f"{Path(path).name} · {n}쪽 · Ctrl+휠로 확대·축소, 끌어서 옮기기, F11 전체 화면")
        self._set_enabled(True)
        self._page_changed(0)
        remember_recent(self.path)
        self.opened.emit(self.path)
        return True

    def dragEnterEvent(self, e):
        if any(u.toLocalFile().lower().endswith(".pdf") for u in e.mimeData().urls()):
            e.acceptProposedAction()

    def dropEvent(self, e):
        for u in e.mimeData().urls():
            f = u.toLocalFile()
            if f.lower().endswith(".pdf"):
                self.open_file(f)
                break

    def closeEvent(self, e):
        self._search_timer.stop()
        self._thumb_timer.stop()
        self.view._timer.stop()
        self.view.set_document(None)
        if self.doc is not None:
            self.doc.close()
            self.doc = None
        super().closeEvent(e)

    # ── 쪽 그림 목록 ──
    def _fill_thumbs(self):
        self.thumbs.blockSignals(True)
        self.thumbs.clear()
        self._thumb_done = set()
        blank = QPixmap(THUMB_W, THUMB_H)
        blank.fill(QColor("#f1f5f9"))
        ic = QIcon(blank)
        ic.addPixmap(blank, QIcon.Selected)
        for i in range(self.doc.page_count):
            it = QListWidgetItem(ic, f"{i + 1}")
            it.setTextAlignment(Qt.AlignCenter)
            self.thumbs.addItem(it)
        self.thumbs.blockSignals(False)
        self._thumb_timer.start()

    def _render_thumbs(self):
        if not self.doc or not self.thumbs.isVisible():
            return
        vp = self.thumbs.viewport().rect()
        first = self.thumbs.indexAt(vp.topLeft() + QPoint(5, 5)).row()
        last = self.thumbs.indexAt(vp.bottomLeft() + QPoint(5, -5)).row()
        if first < 0:
            first = 0
        if last < 0:
            last = min(self.thumbs.count() - 1, first + 8)
        dpr = self.devicePixelRatioF() or 1.0
        t0 = time.perf_counter()
        for i in range(first, last + 2):
            if i >= self.thumbs.count() or i in self._thumb_done:
                continue
            if time.perf_counter() - t0 > 0.03:
                self._thumb_timer.start()
                return
            try:
                page = self.doc.load_page(i)
                r = page.rect
                z = min(THUMB_W / r.width, THUMB_H / r.height) * dpr
                pm = _pix_to_qpixmap(page.get_pixmap(matrix=fitz.Matrix(z, z), alpha=False), dpr)
                icon = QIcon(pm)
                icon.addPixmap(pm, QIcon.Selected)   # 고른 쪽 그림이 파랗게 덮이지 않게
                self.thumbs.item(i).setIcon(icon)
            except Exception:
                pass
            self._thumb_done.add(i)

    def _toggle_side(self):
        self.thumbs.setVisible(not self.thumbs.isVisible())
        if self.thumbs.isVisible():
            self._thumb_timer.start()

    def _thumb_clicked(self, row: int):
        if row >= 0 and row != self.view.cur:
            self.view.go_to(row)

    # ── 쪽·확대 표시 ──
    def _page_changed(self, pno: int):
        self.page_edit.setText(str(pno + 1))
        if self.thumbs.currentRow() != pno:
            self.thumbs.blockSignals(True)
            self.thumbs.setCurrentRow(pno)
            self.thumbs.blockSignals(False)
            self.thumbs.scrollToItem(self.thumbs.item(pno), QAbstractItemView.EnsureVisible)

    def _zoom_changed(self, z: float):
        if self.zoom_box.lineEdit().hasFocus():
            return
        txt = {"width": "너비 맞춤", "page": "쪽 맞춤"}.get(self.view.fit or "", f"{round(z * 100)}%")
        self.zoom_box.setEditText(txt)

    def _zoom_chosen(self, text: str):
        t = text.strip()
        if t.startswith("너비"):
            self.view.set_fit("width")
        elif t.startswith("쪽"):
            self.view.set_fit("page")
        else:
            try:
                z = float(t.replace("%", "").strip()) / 100
            except ValueError:
                self._zoom_changed(self.view.zoom)
                return
            self.view.set_zoom(z)
        self.view.setFocus()

    def _jump(self):
        try:
            self.view.go_to(int(self.page_edit.text().strip()) - 1)
        except ValueError:
            pass
        self.view.setFocus()

    # ── 찾기 ──
    def _focus_search(self):
        self.find_edit.setFocus()
        self.find_edit.selectAll()

    def _clear_search(self):
        self._search_timer.stop()
        self._search_q = ""
        self._hit_list = []
        self.view.hits = {}
        self.view.current_hit = None
        self.find_lbl.setText("")
        self.view.viewport().update()

    def _find_enter(self):
        q = self.find_edit.text().strip()
        if not q or not self.doc:
            return
        if q != self._search_q:
            self._clear_search()
            self._search_q = q
            self._search_next = 0
            self._want_hit = True
            self.find_lbl.setText("찾는 중…")
            self._search_timer.start()
        else:
            mods = QApplication.keyboardModifiers()
            self.find_step(-1 if mods & Qt.ShiftModifier else 1)

    def _search_step(self):
        t0 = time.perf_counter()
        n = self.doc.page_count if self.doc else 0
        while self._search_next < n and time.perf_counter() - t0 < 0.02:
            pno = self._search_next
            self._search_next += 1
            try:
                page = self.doc.load_page(pno)
                rects = page.search_for(self._search_q)
                if rects and page.rotation:
                    rects = [r * page.rotation_matrix for r in rects]
            except Exception:
                rects = []
            if rects:
                self.view.hits[pno] = rects
                self._hit_list.extend((pno, i) for i in range(len(rects)))
                if self._want_hit and pno >= self.view.cur:
                    self._want_hit = False
                    self._show_hit(len(self._hit_list) - len(rects))
        done = self._search_next >= n
        if done:
            self._search_timer.stop()
            if self._want_hit and self._hit_list:
                self._want_hit = False
                self._show_hit(0)
        self._update_find_label(done)
        self.view.viewport().update()

    def _update_find_label(self, done: bool = True):
        total = len(self._hit_list)
        if not total:
            self.find_lbl.setText("없어요" if done else f"찾는 중… {self._search_next}쪽")
            return
        idx = self._hit_list.index(self.view.current_hit) + 1 if self.view.current_hit in self._hit_list else 0
        self.find_lbl.setText(f"{idx}/{total}" + ("" if done else "…"))

    def _show_hit(self, i: int):
        if not self._hit_list:
            return
        i %= len(self._hit_list)
        pno, k = self._hit_list[i]
        self.view.current_hit = (pno, k)
        r = self.view._to_view(pno, self.view.hits[pno][k])
        vs = self.view.verticalScrollBar()
        y = vs.value() + r.center().y()
        if not (vs.value() + 40 < y < vs.value() + self.view.viewport().height() - 40):
            vs.setValue(round(y - self.view.viewport().height() * 0.35))
        hs = self.view.horizontalScrollBar()
        if hs.maximum() > 0:
            x = hs.value() + r.center().x()
            if not (hs.value() < x < hs.value() + self.view.viewport().width()):
                hs.setValue(round(x - self.view.viewport().width() / 2))
        self.view._set_cur(pno)
        self.view.viewport().update()
        self._update_find_label(self._search_next >= (self.doc.page_count if self.doc else 0))

    def find_step(self, d: int):
        if not self._search_q:
            self._find_enter()
            return
        if not self._hit_list:
            return
        cur = self.view.current_hit
        if cur in self._hit_list:
            self._show_hit(self._hit_list.index(cur) + d)
        else:
            self._show_hit(0 if d > 0 else -1)

    # ── 그 밖 ──
    def print_doc(self, only: int | None = None):
        if not self.doc:
            return
        try:
            res = print_document(self, self.doc, self.view.cur if only is None else only,
                                 Path(self.path).name, only=only is not None)
        except Exception as e:
            QMessageBox.warning(self, APP_NAME, f"인쇄하지 못했어요.\n\n{e}")
            return
        if res:
            self.msg.setText(res)

    def _page_menu(self, pno: int, pos: QPoint):
        m = QMenu(self)
        m.addAction(f"{pno + 1}쪽 글자 복사 (줄·표 정리해서)", lambda: self.copy_page_text(pno))
        m.addAction("끌어서 고른 부분만 복사하기…", lambda: self._send("paste"))
        m.addSeparator()
        m.addAction(f"{pno + 1}쪽만 인쇄…", lambda: self.print_doc(only=pno))
        m.exec(pos)

    def copy_page_text(self, pno: int) -> str:
        """한 쪽의 글을 한글에 붙이기 좋게(줄 이음·표는 칸 나눔) 정리해 복사한다."""
        from . import pastetext
        try:
            blocks, _ = pastetext.extract_region(self.path, pno, (0.0, 0.0, 1.0, 1.0))
            text = pastetext.to_text(blocks).strip()
        except Exception as e:
            QMessageBox.warning(self, APP_NAME, f"글자를 꺼내지 못했어요.\n\n({e})")
            return ""
        if not text:
            self.msg.setText(f"{pno + 1}쪽에는 복사할 글자가 없어요. 스캔한 PDF라면 '글자 인식(OCR)'을 먼저 해 주세요.")
            return ""
        QApplication.clipboard().setText(text.replace("\n", "\r\n") if os.name == "nt" else text)
        self.msg.setText(f"{pno + 1}쪽 글자({len(text)}자)를 복사했어요. 한글에서 Ctrl+V로 붙이면 됩니다.")
        return text

    def _send(self, key: str):
        if self.path:
            self.send_to.emit(key, self.path)

    def toggle_full(self):
        if self.isFullScreen():
            self.showMaximized()
            self.full_btn.setText("전체 화면")
        else:
            self.showFullScreen()
            self.full_btn.setText("전체 화면 끝내기")
        self.view.setFocus()

    def _escape(self):
        if self.find_edit.hasFocus() and self.find_edit.text():
            self.find_edit.clear()
            self.view.setFocus()
        elif self.isFullScreen():
            self.toggle_full()


# ───────────────────────────── 최근 파일 ─────────────────────────────

def recent_files() -> list[str]:
    v = QSettings("SkonPDF", "SkonPDF").value("viewer/recent", [])
    if isinstance(v, str):
        v = [v]
    return [p for p in (v or []) if Path(p).exists()]


def remember_recent(path: str):
    s = QSettings("SkonPDF", "SkonPDF")
    lst = [p for p in recent_files() if Path(p).resolve() != Path(path).resolve()]
    s.setValue("viewer/recent", [str(path)] + lst[:9])


def clear_recent():
    QSettings("SkonPDF", "SkonPDF").setValue("viewer/recent", [])
