"""미리 보며 인쇄하는 창.

Windows의 새 인쇄 창은 SkonPDF 같은 프로그램에 미리보기를 보여 주지 않는다. 그래서 SkonPDF 안에서
찍힐 종이 모양을 그대로 보여 주고, 프린터·쪽 범위·매수·모아 찍기·흑백·양면을 고른 뒤 바로 인쇄한다.
미리보기와 실제 인쇄는 같은 배치 계산(layout_sheets)을 써서 보이는 대로 찍힌다.
미리보기도 PDF 보기처럼 보이는 종이만 그때그때 그려서 쪽이 많아도 가볍다.
"""
from __future__ import annotations

import re
from pathlib import Path

import pymupdf as fitz
from PySide6.QtCore import QMarginsF, QRectF, QSettings, QSizeF, Qt, QTimer
from PySide6.QtGui import QImage, QPageLayout, QPageSize, QPainter, QPixmap
from PySide6.QtPrintSupport import QPrintDialog, QPrinter, QPrinterInfo
from PySide6.QtWidgets import (QApplication, QButtonGroup, QComboBox, QDialog, QFileDialog, QFrame,
                               QHBoxLayout, QLabel, QLineEdit, QMessageBox, QProgressDialog, QPushButton,
                               QRadioButton, QScrollArea, QSpinBox, QVBoxLayout, QWidget)

from .viewer import APP_NAME, PagesView

PDF_SAVE = "__pdf__"
PAPERS = [("A4", QPageSize.A4), ("A3", QPageSize.A3), ("B4", QPageSize.JisB4), ("B5", QPageSize.JisB5),
          ("Letter", QPageSize.Letter)]
MARGIN_MM = 5
PRINT_DPI = 300          # 프린터 해상도가 더 높아도 이만큼만 그려 보낸다(충분히 또렷하고 빠르다)
GAP_PT = 8               # 모아 찍을 때 쪽 사이 띄움


# ───────────────────────────── 배치 계산 ─────────────────────────────

def parse_pages(text: str, n: int) -> list[int]:
    """'1-3, 5, 8-' 같은 글을 0부터 세는 쪽 목록으로. 잘못되면 ValueError."""
    out: list[int] = []
    t = text.replace("~", "-").replace("–", "-").replace(" ", "")
    if not t:
        raise ValueError("인쇄할 쪽을 적어 주세요. 예: 1-3, 5")
    for part in re.split(r"[,，;]", t):
        if not part:
            continue
        m = re.fullmatch(r"(\d*)-(\d*)|(\d+)", part)
        if not m:
            raise ValueError(f"'{part}'을(를) 알아보지 못했어요. 예: 1-3, 5")
        if m.group(3):
            a = b = int(m.group(3))
        else:
            a = int(m.group(1)) if m.group(1) else 1
            b = int(m.group(2)) if m.group(2) else n
        if a < 1 or b > n or a > b:
            raise ValueError(f"쪽 번호는 1부터 {n}까지예요.")
        out.extend(range(a - 1, b))
    if not out:
        raise ValueError("인쇄할 쪽을 적어 주세요. 예: 1-3, 5")
    return out


def _cells(paint: QRectF, nup: int) -> list[QRectF]:
    x, y, w, h = paint.x(), paint.y(), paint.width(), paint.height()
    g = GAP_PT
    if nup == 2:
        if h >= w:   # 세로 용지: 위아래 두 칸(쪽은 눕혀서 크게)
            return [QRectF(x, y, w, (h - g) / 2), QRectF(x, y + (h + g) / 2, w, (h - g) / 2)]
        return [QRectF(x, y, (w - g) / 2, h), QRectF(x + (w + g) / 2, y, (w - g) / 2, h)]
    if nup == 4:
        cw, ch = (w - g) / 2, (h - g) / 2
        return [QRectF(x, y, cw, ch), QRectF(x + cw + g, y, cw, ch),
                QRectF(x, y + ch + g, cw, ch), QRectF(x + cw + g, y + ch + g, cw, ch)]
    return [QRectF(paint)]


def layout_sheets(sizes, pages, paint: QRectF, nup: int, fit: bool):
    """종이마다 [(쪽, 놓을 자리(pt, 종이 기준), 돌림(0/90), 배율)]."""
    cells = _cells(paint, nup)
    sheets = []
    for i in range(0, len(pages), nup):
        items = []
        for pno, c in zip(pages[i:i + nup], cells):
            pw, ph = sizes[pno]
            s0 = min(c.width() / pw, c.height() / ph)
            s90 = min(c.width() / ph, c.height() / pw)
            if not fit and nup == 1 and s0 >= 1:     # 실제 크기(용지에 들어가면 그대로)
                rot, s = 0, 1.0
            elif not fit and nup == 1 and s90 >= 1:
                rot, s = 90, 1.0
            else:
                rot, s = (90, s90) if s90 > s0 * 1.0001 else (0, s0)
            w, h = (pw * s, ph * s) if rot == 0 else (ph * s, pw * s)
            items.append((pno, QRectF(c.x() + (c.width() - w) / 2, c.y() + (c.height() - h) / 2, w, h), rot, s))
        sheets.append(items)
    return sheets


def draw_sheet(painter: QPainter, doc, items, px_per_pt: float, origin, gray: bool, max_px_per_pt: float):
    """한 장의 종이에 쪽들을 그린다. origin은 종이 위 (0,0)이 놓일 painter 좌표(pt)."""
    ox, oy = origin
    for pno, r, rot, s in items:
        sc = min(s * px_per_pt, s * max_px_per_pt)
        page = doc.load_page(pno)
        pix = page.get_pixmap(matrix=fitz.Matrix(sc, sc).prerotate(rot), alpha=False, annots=True)
        img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888)
        img = img.convertToFormat(QImage.Format_Grayscale8) if gray else img.copy()
        painter.drawImage(QRectF((r.x() - ox) * px_per_pt, (r.y() - oy) * px_per_pt,
                                 r.width() * px_per_pt, r.height() * px_per_pt), img)


def make_printer(name: str, paper) -> QPrinter:
    pr = QPrinter(QPrinter.HighResolution)
    if name == PDF_SAVE:
        pr.setOutputFormat(QPrinter.PdfFormat)
    else:
        pr.setPrinterName(name)
    apply_paper(pr, paper)
    return pr


def apply_paper(pr: QPrinter, paper):
    pr.setPageSize(QPageSize(paper))
    pr.setPageOrientation(QPageLayout.Portrait)      # 가로 쪽은 우리가 돌려서 놓는다
    pr.setPageMargins(QMarginsF(MARGIN_MM, MARGIN_MM, MARGIN_MM, MARGIN_MM), QPageLayout.Millimeter)
    pr.setFullPage(False)


# ───────────────────────────── 미리보기 화면 ─────────────────────────────

class SheetView(PagesView):
    """찍힐 종이를 이어서 보여 준다. 보이는 종이만 그린다."""

    def __init__(self, doc):
        super().__init__()
        self.placeholder = "{}장"
        self.pdf = doc
        self.doc = doc
        self.sheets: list = []
        self.gray = False
        self.paper = QSizeF(595, 842)

    def set_sheets(self, sheets, paper: QSizeF, gray: bool):
        self.sheets, self.paper, self.gray = sheets, paper, gray
        self.sizes = [(paper.width(), paper.height())] * len(sheets)
        self.cache.clear()
        self.cache_bytes = 0
        self.best.clear()
        self.cur = min(self.cur, max(0, len(sheets) - 1))
        self.fit = self.fit or "page"
        self.relayout(keep=False)
        self.go_to(self.cur)
        self.page_changed.emit(self.cur)

    def render_page(self, idx: int, scale: float) -> QPixmap:
        w, h = round(self.paper.width() * scale), round(self.paper.height() * scale)
        img = QImage(max(1, w), max(1, h), QImage.Format_RGB32)
        img.fill(Qt.white)
        p = QPainter(img)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        draw_sheet(p, self.pdf, self.sheets[idx], scale, (0, 0), self.gray, scale)
        p.end()
        pm = QPixmap.fromImage(img)
        pm.setDevicePixelRatio(self._dpr())
        return pm


# ───────────────────────────── 창 ─────────────────────────────

def _label(text: str) -> QLabel:
    lb = QLabel(text)
    lb.setStyleSheet("font-weight: 800; color: #0f172a; margin-top: 6px;")
    return lb


class PrintPreview(QDialog):
    def __init__(self, doc, title: str, current: int, only_current: bool = False, parent=None):
        super().__init__(parent, Qt.Window | Qt.WindowTitleHint | Qt.WindowSystemMenuHint
                         | Qt.WindowMinMaxButtonsHint | Qt.WindowCloseButtonHint)
        self.setWindowTitle(f"{APP_NAME} — 인쇄 미리보기")
        self.setStyleSheet("QDialog { background: #fff7fb; }")
        self.doc, self.title, self.current = doc, title, current
        self.n = doc.page_count
        self.sizes = [(doc[i].rect.width, doc[i].rect.height) for i in range(self.n)]
        self.result_msg = ""
        self._printer: QPrinter | None = None       # 자세한 설정에서 고른 값을 담은 프린터
        self._geo_key = None
        self.settings = QSettings("SkonPDF", "SkonPDF")
        scr = QApplication.primaryScreen()
        if scr is not None:
            g = scr.availableGeometry()
            self.resize(int(g.width() * 0.9), int(g.height() * 0.9))

        self._timer = QTimer(self)          # 설정을 바꾸면 잠깐 뒤에 미리보기를 다시 만든다
        self._timer.setSingleShot(True)
        self._timer.setInterval(150)
        self._timer.timeout.connect(self.refresh)
        root = QHBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(12)
        root.addWidget(self._side())

        right = QVBoxLayout()
        bar = QHBoxLayout()
        self.sheet_lbl = QLabel("")
        self.sheet_lbl.setStyleSheet("font-weight: 800;")
        bar.addWidget(self.sheet_lbl)
        bar.addStretch()
        for text, tip, fn in [("◀", "앞 장", lambda: self.view.go_to(self.view.cur - 1)),
                              ("▶", "다음 장", lambda: self.view.go_to(self.view.cur + 1)),
                              ("－", "작게 보기", lambda: self.view.step_zoom(-1)),
                              ("＋", "크게 보기", lambda: self.view.step_zoom(1)),
                              ("한 장 맞춤", "종이 한 장이 화면에 다 보이게", lambda: self.view.set_fit("page")),
                              ("너비 맞춤", "종이 너비를 화면에 맞추기", lambda: self.view.set_fit("width"))]:
            b = QPushButton(text)
            b.setObjectName("small")
            b.setToolTip(tip)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(fn)
            bar.addWidget(b)
        right.addLayout(bar)
        self.view = SheetView(doc)
        self.view.fit = "page"
        self.view.page_changed.connect(lambda _: self._update_sheet_label())
        right.addWidget(self.view, 1)
        tip = QLabel("종이에 찍힐 모양 그대로예요. 둘레의 흰 띠는 프린터 여백이에요. Ctrl을 누른 채 휠을 굴리면 크게·작게 볼 수 있어요.")
        tip.setObjectName("muted")
        tip.setWordWrap(True)
        right.addWidget(tip)
        root.addLayout(right, 1)
        if only_current:
            self.rb_cur.setChecked(True)
        self.refresh()

    # ── 왼쪽 설정 ──
    def _side(self) -> QWidget:
        box = QFrame()
        box.setObjectName("card")
        box.setFixedWidth(340)
        outer = QVBoxLayout(box)
        outer.setContentsMargins(0, 0, 0, 0)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        body = QWidget()
        body.setStyleSheet("background: transparent;")
        sc.setWidget(body)
        outer.addWidget(sc, 1)
        v = QVBoxLayout(body)
        v.setContentsMargins(18, 14, 18, 10)
        v.setSpacing(6)
        head = QLabel("인쇄")
        head.setObjectName("h1")
        v.addWidget(head)

        v.addWidget(_label("프린터"))
        self.printer_box = QComboBox()
        names = QPrinterInfo.availablePrinterNames()
        default = QPrinterInfo.defaultPrinterName()
        saved = self.settings.value("print/printer", "")
        for nm in names:
            self.printer_box.addItem(nm, nm)
        self.printer_box.addItem("PDF 파일로 저장 (찍힐 모양 그대로)", PDF_SAVE)
        pick = saved if saved in names or saved == PDF_SAVE else (default if default in names else None)
        idx = self.printer_box.findData(pick) if pick else (0 if names else self.printer_box.count() - 1)
        self.printer_box.setCurrentIndex(max(0, idx))
        self.printer_box.currentIndexChanged.connect(self._printer_changed)
        v.addWidget(self.printer_box)
        more = QPushButton("프린터 자세한 설정…")
        more.setObjectName("small")
        more.setToolTip("Windows 인쇄 창에서 용지함·인쇄 품질 같은 프린터 설정을 고릅니다")
        more.setCursor(Qt.PointingHandCursor)
        more.clicked.connect(self._native_settings)
        self.more_btn = more
        v.addWidget(more, 0, Qt.AlignLeft)

        v.addWidget(_label("인쇄할 쪽"))
        self.rb_all = QRadioButton(f"모든 쪽 ({self.n}쪽)")
        self.rb_cur = QRadioButton(f"지금 보던 쪽 ({self.current + 1}쪽)")
        self.rb_some = QRadioButton("쪽 직접 고르기")
        self.range_edit = QLineEdit()
        self.range_edit.setPlaceholderText("예: 1-3, 5, 8")
        self.range_edit.textEdited.connect(lambda _: (self.rb_some.setChecked(True), self._timer.start()))
        grp = QButtonGroup(self)
        for rb in (self.rb_all, self.rb_cur, self.rb_some):
            grp.addButton(rb)
            v.addWidget(rb)
            rb.toggled.connect(lambda on: on and self._timer.start())
        self.rb_all.setChecked(True)
        v.addWidget(self.range_edit)

        v.addWidget(_label("매수"))
        self.copies = QSpinBox()
        self.copies.setRange(1, 999)
        self.copies.setSuffix(" 부")
        self.copies.valueChanged.connect(lambda _: self._update_summary())
        v.addWidget(self.copies)

        def combo(title, items, key, default):
            v.addWidget(_label(title))
            cb = QComboBox()
            for text, data in items:
                cb.addItem(text, data)
            i = cb.findData(self.settings.value(f"print/{key}", default, type=type(default)) if key else default)
            cb.setCurrentIndex(max(0, i))
            cb.currentIndexChanged.connect(lambda _: self._timer.start())
            v.addWidget(cb)
            return cb

        self.paper_box = combo("용지", [(n, int(p.value) if hasattr(p, "value") else int(p)) for n, p in PAPERS],
                               "paper", int(QPageSize.A4.value) if hasattr(QPageSize.A4, "value") else int(QPageSize.A4))
        # 모아 찍기·크기는 늘 기본값으로 시작한다(지난번 설정이 모르는 사이에 남지 않게)
        self.nup_box = combo("한 장에 찍을 쪽 수", [("1쪽", 1), ("2쪽 모아 찍기", 2), ("4쪽 모아 찍기", 4)], "", 1)
        self.fit_box = combo("크기", [("용지에 맞춤", 1), ("실제 크기", 0)], "", 1)
        self.color_box = combo("색", [("컬러", 0), ("흑백", 1)], "gray", 0)
        self.duplex_box = combo("양면", [("한 면만", 0), ("양면 (긴 쪽으로 넘기기)", 1), ("양면 (짧은 쪽으로 넘기기)", 2)],
                                "duplex", 0)
        self.duplex_note = QLabel("")
        self.duplex_note.setObjectName("muted")
        self.duplex_note.setWordWrap(True)
        v.addWidget(self.duplex_note)
        v.addStretch()

        foot = QVBoxLayout()
        foot.setContentsMargins(18, 6, 18, 14)
        self.summary = QLabel("")
        self.summary.setWordWrap(True)
        self.summary.setStyleSheet("font-weight: 700; color: #0f172a;")
        self.err = QLabel("")
        self.err.setWordWrap(True)
        self.err.setStyleSheet("color: #b91c1c; font-size: 13px;")
        foot.addWidget(self.summary)
        foot.addWidget(self.err)
        row = QHBoxLayout()
        cancel = QPushButton("닫기")
        cancel.setObjectName("ghost")
        cancel.clicked.connect(self.reject)
        self.print_btn = QPushButton("인쇄")
        self.print_btn.setObjectName("primary")
        self.print_btn.setCursor(Qt.PointingHandCursor)
        self.print_btn.setDefault(True)
        self.print_btn.clicked.connect(self.do_print)
        row.addWidget(cancel)
        row.addWidget(self.print_btn, 1)
        foot.addLayout(row)
        outer.addLayout(foot)
        return box

    # ── 값 읽기 ──
    def printer_name(self) -> str:
        return self.printer_box.currentData()

    def paper_id(self):
        return QPageSize.PageSizeId(self.paper_box.currentData())

    def pages(self) -> list[int]:
        if self.rb_cur.isChecked():
            return [self.current]
        if self.rb_some.isChecked():
            return parse_pages(self.range_edit.text(), self.n)
        return list(range(self.n))

    def _geometry(self):
        """(종이 크기, 인쇄되는 칸) pt. 프린터·용지가 바뀔 때만 프린터에 물어본다."""
        key = (self.printer_name(), self.paper_box.currentData(), id(self._printer))
        if key != self._geo_key:
            pr = self._printer or make_printer(self.printer_name(), self.paper_id())
            if self._printer is not None:
                apply_paper(pr, self.paper_id())
            lay = pr.pageLayout()
            self._geo = (lay.fullRect(QPageLayout.Point), lay.paintRect(QPageLayout.Point))
            self._geo_key = key
            self._duplex_ok = self._supports_duplex()
        return self._geo

    def _supports_duplex(self) -> bool:
        if self.printer_name() == PDF_SAVE:
            return False
        info = QPrinterInfo.printerInfo(self.printer_name())
        modes = info.supportedDuplexModes() if not info.isNull() else []
        return any(m in (QPrinter.DuplexLongSide, QPrinter.DuplexShortSide, QPrinter.DuplexAuto) for m in modes)

    # ── 다시 그리기 ──
    def refresh(self):
        try:
            pages = self.pages()
            self.err.setText("")
        except ValueError as e:
            self.err.setText(str(e))
            self.print_btn.setEnabled(False)
            return
        full, paint = self._geometry()
        nup = self.nup_box.currentData()
        self.sheets = layout_sheets(self.sizes, pages, paint, nup, bool(self.fit_box.currentData()))
        self.view.set_sheets(self.sheets, full.size(), bool(self.color_box.currentData()))
        self.fit_box.setEnabled(nup == 1)
        self.duplex_box.setEnabled(self._duplex_ok)
        self.duplex_note.setText("" if self._duplex_ok else
                                 ("PDF로 저장할 때는 양면을 고를 수 없어요." if self.printer_name() == PDF_SAVE
                                  else "이 프린터는 양면 인쇄를 알려 주지 않아요. 프린터가 지원하면 '프린터 자세한 설정'에서 고르세요."))
        self.print_btn.setEnabled(bool(self.sheets))
        self._update_summary()
        self._update_sheet_label()

    def _update_summary(self):
        if not getattr(self, "sheets", None):
            return
        k = len(self.sheets)
        c = self.copies.value()
        pages = sum(len(s) for s in self.sheets)
        two = self._duplex_ok and self.duplex_box.currentData()
        paper = (k + 1) // 2 if two else k
        self.summary.setText(f"{pages}쪽 → 종이 {paper}장" + (f" × {c}부 (모두 {paper * c}장)" if c > 1 else "")
                             + (" · 양면" if two else "") + (" · 흑백" if self.color_box.currentData() else ""))

    def _update_sheet_label(self):
        k = len(getattr(self, "sheets", []) or [])
        self.sheet_lbl.setText(f"미리보기  {self.view.cur + 1} / {k}장" if k else "미리보기")

    def _printer_changed(self, _=None):
        self._printer = None
        self._timer.start()

    def _native_settings(self):
        """Windows 인쇄 창에서 프린터 자체 설정(용지함·품질 등)을 고른다. 쪽·모아 찍기는 이 창 설정을 쓴다."""
        if self.printer_name() == PDF_SAVE and not QPrinterInfo.availablePrinterNames():
            QMessageBox.information(self, APP_NAME, "연결된 프린터가 없어요.")
            return
        pr = self._printer or make_printer(self.printer_name() if self.printer_name() != PDF_SAVE
                                           else QPrinterInfo.defaultPrinterName(), self.paper_id())
        pr.setCopyCount(self.copies.value())
        dlg = QPrintDialog(pr, self)
        dlg.setWindowTitle(f"{APP_NAME} — 프린터 설정")
        dlg.setOptions(QPrintDialog.PrintToFile | QPrintDialog.PrintShowPageSize)
        if dlg.exec() != QPrintDialog.Accepted:
            return
        self._printer = pr
        self.printer_box.blockSignals(True)
        i = self.printer_box.findData(pr.printerName())
        if i >= 0:
            self.printer_box.setCurrentIndex(i)
        self.printer_box.blockSignals(False)
        self.copies.setValue(max(1, pr.copyCount()))
        self.color_box.setCurrentIndex(1 if pr.colorMode() == QPrinter.GrayScale else 0)
        d = pr.duplex()
        self.duplex_box.setCurrentIndex(1 if d in (QPrinter.DuplexLongSide, QPrinter.DuplexAuto) else
                                        2 if d == QPrinter.DuplexShortSide else 0)
        pid = pr.pageLayout().pageSize().id()
        j = self.paper_box.findData(int(pid.value) if hasattr(pid, "value") else int(pid))
        if j >= 0:
            self.paper_box.setCurrentIndex(j)
        self._geo_key = None
        self.refresh()

    # ── 인쇄 ──
    def _save_settings(self):
        s = self.settings
        s.setValue("print/printer", self.printer_name())
        s.setValue("print/paper", self.paper_box.currentData())
        s.setValue("print/gray", self.color_box.currentData())
        s.setValue("print/duplex", self.duplex_box.currentData())

    def build_printer(self, out_file: str | None = None) -> QPrinter:
        name = self.printer_name()
        pr = self._printer if (self._printer is not None and name != PDF_SAVE) else make_printer(name, self.paper_id())
        apply_paper(pr, self.paper_id())
        if name == PDF_SAVE:
            pr.setOutputFormat(QPrinter.PdfFormat)
            pr.setOutputFileName(out_file or "")
        pr.setDocName(self.title)
        pr.setCopyCount(self.copies.value())
        pr.setCollateCopies(True)
        pr.setColorMode(QPrinter.GrayScale if self.color_box.currentData() else QPrinter.Color)
        if self._duplex_ok:
            pr.setDuplex({0: QPrinter.DuplexNone, 1: QPrinter.DuplexLongSide,
                          2: QPrinter.DuplexShortSide}[self.duplex_box.currentData()])
        return pr

    def do_print(self, out_file: str | None = None) -> bool:
        self.refresh()
        if not self.sheets:
            return False
        out = out_file
        if self.printer_name() == PDF_SAVE and not out:
            start = str(Path.home() / f"{Path(self.title).stem}_인쇄용.pdf")
            out, _ = QFileDialog.getSaveFileName(self, "PDF로 저장", start, "PDF 파일 (*.pdf)")
            if not out:
                return False
            if not out.lower().endswith(".pdf"):
                out += ".pdf"
        pr = self.build_printer(out)
        self._save_settings()
        try:
            msg = print_sheets(self, self.doc, pr, self.sheets, bool(self.color_box.currentData()))
        except Exception as e:
            QMessageBox.warning(self, APP_NAME, f"인쇄하지 못했어요.\n\n{e}")
            return False
        if msg is None:
            self.result_msg = "인쇄를 취소했어요."
            return False
        self.result_msg = msg if self.printer_name() != PDF_SAVE else f"PDF로 저장했어요: {Path(out).name}"
        self.accept()
        return True


def print_sheets(parent, doc, printer: QPrinter, sheets, gray: bool) -> str | None:
    """종이마다 쪽들을 그려 프린터로 보낸다. 취소하면 None."""
    dpi = printer.resolution()
    f = dpi / 72
    paint = printer.pageLayout().paintRect(QPageLayout.Point)
    prog = QProgressDialog("인쇄할 종이를 준비하는 중…", "취소", 0, len(sheets), parent)
    prog.setWindowTitle(APP_NAME)
    prog.setWindowModality(Qt.WindowModal)
    prog.setMinimumDuration(300)
    painter = QPainter()
    if not painter.begin(printer):
        prog.close()
        raise RuntimeError("프린터를 시작하지 못했어요. 프린터가 켜져 있고 연결돼 있는지 확인해 주세요.")
    try:
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        for i, items in enumerate(sheets):
            if prog.wasCanceled():
                printer.abort()
                return None
            prog.setValue(i)
            prog.setLabelText(f"종이 {i + 1}/{len(sheets)}장 보내는 중…")
            QApplication.processEvents()
            if i:
                printer.newPage()
            draw_sheet(painter, doc, items, f, (paint.x(), paint.y()), gray, PRINT_DPI / 72)
        prog.setValue(len(sheets))
    finally:
        painter.end()
        prog.close()
    pages = sum(len(s) for s in sheets)
    return f"{pages}쪽을 종이 {len(sheets)}장에 인쇄로 보냈어요."
