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
from PySide6.QtGui import QColor, QIcon, QImage, QKeySequence, QPainter, QPixmap, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QAbstractScrollArea, QApplication, QComboBox, QTabWidget,
                               QTreeWidget, QTreeWidgetItem,
                               QFileDialog, QFrame, QHBoxLayout, QInputDialog, QLabel, QLayout, QLineEdit,
                               QListWidget, QListWidgetItem, QMenu, QMessageBox,
                               QPushButton, QSplitter, QStyle, QToolButton, QVBoxLayout, QWidget)

APP_NAME = "SkonPDF"
PX_PER_PT = 96 / 72          # 100%일 때 1pt를 화면 몇 px로 볼지
ZOOM_STEPS = [0.25, 0.33, 0.5, 0.67, 0.75, 0.9, 1.0, 1.1, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0, 4.0, 5.0]
GAP, MARGIN = 14, 18
CACHE_BYTES = 160 * 1024 * 1024
MAX_SIDE = 6000              # 너무 크게 확대했을 때는 이 크기까지만 그리고 늘려 보인다
THUMB_W, THUMB_H = 118, 150
# 보기 창의 '편집하기' 메뉴: (묶음 이름, [(기능 화면 이름, 메뉴 글자)])
EDIT_GROUPS = [
    ("쪽 다루기", [("OrganizePage", "페이지 정리 (순서 바꾸기·돌리기·지우기)"),
                 ("ExtractPage", "필요한 쪽만 따로 저장"),
                 ("SplitPage", "여러 파일로 나누기"),
                 ("RotatePage", "회전·대칭"),
                 ("CropPage", "영역 자르기 (여백 잘라 내기)")]),
    ("파일 만들기", [("MergePage", "다른 PDF와 합치기"),
                  ("PdfToImagePage", "그림 파일(PNG·JPG)로 저장"),
                  ("CompressPage", "용량 줄이기"),
                  ("StampPage", "워터마크·쪽 번호 넣기"),
                  ("PasswordPage", "암호 걸기·풀기")]),
    ("글자", [("RedactPage", "개인정보 가리기"),
            ("OcrPage", "글자 인식(OCR)"),
            ("PastePage", "한글에 붙여넣기")]),
]
# 쪽에서 오른쪽 단추를 누르면 그 쪽만 골라 둔 채로 여는 편집
PAGE_EDITS = [("ExtractPage", "{n}쪽만 따로 저장…"), ("RotatePage", "{n}쪽 돌리기…"),
              ("PdfToImagePage", "{n}쪽을 그림 파일로 저장…"), ("RedactPage", "{n}쪽에서 개인정보 가리기…")]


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
        self.placeholder = "{}쪽"
        self._want: list[int] = []
        self._keep: set = set()
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(0)
        self._timer.timeout.connect(self._render_next)
        self._settle = QTimer(self)                  # 확대 멈춘 뒤 또렷하게
        self._settle.setSingleShot(True)
        self._settle.setInterval(120)
        self._settle.timeout.connect(self._schedule)
        self._drag: QPoint | None = None
        self.tool = None                             # 표시 도구(형광펜 등). 있으면 마우스를 먼저 넘긴다
        self.menu_pos = QPointF()
        self.verticalScrollBar().valueChanged.connect(self._scrolled)
        self.horizontalScrollBar().valueChanged.connect(lambda _: self.viewport().update())
        self.verticalScrollBar().setSingleStep(40)
        self.horizontalScrollBar().setSingleStep(40)

    # ── 문서 ──
    def set_document(self, doc: "fitz.Document | None"):
        self.doc = doc
        self.cache.clear()
        self.cache_bytes = 0
        self._keep = set()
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
        # 스크롤 막대가 생기고 없어질 때마다 크기가 바뀌어 확대가 왔다 갔다 하지 않도록,
        # 막대와 상관없는 크기(세로 막대는 늘 있다고, 가로 막대는 없다고 보고)로 계산한다.
        full = self.maximumViewportSize()
        bar = self.style().pixelMetric(QStyle.PM_ScrollBarExtent, None, self)
        vw = max(100, full.width() - bar - 2 * MARGIN)
        vh = max(100, full.height() - 2 * MARGIN)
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
        room = CACHE_BYTES - sum(self._bytes(p) for p in order)
        for extra in (b + 1, a - 1, b + 2):           # 바로 다음·앞 쪽은 자리가 남을 때만 미리
            if 0 <= extra < len(self.tops) and self._bytes(extra) <= room:
                order.append(extra)
                room -= self._bytes(extra)
        self._keep = {self._key(p) for p in range(a, b + 1)}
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
                pm = self.render_page(pno, key[1])
            except Exception:
                pm = None
            if pm is not None:
                self._remember(key, pm)
            self.viewport().update()
        if self._want:
            self._timer.start()
        else:                                          # 다 그렸는데 보이는 쪽이 비어 있으면 한 번 더
            a, b = self._visible_range()
            if any(self._key(p) not in self.cache for p in range(a, b + 1)):
                self._schedule()

    def _bytes(self, pno: int) -> int:
        """이 쪽을 지금 배율로 그렸을 때 차지할 메모리(대략)."""
        s = self._key(pno)[1]
        w, h = self.sizes[pno]
        return int(w * s) * int(h * s) * 4

    def render_page(self, pno: int, scale: float) -> QPixmap:
        """한 쪽을 그린다(미리보기 창은 이것을 바꿔 '찍힐 종이'를 그린다)."""
        page = self.doc.load_page(pno)
        mat = fitz.Matrix(scale, scale).prerotate(self.rot)
        pix = page.get_pixmap(matrix=mat, alpha=False, annots=True)
        return _pix_to_qpixmap(pix, self._dpr())

    def trim(self):
        """보이지 않는 탭: 지금 화면에 있던 쪽만 남기고 그림을 비워 메모리를 아낀다."""
        self._timer.stop()
        self._want = []
        for k in [k for k in self.cache if k not in self._keep]:
            old = self.cache.pop(k)
            self.cache_bytes -= old.width() * old.height() * 4
            if self.best.get(k[0]) == k:
                del self.best[k[0]]

    def _remember(self, key, pm: QPixmap):
        n = pm.width() * pm.height() * 4
        self.cache[key] = pm
        self.cache_bytes += n
        self.best[key[0]] = key
        if self.cache_bytes <= CACHE_BYTES:
            return
        keep = self._keep | {key}                     # 지금 화면에 보이는 쪽은 절대 버리지 않는다
        for k in [k for k in self.cache if k not in keep]:
            if self.cache_bytes <= CACHE_BYTES:
                break
            old = self.cache.pop(k)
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

    def px_per_pt(self) -> float:
        return PX_PER_PT

    def page_at(self, pos: QPointF) -> int | None:
        """화면 위 점이 놓인 쪽(쪽 밖이면 None)."""
        if not self.tops:
            return None
        y = pos.y() + self.verticalScrollBar().value()
        pno = max(0, bisect.bisect_right(self.tops, y) - 1)
        return pno if QRectF(self.page_rect(pno)).contains(pos) else None

    def to_page(self, pno: int, pos: QPointF) -> "fitz.Point":
        """화면 위 점 → 그 쪽의 보이는 방향 pt 좌표."""
        w, h = self.sizes[pno]
        s = self.zoom * PX_PER_PT
        m = fitz.Matrix(s, s).prerotate(self.rot)
        box = fitz.Rect(0, 0, w, h) * m
        pr = self.page_rect(pno)
        q = fitz.Point(pos.x() - pr.x() + box.x0, pos.y() - pr.y() + box.y0)
        pt = q * ~m
        return fitz.Point(min(max(pt.x, 0), w), min(max(pt.y, 0), h))

    def invalidate(self, pno: int):
        """이 쪽을 다시 그리게 한다(표시를 넣거나 지웠을 때)."""
        for k in [k for k in self.cache if k[0] == pno]:
            pm = self.cache.pop(k)
            self.cache_bytes -= pm.width() * pm.height() * 4
        self.best.pop(pno, None)
        self.viewport().update()
        self._schedule()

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
                p.drawText(r, Qt.AlignCenter, self.placeholder.format(pno + 1))
            for i, hr in enumerate(self.hits.get(pno, ())):
                cur = self.current_hit == (pno, i)
                p.fillRect(self._to_view(pno, hr).adjusted(-1, -1, 1, 1),
                           QColor(249, 115, 22, 120) if cur else QColor(250, 204, 21, 110))
        if self.tool is not None:
            self.tool.paint(p)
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
        if self.tool is not None and self.tool.wheel(e):
            e.accept()
            return
        if e.modifiers() & Qt.ControlModifier:
            d = e.angleDelta().y()
            if d:
                self.step_zoom(1 if d > 0 else -1, e.position())
            e.accept()
            return
        super().wheelEvent(e)

    def mousePressEvent(self, e):
        self.setFocus()
        if self.tool is not None and self.tool.press(e):
            return
        if e.button() == Qt.LeftButton:
            self._drag = e.position().toPoint()
            self.viewport().setCursor(Qt.ClosedHandCursor)
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._drag is None and self.tool is not None and self.tool.move(e):
            return
        if self._drag is not None:
            pt = e.position().toPoint()
            d = pt - self._drag
            self._drag = pt
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - d.x())
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - d.y())
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._drag is None and self.tool is not None and self.tool.release(e):
            return
        self._drag = None
        self.viewport().setCursor(Qt.OpenHandCursor)
        super().mouseReleaseEvent(e)

    def mouseDoubleClickEvent(self, e):
        if self.tool is not None and self.tool.double(e):
            return
        super().mouseDoubleClickEvent(e)

    def contextMenuEvent(self, e):
        if not self.tops:
            return
        y = e.pos().y() + self.verticalScrollBar().value()
        pno = max(0, bisect.bisect_right(self.tops, y) - 1)
        self.menu_pos = QPointF(e.pos())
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


# ───────────────────────────── 보기 창 ─────────────────────────────

class ViewerWindow(QWidget):
    """PDF 보기 전용 큰 창. 여러 개를 함께 띄울 수 있다."""
    send_to = Signal(str, str, str)     # (기능 화면, 파일 경로, 쪽 번호 — 비면 전체)
    opened = Signal(str)
    open_new = Signal(str)              # 탭으로 쓸 때: 이 파일을 새 탭으로 열어 달라
    closed = Signal()                   # 탭으로 쓸 때: 닫혔다

    def __init__(self, parent=None, tabbed: bool = False):
        super().__init__(parent, Qt.Widget if tabbed else Qt.Window)
        self.tabbed = tabbed
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.setAcceptDrops(True)
        self.setMinimumSize(760, 520)
        self.setWindowTitle(f"{APP_NAME} — PDF 보기")
        self.setStyleSheet("ViewerWindow { background: #fff7fb; }")
        self.path: str | None = None
        self.doc: fitz.Document | None = None
        scr = QApplication.primaryScreen()
        if scr is not None and not tabbed:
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
        self.toc = QTreeWidget()
        self.toc.setObjectName("thumbs")
        self.toc.setHeaderHidden(True)
        self.toc.setIndentation(14)
        self.toc.setWordWrap(True)
        self.toc.itemActivated.connect(self._toc_go)
        self.toc.itemClicked.connect(self._toc_go)
        self.side = QTabWidget()
        self.side.setDocumentMode(True)
        self.side.setTabBarAutoHide(True)
        self.side.addTab(self.thumbs, "쪽")
        self.side.setMinimumWidth(170)
        self.side.setMaximumWidth(300)
        self.side.currentChanged.connect(lambda _: self._thumb_timer.start())
        self.split.addWidget(self.side)
        self.split.addWidget(self.view)
        self.split.setStretchFactor(1, 1)
        self.split.setSizes([200, 1200])
        v.addWidget(self.split, 1)
        from .annotate import AnnotBar, Annotator
        self.ann = Annotator(self)
        self.ann.changed.connect(self._update_title)
        self.annbar = AnnotBar(self.ann)
        self.annbar.setVisible(False)
        v.insertWidget(1, self.annbar)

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

        self._shortcuts: list[QShortcut] = []
        for seq, fn in [(QKeySequence.Find, self._focus_search), (QKeySequence.Print, lambda: self.print_doc()),
                        (QKeySequence.Open, self.open_dialog), (QKeySequence.ZoomIn, lambda: self.view.step_zoom(1)),
                        ("Ctrl+=", lambda: self.view.step_zoom(1)), (QKeySequence.ZoomOut, lambda: self.view.step_zoom(-1)),
                        ("Ctrl+0", lambda: self.view.set_fit("width")), ("F11", self.toggle_full),
                        ("F3", lambda: self.find_step(1)), ("Shift+F3", lambda: self.find_step(-1)),
                        ("Ctrl+W", self.close), ("Ctrl+E", lambda: self.doc and self.send_btn.showMenu()), (QKeySequence.Save, self._save_shortcut),
                        ("Ctrl+Shift+S", lambda: self.doc and self.ann.save_as()),
                        (QKeySequence.Undo, lambda: self.doc and self.ann.undo_last())]:
            self._shortcuts.append(QShortcut(QKeySequence(seq), self, activated=fn))
        self._shortcuts.append(QShortcut(QKeySequence(Qt.Key_Escape), self, activated=self._escape))
        self._set_enabled(False)

    def set_active(self, on: bool):
        """탭으로 쓸 때: 보이는 탭의 단축키만 움직이게 한다."""
        for sc in self._shortcuts:
            sc.setEnabled(on)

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
        self.mark_btn = self._btn("✏ 표시하기", "형광펜·밑줄·메모·서명·도장 넣기", self._toggle_mark)
        self.mark_btn.setCheckable(True)
        self.mark_btn.setStyleSheet("QPushButton:checked { background: #fce7f3; border: 1px solid #ec4899;"
                                    " color: #9d174d; font-weight: 700; }")
        h.addWidget(self.mark_btn)
        self.full_btn = self._btn("전체 화면", "화면 가득 보기 (F11, 나갈 때 Esc)", self.toggle_full)
        h.addWidget(self.full_btn)
        self.send_btn = QToolButton()
        self.send_btn.setText("편집하기 ▾")
        self.send_btn.setToolTip("지금 보는 PDF를 이 창에서 바로 편집해요: 쪽 정리·추출·나누기·합치기·그림 저장 등 (Ctrl+E)")
        self.send_btn.setPopupMode(QToolButton.InstantPopup)
        self.send_btn.setCursor(Qt.PointingHandCursor)
        self.send_btn.setStyleSheet("QToolButton { background: white; color: #db2777; border: 1px solid #f9a8d4;"
                                    " border-radius: 10px; padding: 7px 12px; font-weight: 700; }"
                                    " QToolButton::menu-indicator { image: none; width: 0; }")
        menu = QMenu(self.send_btn)
        self._fill_edit_menu(menu)
        self.send_btn.setMenu(menu)
        h.addWidget(self.send_btn)
        self.print_btn = self._btn("인쇄", "미리 보며 인쇄 (Ctrl+P)", lambda: self.print_doc(), "primary")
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
                  self.side_btn, self.full_btn, self.mark_btn):
            w.setEnabled(on)

    # ── 열기 ──
    def open_dialog(self):
        start = str(Path(self.path).parent) if self.path else str(Path.home())
        if self.tabbed:  # 탭으로 쓸 때는 여러 개를 골라 각각 탭으로
            files, _ = QFileDialog.getOpenFileNames(self, "PDF 열기", start, "PDF 파일 (*.pdf)")
            self._open_many(files)
            return
        f, _ = QFileDialog.getOpenFileName(self, "PDF 열기", start, "PDF 파일 (*.pdf)")
        if f:
            self.open_file(f)

    def _open_many(self, files: list[str]):
        for f in files:
            if self.doc is None and not self.path:
                self.open_file(f)       # 빈 탭이면 여기에
            else:
                self.open_new.emit(f)   # 나머지는 새 탭으로

    def open_file(self, path: str) -> bool:
        if self.doc is not None and not self.ann.ask_save("다른 PDF를 열기"):
            return False
        doc = open_document(path, self)
        if doc is None:
            return False
        if self.doc is not None:
            self._remember_pos()
            self.doc.close()
        self.ann.reset()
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
        self._fill_toc()
        self._update_title()
        last = last_position(self.path)
        if last and 0 < last[0] < n:
            self.view.go_to(last[0])
            self.msg.setText(f"{Path(path).name} · {n}쪽 · 지난번에 보던 {last[0] + 1}쪽부터 열었어요 (처음으로는 Home 키)")
        remember_recent(self.path)
        self.opened.emit(self.path)
        return True

    def showEvent(self, e):
        super().showEvent(e)
        if self.doc is not None:          # 탭을 다시 볼 때 쪽 그림 목록을 마저 그린다
            self._thumb_timer.start()

    def dragEnterEvent(self, e):
        if any(u.toLocalFile().lower().endswith(".pdf") for u in e.mimeData().urls()):
            e.acceptProposedAction()

    def dropEvent(self, e):
        files = [u.toLocalFile() for u in e.mimeData().urls() if u.toLocalFile().lower().endswith(".pdf")]
        if self.tabbed:
            self._open_many(files)
        elif files:
            self.open_file(files[0])

    def closeEvent(self, e):
        if self.doc is not None and not self.ann.ask_save("창을 닫기"):
            e.ignore()
            return
        if self.doc is not None:
            self._remember_pos()
        self._search_timer.stop()
        self._thumb_timer.stop()
        self.view._timer.stop()
        self.view.set_document(None)
        if self.doc is not None:
            self.doc.close()
            self.doc = None
        super().closeEvent(e)
        if self.tabbed:
            self.closed.emit()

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
        self.side.setVisible(not self.side.isVisible())
        if self.side.isVisible():
            self._thumb_timer.start()

    # ── 목차 ──
    def _fill_toc(self):
        self.toc.clear()
        try:
            toc = self.doc.get_toc(simple=False)
        except Exception:
            toc = []
        has = self.side.indexOf(self.toc) >= 0
        if not toc:
            if has:
                self.side.removeTab(self.side.indexOf(self.toc))
            return
        parents: list[QTreeWidgetItem] = []
        for row in toc[:3000]:
            lvl, title, pg = row[0], row[1], row[2]
            dest = row[3] if len(row) > 3 and isinstance(row[3], dict) else {}
            it = QTreeWidgetItem([title.strip() or f"{pg}쪽"])
            it.setToolTip(0, f"{title.strip()} ({pg}쪽)")
            it.setData(0, Qt.UserRole, (pg - 1, dest.get("to")))
            parents = parents[:max(0, lvl - 1)]
            if parents:
                parents[-1].addChild(it)
            else:
                self.toc.addTopLevelItem(it)
            parents.append(it)
        if self.toc.topLevelItemCount() <= 12:
            self.toc.expandToDepth(0)
        if not has:
            self.side.addTab(self.toc, "목차")

    def _toc_go(self, it: QTreeWidgetItem, _col: int = 0):
        pno, to = it.data(0, Qt.UserRole) or (-1, None)
        if not self.doc or not (0 <= pno < self.doc.page_count):
            return
        frac = 0.0
        try:
            if to is not None and self.view.rot == 0:
                page = self.doc.load_page(pno)
                y = (fitz.Point(to) * page.rotation_matrix).y
                frac = min(max(y / page.rect.height, 0.0), 1.0)
        except Exception:
            frac = 0.0
        vs = self.view.verticalScrollBar()
        vs.setValue(round(self.view.tops[pno] + frac * self.view.dims[pno][1] - 24))
        self.view._set_cur(pno)
        self.view.setFocus()

    # ── 표시하기 ──
    def _toggle_mark(self):
        on = self.mark_btn.isChecked()
        self.annbar.setVisible(on)
        if not on:
            self.ann.set_mode("")
        else:
            self.msg.setText("형광펜·밑줄은 글자 위를 끌고, 메모는 넣을 곳을 누르세요. 표시를 오른쪽 단추로 누르면 지울 수 있어요.")

    def _save_shortcut(self):
        if self.doc is not None and self.ann.dirty:
            self.ann.save()

    def page_touched(self, pno: int):
        self._thumb_done.discard(pno)
        self._thumb_timer.start()

    def _update_title(self):
        if self.path:
            mark = "● " if self.ann.dirty else ""
            self.setWindowTitle(f"{mark}{Path(self.path).name} — {APP_NAME}")

    def reopen_as(self, path: str):
        """다른 이름으로 저장한 파일을 보던 쪽 그대로 다시 연다."""
        cur = self.view.cur
        self.ann.dirty = False
        if self.open_file(path):
            self.view.go_to(cur)

    def _remember_pos(self):
        if self.path and self.view.tops:
            remember_position(self.path, self.view.cur)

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
        """미리보기 인쇄 창을 연다(찍힐 모양을 보며 프린터·쪽·모아 찍기를 고른다)."""
        if not self.doc:
            return
        from .printprev import PrintPreview
        cur = self.view.cur if only is None else only
        dlg = PrintPreview(self.doc, Path(self.path).name, cur, only_current=only is not None,
                           parent=self)
        dlg.exec()
        if dlg.result_msg:
            self.msg.setText(dlg.result_msg)

    def _page_menu(self, pno: int, pos: QPoint):
        m = QMenu(self)
        hit = self.view.page_at(self.view.menu_pos)
        if hit is not None and self.doc is not None:
            a = self.ann.annot_at(hit, self.view.to_page(hit, self.view.menu_pos))
            if a is not None:
                xref = a[0]
                if a[1] == fitz.PDF_ANNOT_FREE_TEXT:
                    m.addAction("이 메모 고치기…", lambda: self.ann.edit_memo(hit, xref))
                m.addAction("이 표시 지우기", lambda: self.ann.delete(hit, xref))
                m.addSeparator()
        m.addAction(f"{pno + 1}쪽 글자 복사 (줄·표 정리해서)", lambda: self.copy_page_text(pno))
        m.addAction("끌어서 고른 부분만 복사하기…", lambda: self._send("PastePage", str(pno + 1)))
        m.addSeparator()
        for key, label in PAGE_EDITS:
            m.addAction(label.format(n=pno + 1), lambda k=key: self._send(k, str(pno + 1)))
        self._fill_edit_menu(m.addMenu("편집하기 (파일 전체)"))
        m.addSeparator()
        m.addAction(f"{pno + 1}쪽만 인쇄…", lambda: self.print_doc(only=pno))
        m.exec(pos)

    def _fill_edit_menu(self, menu: QMenu):
        for i, (group, items) in enumerate(EDIT_GROUPS):
            if i:
                menu.addSeparator()
            head = menu.addAction(group)       # 윈도 기본 모양에서도 묶음 이름이 보이도록 글자 줄로
            head.setEnabled(False)
            f = head.font()
            f.setBold(True)
            head.setFont(f)
            for key, label in items:
                menu.addAction(label, lambda k=key: self._send(k))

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

    def _send(self, key: str, pages: str = ""):
        if self.path and self.ann.ask_save("편집하기"):
            self.send_to.emit(key, self.path, pages)

    def toggle_full(self):
        w = self.window()
        if w.isFullScreen():
            w.showMaximized()
        else:
            w.showFullScreen()
        self.sync_full()
        self.view.setFocus()

    def sync_full(self):
        self.full_btn.setText("전체 화면 끝내기" if self.window().isFullScreen() else "전체 화면")

    def _escape(self):
        if self.ann.mode:
            self.ann.set_mode("")
            self.msg.setText("표시를 멈췄어요.")
        elif self.find_edit.hasFocus() and self.find_edit.text():
            self.find_edit.clear()
            self.view.setFocus()
        elif self.window().isFullScreen():
            self.toggle_full()


class ViewerTabs(QWidget):
    """PDF 보기 창 하나에 파일마다 위쪽 탭을 만들어 오가며 본다."""
    send_to = Signal(str, str, str)
    opened = Signal(str)

    def __init__(self):
        super().__init__(None, Qt.Window)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.setAcceptDrops(True)
        self.setMinimumSize(760, 520)
        self.setWindowTitle(f"{APP_NAME} — PDF 보기")
        self.setObjectName("viewerTabs")
        self.setStyleSheet("#viewerTabs { background: #fff7fb; }")
        self._closing = False
        scr = QApplication.primaryScreen()
        if scr is not None:
            g = scr.availableGeometry()
            self.resize(int(g.width() * 0.9), int(g.height() * 0.9))
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 4, 0, 0)
        v.setSpacing(0)
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.setElideMode(Qt.ElideMiddle)
        self.tabs.setUsesScrollButtons(True)
        self.tabs.tabBar().setStyleSheet(   # 파일 탭 줄에만(안쪽 '쪽·목차' 탭에는 쓰지 않음)
            "QTabBar::tab { min-width: 90px; max-width: 230px; padding: 6px 10px; }"
            "QTabBar::tab:selected { background: #ffffff; font-weight: bold; }")
        plus = QToolButton()
        plus.setText("＋ 열기")
        plus.setToolTip("PDF를 새 탭으로 열기 (Ctrl+T)")
        plus.setAutoRaise(True)
        plus.clicked.connect(self.open_dialog)
        self.tabs.setCornerWidget(plus, Qt.TopRightCorner)
        self.tabs.tabCloseRequested.connect(lambda i: self.tabs.widget(i).close())
        self.tabs.currentChanged.connect(self._current_changed)
        v.addWidget(self.tabs)
        for seq, fn in [("Ctrl+T", self.open_dialog),
                        ("Ctrl+Tab", lambda: self._step(1)), ("Ctrl+PgDown", lambda: self._step(1)),
                        ("Ctrl+Shift+Tab", lambda: self._step(-1)), ("Ctrl+PgUp", lambda: self._step(-1))]:
            QShortcut(QKeySequence(seq), self, activated=fn)

    def viewers(self) -> list[ViewerWindow]:
        return [self.tabs.widget(i) for i in range(self.tabs.count())]

    def current(self) -> ViewerWindow | None:
        return self.tabs.currentWidget()

    def add(self, path: str) -> ViewerWindow | None:
        """파일을 탭으로 연다. 이미 열려 있으면 그 탭으로 간다."""
        key = os.path.normcase(os.path.abspath(path))
        for w in self.viewers():
            if w.path and os.path.normcase(os.path.abspath(w.path)) == key:
                self.tabs.setCurrentWidget(w)
                return w
        cur = self.current()
        if cur is not None and cur.doc is None and not cur.path:   # 빈 탭이 있으면 거기에
            return cur if cur.open_file(path) else None
        w = self._attach()
        if not w.open_file(path):
            self.tabs.removeTab(self.tabs.indexOf(w))
            w.deleteLater()
            if self.tabs.count() == 0:
                self.close()
            return None
        return w

    def add_empty(self) -> ViewerWindow:
        cur = self.current()
        if cur is not None and cur.doc is None and not cur.path:
            return cur
        return self._attach()

    def _attach(self) -> ViewerWindow:
        w = ViewerWindow(tabbed=True)
        w.send_to.connect(self.send_to)
        w.opened.connect(self.opened)
        w.open_new.connect(self.add)
        w.closed.connect(lambda w=w: self._tab_closed(w))
        w.windowTitleChanged.connect(lambda _t, w=w: self._title(w))
        i = self.tabs.addTab(w, "새 탭")
        self.tabs.setCurrentIndex(i)
        self._title(w)
        return w

    def _title(self, w: ViewerWindow):
        i = self.tabs.indexOf(w)
        if i < 0:
            return
        t = w.windowTitle()
        short = t.replace(f" — {APP_NAME}", "") if w.path else "새 탭"
        self.tabs.setTabText(i, short)
        self.tabs.setTabToolTip(i, w.path or "")
        if w is self.current():
            self.setWindowTitle(t)

    def _tab_closed(self, w: ViewerWindow):
        i = self.tabs.indexOf(w)
        if i >= 0:
            self.tabs.removeTab(i)
        if self.tabs.count() == 0 and not self._closing:
            self.close()

    def _current_changed(self, idx: int):
        for i, w in enumerate(self.viewers()):
            w.set_active(i == idx)
            if i != idx:
                w.view.trim()
        w = self.current()
        if w is not None:
            self.setWindowTitle(w.windowTitle())
            w.sync_full()
            w.view.setFocus()

    def _step(self, d: int):
        n = self.tabs.count()
        if n > 1:
            self.tabs.setCurrentIndex((self.tabs.currentIndex() + d) % n)

    def open_dialog(self):
        w = self.current()
        start = str(Path(w.path).parent) if w is not None and w.path else str(Path.home())
        files, _ = QFileDialog.getOpenFileNames(self, "PDF 열기", start, "PDF 파일 (*.pdf)")
        for f in files:
            self.add(f)

    def dragEnterEvent(self, e):
        if any(u.toLocalFile().lower().endswith(".pdf") for u in e.mimeData().urls()):
            e.acceptProposedAction()

    def dropEvent(self, e):
        for u in e.mimeData().urls():
            f = u.toLocalFile()
            if f.lower().endswith(".pdf"):
                self.add(f)

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() == e.Type.WindowStateChange:
            full = self.isFullScreen()
            self.tabs.tabBar().setVisible(not full)   # 전체 화면에서는 탭 줄을 숨긴다
            corner = self.tabs.cornerWidget(Qt.TopRightCorner)
            if corner is not None:
                corner.setVisible(not full)
            for w in self.viewers():
                w.sync_full()

    def closeEvent(self, e):
        self._closing = True
        for w in self.viewers():
            if w.doc is not None and w.ann.dirty:
                self.tabs.setCurrentWidget(w)     # 어느 파일을 묻는지 보이게
            if not w.close():
                self._closing = False
                e.ignore()
                return
        super().closeEvent(e)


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


# ───────────────────────────── 보던 쪽 기억 ─────────────────────────────

def _pos_key(path: str) -> str:
    return os.path.normcase(os.path.abspath(str(path)))


def last_position(path: str) -> tuple[int] | None:
    import json
    try:
        d = json.loads(QSettings("SkonPDF", "SkonPDF").value("viewer/positions", "{}") or "{}")
        v = d.get(_pos_key(path))
        return (int(v),) if v is not None else None
    except Exception:
        return None


def remember_position(path: str, page: int):
    import json
    s = QSettings("SkonPDF", "SkonPDF")
    try:
        d = json.loads(s.value("viewer/positions", "{}") or "{}")
    except Exception:
        d = {}
    k = _pos_key(path)
    d.pop(k, None)
    d[k] = int(page)
    while len(d) > 200:                       # 오래된 것부터 버린다
        d.pop(next(iter(d)))
    s.setValue("viewer/positions", json.dumps(d, ensure_ascii=False))
