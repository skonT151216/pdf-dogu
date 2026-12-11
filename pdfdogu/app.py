"""SkonPDF — 화면(PySide6)."""
from __future__ import annotations

import os
import subprocess
import sys
import traceback
from pathlib import Path

from PySide6.QtCore import QByteArray, QPoint, QRect, QRectF, QSettings, Qt, QThread, Signal
from PySide6.QtGui import (QColor, QFont, QIcon, QPainter, QPen, QPixmap)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QButtonGroup, QComboBox, QDialog, QFileDialog, QFrame,
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMessageBox,
    QProgressBar, QProgressDialog, QPushButton, QRadioButton, QScrollArea, QSpinBox,
    QStackedWidget, QTextBrowser, QVBoxLayout, QWidget)

from . import __version__, core, hwp, updater

APP_NAME = "SkonPDF"
COPYRIGHT = "© 2026 SkonPDF"
FREE_USE = "학교 선생님들을 위해 만들었으며, 누구나 자유롭게 사용할 수 있습니다."
SOURCE_URL = "https://github.com/skonT151216/pdf-dogu"
PINK = "#ec4899"
PINK_DARK = "#db2777"
INK = "#334155"
MUTED = "#64748b"

PDF_EXT = (".pdf",)
IMG_EXT = (".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tif", ".tiff", ".webp")
HWP_EXT = (".hwp", ".hwpx")

# ───────────────────────────── 아이콘(SVG 선 그림) ─────────────────────────────
ICONS = {
    "split": '<circle cx="6" cy="6" r="3"/><path d="M8.12 8.12 12 12"/><path d="M20 4 8.12 15.88"/><circle cx="6" cy="18" r="3"/><path d="M14.8 14.8 20 20"/>',
    "extract": '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"/><path d="M14 2v4a2 2 0 0 0 2 2h4"/><path d="M10 9H8"/><path d="M16 13H8"/><path d="M16 17H8"/>',
    "merge": '<path d="M12.83 2.18a2 2 0 0 0-1.66 0L2.6 6.08a1 1 0 0 0 0 1.83l8.58 3.91a2 2 0 0 0 1.66 0l8.58-3.9a1 1 0 0 0 0-1.83Z"/><path d="m22 17.65-9.17 4.16a2 2 0 0 1-1.66 0L2 17.65"/><path d="m22 12.65-9.17 4.16a2 2 0 0 1-1.66 0L2 12.65"/>',
    "crop": '<path d="M6 2v14a2 2 0 0 0 2 2h14"/><path d="M18 22V8a2 2 0 0 0-2-2H2"/>',
    "compress": '<polyline points="4 14 10 14 10 20"/><polyline points="20 10 14 10 14 4"/><line x1="14" x2="21" y1="10" y2="3"/><line x1="3" x2="10" y1="21" y2="14"/>',
    "rotate": '<path d="M21 12a9 9 0 1 1-9-9c2.52 0 4.93 1 6.74 2.74L21 8"/><path d="M21 3v5h-5"/>',
    "images": '<path d="M18 22H4a2 2 0 0 1-2-2V6"/><path d="m22 13-1.296-1.296a2.41 2.41 0 0 0-3.408 0L11 18"/><circle cx="12" cy="8" r="2"/><rect width="16" height="16" x="6" y="2" rx="2"/>',
    "fileimage": '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"/><path d="M14 2v4a2 2 0 0 0 2 2h4"/><circle cx="10" cy="12" r="2"/><path d="m20 17-1.296-1.296a2.41 2.41 0 0 0-3.408 0L9 22"/>',
    "upload": '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" x2="12" y1="3" y2="15"/>',
}


def icon_pixmap(name: str, color: str, size: int = 24) -> QPixmap:
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
           f'stroke="{color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
           f'{ICONS[name]}</svg>')
    ratio = 2
    pm = QPixmap(size * ratio, size * ratio)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    QSvgRenderer(QByteArray(svg.encode())).render(p)
    p.end()
    pm.setDevicePixelRatio(ratio)
    return pm


def open_folder(path: Path) -> None:
    path = path if path.is_dir() else path.parent
    if os.name == "nt":
        os.startfile(str(path))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


# ───────────────────────────── 메뉴 항목 ─────────────────────────────

class NavButton(QPushButton):
    def __init__(self, icon: str, title: str, sub: str):
        super().__init__()
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setObjectName("nav")
        self.icon_name = icon
        self.setMinimumHeight(66)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(18, 7, 14, 7)
        lay.setSpacing(16)
        self.ic = QLabel()
        self.ic.setFixedSize(26, 26)
        self.ic.setAttribute(Qt.WA_TransparentForMouseEvents)
        text = QVBoxLayout()
        text.setSpacing(2)
        self.t = QLabel(title)
        self.t.setObjectName("navTitle")
        self.s = QLabel(sub)
        self.s.setObjectName("navSub")
        for w in (self.t, self.s):
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
        text.addWidget(self.t)
        text.addWidget(self.s)
        lay.addWidget(self.ic)
        lay.addLayout(text, 1)
        self.toggled.connect(self._refresh)
        self._refresh(False)

    def _refresh(self, on: bool):
        self.ic.setPixmap(icon_pixmap(self.icon_name, "#ffffff" if on else "#475569", 24))
        self.t.setStyleSheet(f"color:{'#fff' if on else '#475569'};")
        self.s.setStyleSheet(f"color:{'#fde7f3' if on else MUTED};")


# ───────────────────────────── 파일 목록(끌어다 놓기) ─────────────────────────────

class FileList(QWidget):
    changed = Signal()

    def __init__(self, exts: tuple, multi: bool = True, reorder: bool = False,
                 hint: str = "", show_pages: bool = True):
        super().__init__()
        self.exts, self.multi, self.show_pages = exts, multi, show_pages
        self.setAcceptDrops(True)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)

        self.drop = QFrame()
        self.drop.setObjectName("drop")
        dl = QVBoxLayout(self.drop)
        dl.setContentsMargins(16, 18, 16, 18)
        ic = QLabel()
        ic.setPixmap(icon_pixmap("upload", PINK, 28))
        ic.setAlignment(Qt.AlignCenter)
        kind = "/".join(e[1:].upper() for e in exts[:4])
        msg = QLabel(hint or f"{kind} 파일을 여기에 끌어다 놓거나")
        msg.setAlignment(Qt.AlignCenter)
        msg.setObjectName("muted")
        btn = QPushButton("파일 선택")
        btn.setObjectName("ghost")
        btn.setCursor(Qt.PointingHandCursor)
        btn.clicked.connect(self.browse)
        dl.addWidget(ic)
        dl.addWidget(msg)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(btn)
        row.addStretch()
        dl.addLayout(row)
        v.addWidget(self.drop)

        self.list = QListWidget()
        self.list.setObjectName("files")
        self.list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        if reorder:
            self.list.setDragDropMode(QAbstractItemView.InternalMove)
            self.list.model().rowsMoved.connect(lambda *a: self.changed.emit())
        self.list.setMinimumHeight(60)
        self.list.setMaximumHeight(170)
        self.list.currentRowChanged.connect(lambda *_: self.changed.emit())
        v.addWidget(self.list, 1)

        bar = QHBoxLayout()
        self.count = QLabel("")
        self.count.setObjectName("muted")
        bar.addWidget(self.count)
        bar.addStretch()
        buttons = [("빼기", self.remove_selected), ("모두 지우기", self.clear)]
        if reorder:
            buttons = [("▲ 위로", lambda: self.move(-1)), ("▼ 아래로", lambda: self.move(1))] + buttons
        for label, fn in buttons:
            b = QPushButton(label)
            b.setObjectName("small")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(fn)
            bar.addWidget(b)
        v.addLayout(bar)
        self._update()

    # 끌어다 놓기
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        paths = []
        for u in e.mimeData().urls():
            p = Path(u.toLocalFile())
            if p.is_dir():
                paths += sorted(x for x in p.iterdir() if x.suffix.lower() in self.exts)
            else:
                paths.append(p)
        self.add([str(p) for p in paths])

    def browse(self):
        pat = " ".join(f"*{e}" for e in self.exts)
        if self.multi:
            files, _ = QFileDialog.getOpenFileNames(self, "파일 선택", "", f"지원 파일 ({pat})")
        else:
            f, _ = QFileDialog.getOpenFileName(self, "파일 선택", "", f"지원 파일 ({pat})")
            files = [f] if f else []
        self.add(files)

    def add(self, files):
        bad = []
        if not self.multi:
            self.list.clear()
            files = files[:1]
        existing = set(self.paths())
        for f in files:
            if not f:
                continue
            if Path(f).suffix.lower() not in self.exts:
                bad.append(Path(f).name)
                continue
            if f in existing:
                continue
            label = Path(f).name
            if self.show_pages and f.lower().endswith(".pdf"):
                try:
                    label += f"   ·  {core.page_count(f)}쪽"
                except Exception:
                    label += "   ·  열 수 없음"
            it = QListWidgetItem(label)
            it.setData(Qt.UserRole, f)
            it.setToolTip(f)
            self.list.addItem(it)
            existing.add(f)
        if self.list.currentRow() < 0 and self.list.count():
            self.list.setCurrentRow(0)
        self._update()
        if bad:
            QMessageBox.information(self, APP_NAME, "지원하지 않는 파일은 뺐어요:\n" + "\n".join(bad[:10]))

    def remove_selected(self):
        for it in self.list.selectedItems():
            self.list.takeItem(self.list.row(it))
        self._update()

    def clear(self):
        self.list.clear()
        self._update()

    def move(self, d):
        r = self.list.currentRow()
        if r < 0 or not (0 <= r + d < self.list.count()):
            return
        it = self.list.takeItem(r)
        self.list.insertItem(r + d, it)
        self.list.setCurrentRow(r + d)
        self.changed.emit()

    def paths(self) -> list[str]:
        return [self.list.item(i).data(Qt.UserRole) for i in range(self.list.count())]

    def current(self) -> str | None:
        it = self.list.currentItem()
        return it.data(Qt.UserRole) if it else None

    def _update(self):
        n = self.list.count()
        self.list.setVisible(n > 0)
        self.count.setText(f"{n}개 파일" if n else "")
        self.changed.emit()


# ───────────────────────────── 저장 위치 ─────────────────────────────

class OutputBox(QWidget):
    def __init__(self, filename: str | None = None):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        self.same = QRadioButton("원본 파일과 같은 폴더")
        self.other = QRadioButton("다른 폴더")
        self.same.setChecked(True)
        self.folder = QLineEdit()
        self.folder.setPlaceholderText("저장할 폴더")
        self.folder.setEnabled(False)
        pick = QPushButton("찾아보기")
        pick.setObjectName("small")
        pick.clicked.connect(self._pick)
        self.other.toggled.connect(self.folder.setEnabled)
        r1 = QHBoxLayout()
        r1.addWidget(self.same)
        r1.addWidget(self.other)
        r1.addWidget(self.folder, 1)
        r1.addWidget(pick)
        v.addLayout(r1)
        self.name = None
        if filename is not None:
            r2 = QHBoxLayout()
            r2.addWidget(QLabel("파일 이름"))
            self.name = QLineEdit(filename)
            r2.addWidget(self.name, 1)
            r2.addWidget(QLabel(".pdf"))
            v.addLayout(r2)

    def _pick(self):
        d = QFileDialog.getExistingDirectory(self, "저장할 폴더")
        if d:
            self.other.setChecked(True)
            self.folder.setText(d)

    def out_dir(self) -> str | None:
        if self.other.isChecked():
            if not self.folder.text().strip():
                raise ValueError("저장할 폴더를 골라 주세요.")
            return self.folder.text().strip()
        return None

    def out_file(self, first_src: str) -> str:
        d = self.out_dir() or str(Path(first_src).parent)
        name = (self.name.text().strip() if self.name else "") or "결과"
        name = name[:-4] if name.lower().endswith(".pdf") else name
        for ch in '\\/:*?"<>|':
            name = name.replace(ch, "_")
        return str(Path(d) / f"{name}.pdf")


# ───────────────────────────── 작업 스레드 ─────────────────────────────

class Worker(QThread):
    progress = Signal(int, int, str)
    done = Signal(object, object)  # outs, errors
    failed = Signal(str)

    def __init__(self, jobs):
        """jobs: [(이름, 함수)] — 함수는 progress 콜백을 받아 결과 목록을 돌려준다."""
        super().__init__()
        self.jobs = jobs

    def run(self):
        outs, errors = [], []
        n = len(self.jobs)
        for i, (name, fn) in enumerate(self.jobs):
            def cb(c, t, m, i=i, name=name):
                frac = (c / t) if t else 0
                self.progress.emit(int((i + frac) / n * 1000), 1000,
                                   f"{name} — {m}" if n > 1 else m)
            try:
                res = fn(cb)
                outs += list(res)
                errors += getattr(res, "errors", [])
            except Exception as e:
                if n == 1:
                    self.failed.emit(str(e) or traceback.format_exc())
                    return
                errors.append(f"{name}: {e}")
        self.done.emit(outs, errors)


# ───────────────────────────── 기능 화면의 공통 틀 ─────────────────────────────

def card(title: str | None = None) -> tuple[QFrame, QVBoxLayout]:
    f = QFrame()
    f.setObjectName("card")
    v = QVBoxLayout(f)
    v.setContentsMargins(20, 16, 20, 18)
    v.setSpacing(10)
    if title:
        t = QLabel(title)
        t.setObjectName("cardTitle")
        v.addWidget(t)
    return f, v


def hint(text: str) -> QLabel:
    l = QLabel(text)
    l.setObjectName("muted")
    l.setWordWrap(True)
    return l


class ToolPage(QWidget):
    title = ""
    desc = ""

    def __init__(self):
        super().__init__()
        self.worker = None
        self.last_out: Path | None = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        body = QWidget()
        body.setObjectName("body")
        scroll.setWidget(body)
        outer.addWidget(scroll)
        self.v = QVBoxLayout(body)
        self.v.setContentsMargins(36, 30, 36, 24)
        self.v.setSpacing(16)
        h = QLabel(self.title)
        h.setObjectName("h1")
        d = QLabel(self.desc)
        d.setObjectName("muted")
        d.setWordWrap(True)
        self.v.addWidget(h)
        self.v.addWidget(d)
        self.build()

        # 실행 영역
        run_card, rv = card()
        row = QHBoxLayout()
        self.status = QLabel("파일을 넣고 실행을 누르세요.")
        self.status.setObjectName("muted")
        self.status.setWordWrap(True)
        self.open_btn = QPushButton("결과 폴더 열기")
        self.open_btn.setObjectName("ghost")
        self.open_btn.setVisible(False)
        self.open_btn.clicked.connect(lambda: self.last_out and open_folder(self.last_out))
        self.run_btn = QPushButton(self.run_label())
        self.run_btn.setObjectName("primary")
        self.run_btn.setCursor(Qt.PointingHandCursor)
        self.run_btn.clicked.connect(self._start)
        row.addWidget(self.status, 1)
        row.addWidget(self.open_btn)
        row.addWidget(self.run_btn)
        rv.addLayout(row)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
        self.bar.setVisible(False)
        rv.addWidget(self.bar)
        self.v.addWidget(run_card)
        self.v.addStretch()

    def run_label(self) -> str:
        return "실행"

    def build(self):  # 각 화면이 채운다
        pass

    def jobs(self) -> list:  # [(이름, fn(progress))]
        raise NotImplementedError

    def _start(self):
        try:
            jobs = self.jobs()
        except Exception as e:
            QMessageBox.warning(self, APP_NAME, str(e))
            return
        if not jobs:
            QMessageBox.information(self, APP_NAME, "먼저 파일을 넣어 주세요.")
            return
        self.run_btn.setEnabled(False)
        self.open_btn.setVisible(False)
        self.bar.setVisible(True)
        self.bar.setRange(0, 1000)
        self.bar.setValue(0)
        self.status.setText("작업을 시작합니다…")
        self.worker = Worker(jobs)
        self.worker.progress.connect(self._on_progress)
        self.worker.done.connect(self._on_done)
        self.worker.failed.connect(self._on_failed)
        self.worker.start()

    def _on_progress(self, c, t, m):
        self.bar.setValue(c)
        self.status.setText(m)

    def _finish(self):
        self.run_btn.setEnabled(True)
        self.bar.setVisible(False)

    def _on_done(self, outs, errors):
        self._finish()
        if outs:
            self.last_out = Path(outs[0])
            self.open_btn.setVisible(True)
        msg = self.summary(outs)
        self.status.setText(msg)
        if errors:
            QMessageBox.warning(self, APP_NAME, "일부 파일은 처리하지 못했어요:\n\n" + "\n".join(errors[:15]))

    def _on_failed(self, err):
        self._finish()
        self.status.setText("처리하지 못했어요.")
        QMessageBox.warning(self, APP_NAME, err)

    def summary(self, outs) -> str:
        if not outs:
            return "만들어진 파일이 없어요."
        if len(outs) == 1:
            return f"완료! {Path(outs[0]).name}"
        return f"완료! 파일 {len(outs)}개를 만들었어요."


def page_field(placeholder="비워 두면 전체 페이지") -> QLineEdit:
    e = QLineEdit()
    e.setPlaceholderText(placeholder)
    return e


def form_row(label, *widgets, stretch_last=True):
    r = QHBoxLayout()
    l = QLabel(label)
    l.setMinimumWidth(92)
    r.addWidget(l)
    has_edit = False
    for i, w in enumerate(widgets):
        if isinstance(w, str):
            r.addWidget(QLabel(w))
        elif isinstance(w, QHBoxLayout):
            r.addLayout(w, 1)
            has_edit = True
        else:
            is_edit = isinstance(w, QLineEdit)
            has_edit |= is_edit
            r.addWidget(w, 1 if is_edit else 0)
    if not has_edit:
        r.addStretch()
    return r


def radio_group(options: list[tuple[str, str]], default: str) -> tuple[QHBoxLayout, QButtonGroup, dict]:
    r = QHBoxLayout()
    g = QButtonGroup()
    btns = {}
    for key, label in options:
        b = QRadioButton(label)
        b.setProperty("key", key)
        g.addButton(b)
        r.addWidget(b)
        btns[key] = b
        if key == default:
            b.setChecked(True)
    r.addStretch()
    return r, g, btns


def checked_key(g: QButtonGroup) -> str:
    return g.checkedButton().property("key")


# ───────────────────────────── 1. 분할 ─────────────────────────────

class SplitPage(ToolPage):
    title, desc = "분할", "PDF를 정한 쪽수마다, 또는 원하는 범위마다 여러 파일로 나눕니다."

    def build(self):
        c, v = card("1. PDF 선택")
        self.files = FileList(PDF_EXT)
        v.addWidget(self.files)
        self.v.addWidget(c)
        c, v = card("2. 나누는 방법")
        r, self.mode, b = radio_group([("every", "정한 쪽수마다"), ("ranges", "범위를 직접 지정")], "every")
        v.addLayout(r)
        self.every = QSpinBox()
        self.every.setRange(1, 9999)
        self.every.setValue(1)
        self.every.setSuffix(" 쪽씩")
        v.addLayout(form_row("쪽수", self.every))
        self.ranges = QLineEdit()
        self.ranges.setPlaceholderText("예: 1-3, 4-6, 7-   → 3개 파일")
        self.ranges.setEnabled(False)
        v.addLayout(form_row("범위", self.ranges))
        b["ranges"].toggled.connect(self.ranges.setEnabled)
        b["ranges"].toggled.connect(lambda on: self.every.setEnabled(not on))
        v.addWidget(hint("범위마다 파일 하나가 만들어져요. '7-'은 7쪽부터 끝까지입니다."))
        self.v.addWidget(c)
        c, v = card("3. 저장 위치")
        self.out = OutputBox()
        v.addWidget(self.out)
        self.v.addWidget(c)

    def jobs(self):
        d, mode = self.out.out_dir(), checked_key(self.mode)
        if mode == "ranges" and not self.ranges.text().strip():
            raise ValueError("나눌 범위를 입력해 주세요.")
        return [(Path(f).name, lambda cb, f=f: core.split_pdf(
            f, d, mode=mode, every=self.every.value(), ranges=self.ranges.text(), progress=cb))
            for f in self.files.paths()]


# ───────────────────────────── 2. 페이지 추출 ─────────────────────────────

class ExtractPage(ToolPage):
    title, desc = "페이지 추출", "필요한 페이지만 골라 새 PDF로 저장합니다. 적은 순서대로 담겨요."

    def build(self):
        c, v = card("1. PDF 선택")
        self.files = FileList(PDF_EXT)
        v.addWidget(self.files)
        self.v.addWidget(c)
        c, v = card("2. 가져올 페이지")
        self.pages = QLineEdit()
        self.pages.setPlaceholderText("예: 1, 3-5, 10-")
        v.addLayout(form_row("페이지", self.pages))
        v.addWidget(hint("여러 파일을 넣으면 각 파일에서 같은 페이지를 뽑아요. '5, 1'처럼 쓰면 순서도 바뀝니다."))
        self.v.addWidget(c)
        c, v = card("3. 저장 위치")
        self.out = OutputBox()
        v.addWidget(self.out)
        self.v.addWidget(c)

    def jobs(self):
        if not self.pages.text().strip():
            raise ValueError("가져올 페이지를 입력해 주세요. (예: 1, 3-5)")
        d, pg = self.out.out_dir(), self.pages.text()
        return [(Path(f).name, lambda cb, f=f: core.extract_pages(f, pg, d, progress=cb))
                for f in self.files.paths()]


# ───────────────────────────── 3. 합치기 ─────────────────────────────

class MergePage(ToolPage):
    title, desc = "합치기", "여러 PDF를 목록 순서대로 하나로 묶습니다. 끌어서 순서를 바꿀 수 있어요."

    def run_label(self):
        return "합치기"

    def build(self):
        c, v = card("1. PDF 선택 (위에서부터 차례로)")
        self.files = FileList(PDF_EXT, reorder=True)
        v.addWidget(self.files)
        self.v.addWidget(c)
        c, v = card("2. 저장")
        self.out = OutputBox(filename="합친 문서")
        v.addWidget(self.out)
        self.v.addWidget(c)

    def jobs(self):
        files = self.files.paths()
        if not files:
            return []
        out = self.out.out_file(files[0])
        return [("합치기", lambda cb: core.merge_pdfs(files, out, progress=cb))]


# ───────────────────────────── 4. 영역 자르기 ─────────────────────────────

class CropCanvas(QLabel):
    """페이지 미리보기 위에 마우스로 사각형을 그려 영역을 고른다."""
    selected = Signal()

    def __init__(self):
        super().__init__()
        self.setMinimumSize(360, 520)
        self.setAlignment(Qt.AlignCenter)
        self.setObjectName("canvas")
        self.setCursor(Qt.CrossCursor)
        self.pm: QPixmap | None = None
        self.frac: tuple[float, float, float, float] | None = None
        self._drag: QPoint | None = None
        self._cur: QPoint | None = None

    def set_page(self, png: bytes | None):
        if png is None:
            self.pm = None
            self.setText("왼쪽에서 PDF를 넣으면 여기에 첫 페이지가 보여요.")
        else:
            pm = QPixmap()
            pm.loadFromData(png)
            self.pm = pm
            self.setText("")
        self.update()

    def img_rect(self) -> QRect:
        if not self.pm:
            return QRect()
        pw, ph = self.pm.width(), self.pm.height()
        k = min((self.width() - 16) / pw, (self.height() - 16) / ph, 1.0)
        w, h = int(pw * k), int(ph * k)
        return QRect((self.width() - w) // 2, (self.height() - h) // 2, w, h)

    def mousePressEvent(self, e):
        if self.pm and self.img_rect().contains(e.position().toPoint()):
            self._drag = e.position().toPoint()
            self._cur = self._drag

    def mouseMoveEvent(self, e):
        if self._drag:
            self._cur = e.position().toPoint()
            self._set_from_drag()

    def mouseReleaseEvent(self, e):
        if self._drag:
            self._cur = e.position().toPoint()
            self._set_from_drag()
            self._drag = None
            self.selected.emit()

    def _set_from_drag(self):
        ir = self.img_rect()
        r = QRect(self._drag, self._cur).normalized() & ir
        if r.width() < 4 or r.height() < 4:
            return
        self.frac = ((r.left() - ir.left()) / ir.width(), (r.top() - ir.top()) / ir.height(),
                     (r.right() - ir.left()) / ir.width(), (r.bottom() - ir.top()) / ir.height())
        self.update()

    def paintEvent(self, e):
        super().paintEvent(e)
        if not self.pm:
            return
        p = QPainter(self)
        ir = self.img_rect()
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawPixmap(ir, self.pm)
        p.setPen(QPen(QColor("#e2e8f0"), 1))
        p.drawRect(ir.adjusted(0, 0, -1, -1))
        if self.frac:
            x0, y0, x1, y1 = self.frac
            sel = QRectF(ir.left() + x0 * ir.width(), ir.top() + y0 * ir.height(),
                         (x1 - x0) * ir.width(), (y1 - y0) * ir.height())
            shade = QColor(15, 23, 42, 110)
            full = QRectF(ir)
            p.fillRect(QRectF(full.left(), full.top(), full.width(), sel.top() - full.top()), shade)
            p.fillRect(QRectF(full.left(), sel.bottom(), full.width(), full.bottom() - sel.bottom()), shade)
            p.fillRect(QRectF(full.left(), sel.top(), sel.left() - full.left(), sel.height()), shade)
            p.fillRect(QRectF(sel.right(), sel.top(), full.right() - sel.right(), sel.height()), shade)
            p.setPen(QPen(QColor(PINK), 2, Qt.DashLine))
            p.drawRect(sel)
        p.end()


class CropPage(ToolPage):
    title, desc = "영역 자르기", "미리보기에서 남길 부분을 끌어서 고르세요. 글자는 그림이 아니라 글자 그대로 유지됩니다."

    def build(self):
        c, v = card("1. PDF 선택")
        self.files = FileList(PDF_EXT)
        self.files.changed.connect(self._load_preview)
        v.addWidget(self.files)
        self.v.addWidget(c)

        c, v = card("2. 남길 영역 고르기")
        row = QHBoxLayout()
        self.canvas = CropCanvas()
        self.canvas.set_page(None)
        self.canvas.selected.connect(self._sel_changed)
        row.addWidget(self.canvas, 3)
        side = QVBoxLayout()
        self.pno = QSpinBox()
        self.pno.setMinimum(1)
        self.pno.setPrefix("미리보기 ")
        self.pno.setSuffix(" 쪽")
        self.pno.valueChanged.connect(self._load_preview)
        side.addWidget(self.pno)
        self.sel_lbl = hint("아직 고른 영역이 없어요.")
        side.addWidget(self.sel_lbl)
        reset = QPushButton("다시 고르기")
        reset.setObjectName("small")
        reset.clicked.connect(self._reset)
        side.addWidget(reset)
        side.addSpacing(10)
        side.addWidget(QLabel("적용할 페이지"))
        self.pages = page_field()
        side.addWidget(self.pages)
        side.addWidget(hint("같은 비율의 영역이 각 페이지에 똑같이 적용돼요."))
        side.addStretch()
        row.addLayout(side, 2)
        v.addLayout(row)
        self.v.addWidget(c)

        c, v = card("3. 저장 위치")
        self.out = OutputBox()
        v.addWidget(self.out)
        self.v.addWidget(c)

    def _load_preview(self):
        f = self.files.current()
        if not f:
            self.canvas.set_page(None)
            return
        try:
            n = core.page_count(f)
            self.pno.blockSignals(True)
            self.pno.setMaximum(n)
            self.pno.blockSignals(False)
            png, _, _ = core.render_page_png(f, self.pno.value() - 1, 520, 640)
            self.canvas.set_page(png)
        except Exception as e:
            self.canvas.set_page(None)
            self.canvas.setText(f"미리보기를 열 수 없어요: {e}")

    def _sel_changed(self):
        x0, y0, x1, y1 = self.canvas.frac
        self.sel_lbl.setText(f"선택 영역: 가로 {x0*100:.0f}~{x1*100:.0f}%, 세로 {y0*100:.0f}~{y1*100:.0f}%")

    def _reset(self):
        self.canvas.frac = None
        self.canvas.update()
        self.sel_lbl.setText("아직 고른 영역이 없어요.")

    def jobs(self):
        if self.files.paths() and not self.canvas.frac:
            raise ValueError("미리보기에서 남길 영역을 마우스로 끌어 골라 주세요.")
        fr, d, pg = self.canvas.frac, self.out.out_dir(), self.pages.text()
        return [(Path(f).name, lambda cb, f=f: core.crop_pdf(f, fr, pg, d, progress=cb))
                for f in self.files.paths()]


# ───────────────────────────── 5. 용량 줄이기 ─────────────────────────────

class CompressPage(ToolPage):
    title, desc = "용량 줄이기", "PDF 안의 사진을 다시 압축하고 불필요한 데이터를 정리해 파일 크기를 줄입니다."

    def build(self):
        c, v = card("1. PDF 선택")
        self.files = FileList(PDF_EXT)
        v.addWidget(self.files)
        self.v.addWidget(c)
        c, v = card("2. 화질")
        r, self.q, _ = radio_group([("high", "높은 화질 (인쇄용)"), ("medium", "보통 (추천)"),
                                    ("low", "작은 용량 (메신저·메일용)")], "medium")
        v.addLayout(r)
        v.addWidget(hint("사진이 많은 PDF일수록 많이 줄어요. 글자만 있는 PDF는 크게 줄지 않을 수 있습니다."))
        self.v.addWidget(c)
        c, v = card("3. 저장 위치")
        self.out = OutputBox()
        v.addWidget(self.out)
        self.v.addWidget(c)

    def jobs(self):
        d, q = self.out.out_dir(), checked_key(self.q)
        self._srcs = self.files.paths()
        return [(Path(f).name, lambda cb, f=f: core.compress_pdf(f, q, d, progress=cb)) for f in self._srcs]

    def summary(self, outs):
        if not outs:
            return "만들어진 파일이 없어요."
        before = sum(Path(s).stat().st_size for s in self._srcs)
        after = sum(Path(o).stat().st_size for o in outs)
        pct = (1 - after / before) * 100 if before else 0
        return f"완료! {core.human_size(before)} → {core.human_size(after)} ({pct:.0f}% 줄었어요)"


# ───────────────────────────── 6. 회전·대칭 ─────────────────────────────

class RotatePage(ToolPage):
    title, desc = "회전·대칭", "페이지 방향을 돌리거나 좌우·상하로 뒤집습니다."

    def build(self):
        c, v = card("1. PDF 선택")
        self.files = FileList(PDF_EXT)
        v.addWidget(self.files)
        self.v.addWidget(c)
        c, v = card("2. 방향")
        r, self.rot, _ = radio_group([("0", "회전 안 함"), ("90", "오른쪽 90°"), ("180", "180°"),
                                      ("270", "왼쪽 90°")], "90")
        v.addLayout(form_row("회전", r))
        r2, self.flip, _ = radio_group([("", "반전 안 함"), ("h", "좌우 반전"), ("v", "상하 반전")], "")
        v.addLayout(form_row("반전", r2))
        self.pages = page_field()
        v.addLayout(form_row("적용할 페이지", self.pages))
        self.v.addWidget(c)
        c, v = card("3. 저장 위치")
        self.out = OutputBox()
        v.addWidget(self.out)
        self.v.addWidget(c)

    def jobs(self):
        d, rot, fl, pg = self.out.out_dir(), int(checked_key(self.rot)), checked_key(self.flip), self.pages.text()
        return [(Path(f).name, lambda cb, f=f: core.rotate_flip_pdf(f, rot, fl, pg, d, progress=cb))
                for f in self.files.paths()]


# ───────────────────────────── 이미지 형식 고르기(공통) ─────────────────────────────

def image_options(v: QVBoxLayout):
    r, fmt, _ = radio_group([("png", "PNG (선명)"), ("jpg", "JPG (작은 용량)")], "png")
    v.addLayout(form_row("형식", r))
    dpi = QComboBox()
    for label, val in [("96 dpi — 화면용", 96), ("150 dpi — 보통 (추천)", 150),
                       ("200 dpi — 선명", 200), ("300 dpi — 인쇄용", 300)]:
        dpi.addItem(label, val)
    dpi.setCurrentIndex(1)
    v.addLayout(form_row("해상도", dpi))
    return fmt, dpi


# ───────────────────────────── 7. PDF → 이미지 ─────────────────────────────

class PdfToImagePage(ToolPage):
    title, desc = "PDF → 이미지", "PDF의 각 페이지를 PNG 또는 JPG 그림 파일로 한꺼번에 저장합니다."

    def build(self):
        c, v = card("1. PDF 선택")
        self.files = FileList(PDF_EXT)
        v.addWidget(self.files)
        self.v.addWidget(c)
        c, v = card("2. 이미지 설정")
        self.fmt, self.dpi = image_options(v)
        self.pages = page_field()
        v.addLayout(form_row("페이지", self.pages))
        v.addWidget(hint("여러 쪽이면 PDF 이름으로 된 폴더 안에 '이름_01.png'처럼 저장돼요."))
        self.v.addWidget(c)
        c, v = card("3. 저장 위치")
        self.out = OutputBox()
        v.addWidget(self.out)
        self.v.addWidget(c)

    def jobs(self):
        d, fmt, dpi, pg = self.out.out_dir(), checked_key(self.fmt), self.dpi.currentData(), self.pages.text()
        return [(Path(f).name, lambda cb, f=f: core.pdf_to_images(f, fmt, dpi, pg, d, progress=cb))
                for f in self.files.paths()]


# ───────────────────────────── 8. 이미지 → PDF ─────────────────────────────

class ImageToPdfPage(ToolPage):
    title, desc = "이미지 → PDF", "여러 이미지를 목록 순서대로 한 PDF에 담습니다. 사진 방향은 자동으로 맞춰요."

    def build(self):
        c, v = card("1. 이미지 선택 (위에서부터 차례로)")
        self.files = FileList(IMG_EXT, reorder=True, show_pages=False,
                              hint="PNG·JPG 등 이미지를 여기에 끌어다 놓거나 (폴더째 넣어도 돼요)")
        v.addWidget(self.files)
        self.v.addWidget(c)
        c, v = card("2. 용지")
        self.size = QComboBox()
        for label, key in [("A4 (가로·세로 자동)", "A4"), ("B5 (가로·세로 자동)", "B5"),
                           ("Letter (가로·세로 자동)", "Letter"), ("이미지 크기 그대로", "image")]:
            self.size.addItem(label, key)
        v.addLayout(form_row("용지 크기", self.size))
        self.margin = QSpinBox()
        self.margin.setRange(0, 40)
        self.margin.setValue(10)
        self.margin.setSuffix(" mm")
        v.addLayout(form_row("여백", self.margin))
        self.v.addWidget(c)
        c, v = card("3. 저장")
        self.out = OutputBox(filename="이미지 모음")
        v.addWidget(self.out)
        self.v.addWidget(c)

    def jobs(self):
        files = self.files.paths()
        if not files:
            return []
        out, size, m = self.out.out_file(files[0]), self.size.currentData(), self.margin.value()
        return [("이미지 → PDF", lambda cb: core.images_to_pdf(files, out, size, m, progress=cb))]


# ───────────────────────────── 9·10. 한글 변환 ─────────────────────────────

class HwpNotice(QFrame):
    def __init__(self):
        super().__init__()
        self.setObjectName("notice")
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 12, 16, 12)
        ok, msg = hwp.hwp_available()
        text = ("이 PC에 설치된 한컴오피스 한글로 변환해서 원본과 똑같은 모양으로 나옵니다. "
                "변환하는 동안 한글이 화면에 보이지 않게 잠깐 실행돼요.") if ok else f"⚠ {msg}"
        l = QLabel(text)
        l.setWordWrap(True)
        v.addWidget(l)


class HwpToPdfPage(ToolPage):
    title, desc = "한글 → PDF", "HWP·HWPX 파일을 PDF로 한꺼번에 바꿉니다."

    def build(self):
        self.v.addWidget(HwpNotice())
        c, v = card("1. 한글 파일 선택")
        self.files = FileList(HWP_EXT, show_pages=False,
                              hint="HWP·HWPX 파일을 여기에 끌어다 놓거나 (폴더째 넣어도 돼요)")
        v.addWidget(self.files)
        self.v.addWidget(c)
        c, v = card("2. 저장 위치")
        self.out = OutputBox()
        v.addWidget(self.out)
        self.v.addWidget(c)

    def jobs(self):
        files, d = self.files.paths(), self.out.out_dir()
        if not files:
            return []
        return [("한글 → PDF", lambda cb: hwp.hwp_to_pdf(files, d, progress=cb))]


class HwpToImagePage(ToolPage):
    title, desc = "한글 → 이미지", "HWP·HWPX 파일의 각 쪽을 PNG 또는 JPG 그림으로 저장합니다."

    def build(self):
        self.v.addWidget(HwpNotice())
        c, v = card("1. 한글 파일 선택")
        self.files = FileList(HWP_EXT, show_pages=False,
                              hint="HWP·HWPX 파일을 여기에 끌어다 놓거나 (폴더째 넣어도 돼요)")
        v.addWidget(self.files)
        self.v.addWidget(c)
        c, v = card("2. 이미지 설정")
        self.fmt, self.dpi = image_options(v)
        self.v.addWidget(c)
        c, v = card("3. 저장 위치")
        self.out = OutputBox()
        v.addWidget(self.out)
        self.v.addWidget(c)

    def jobs(self):
        files, d = self.files.paths(), self.out.out_dir()
        fmt, dpi = checked_key(self.fmt), self.dpi.currentData()
        if not files:
            return []
        return [("한글 → 이미지", lambda cb: hwp.hwp_to_images(files, fmt, dpi, d, progress=cb))]


# ───────────────────────────── 메인 창 ─────────────────────────────

TOOLS = [
    ("split", "분할", "페이지 수로 나누기", SplitPage),
    ("extract", "페이지 추출", "필요한 페이지만 저장", ExtractPage),
    ("merge", "합치기", "여러 PDF 순서대로 결합", MergePage),
    ("crop", "영역 자르기", "텍스트를 유지한 채 크롭", CropPage),
    ("compress", "용량 줄이기", "화질별 파일 압축", CompressPage),
    ("rotate", "회전·대칭", "페이지 방향과 반전", RotatePage),
    ("images", "PDF→이미지", "PNG·JPG로 일괄 저장", PdfToImagePage),
    ("fileimage", "이미지→PDF", "여러 이미지를 한 PDF로", ImageToPdfPage),
    ("extract", "한글→PDF", "HWP·HWPX 일괄 변환", HwpToPdfPage),
    ("images", "한글→이미지", "HWP·HWPX를 PNG·JPG로", HwpToImagePage),
]

STYLE = f"""
* {{ color: {INK}; font-size: 14px; }}
QMainWindow, #root {{ background: #fff7fb; }}
#side {{ background: #fff5fa; border: 1px solid #f5d0e3; border-radius: 22px; }}
#brand {{ font-size: 19px; font-weight: 800; color: {PINK_DARK}; padding: 4px 8px 10px 8px; }}
#navScroll, #navBody {{ background: transparent; }}
QPushButton#nav {{ background: transparent; border: 3px solid transparent; border-radius: 18px; text-align: left; }}
QPushButton#nav:hover {{ background: #fde7f3; }}
QPushButton#nav:checked {{ background: {PINK}; border: 3px solid #2563eb; }}
#navTitle {{ font-size: 16px; font-weight: 800; }}
#navSub {{ font-size: 13px; }}
#body {{ background: #fff7fb; }}
#h1 {{ font-size: 26px; font-weight: 800; color: #0f172a; }}
#muted {{ color: {MUTED}; font-size: 13px; }}
#copyright {{ color: {MUTED}; font-size: 11px; }}
#card {{ background: #ffffff; border: 1px solid #f3dbe8; border-radius: 16px; }}
#cardTitle {{ font-size: 15px; font-weight: 800; color: #0f172a; }}
#notice {{ background: #eff6ff; border: 1px solid #bfdbfe; border-radius: 12px; }}
#drop {{ background: #fff7fb; border: 2px dashed #f9a8d4; border-radius: 14px; }}
#files {{ border: 1px solid #f1e3ea; border-radius: 10px; padding: 4px; background: #fff; }}
#files::item {{ padding: 7px 8px; border-radius: 6px; }}
#files::item:selected {{ background: #fce7f3; color: #831843; }}
#canvas {{ background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 12px; color: {MUTED}; }}
QPushButton#primary {{ background: {PINK}; color: white; border: none; border-radius: 12px;
    padding: 11px 30px; font-size: 15px; font-weight: 800; }}
QPushButton#primary:hover {{ background: {PINK_DARK}; }}
QPushButton#primary:disabled {{ background: #f9a8d4; }}
QPushButton#ghost {{ background: white; color: {PINK_DARK}; border: 1px solid #f9a8d4;
    border-radius: 10px; padding: 8px 18px; font-weight: 700; }}
QPushButton#ghost:hover {{ background: #fdf2f8; }}
QPushButton#small {{ background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; padding: 5px 12px; font-size: 13px; }}
QPushButton#small:hover {{ background: #f1f5f9; }}
QLineEdit, QSpinBox, QComboBox {{ background: white; border: 1px solid #e2e8f0; border-radius: 8px; padding: 6px 9px; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox QAbstractItemView {{ background: white; selection-background-color: #fce7f3; selection-color: #831843; }}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus {{ border: 1px solid {PINK}; }}
QLineEdit:disabled, QSpinBox:disabled {{ background: #f8fafc; color: #94a3b8; }}
QRadioButton {{ spacing: 6px; padding-right: 12px; }}
QRadioButton::indicator:checked {{ image: none; background: {PINK}; border: 4px solid #fce7f3; border-radius: 8px; width: 8px; height: 8px; }}
QProgressBar {{ background: #fce7f3; border: none; border-radius: 3px; }}
QProgressBar::chunk {{ background: {PINK}; border-radius: 3px; }}
QScrollArea {{ background: transparent; }}
QScrollBar:vertical {{ width: 10px; background: transparent; }}
QScrollBar::handle:vertical {{ background: #f5d0e3; border-radius: 5px; min-height: 40px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
"""


def _tidy_spinboxes(root: QWidget):
    for sb in root.findChildren(QSpinBox):
        sb.setButtonSymbols(QSpinBox.NoButtons)
        sb.setMinimumWidth(130)
        sb.setAlignment(Qt.AlignCenter)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME}  v{__version__}")
        self.resize(1180, 820)
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        h = QHBoxLayout(root)
        h.setContentsMargins(18, 18, 0, 18)
        h.setSpacing(6)

        side = QFrame()
        side.setObjectName("side")
        side.setFixedWidth(300)
        sv = QVBoxLayout(side)
        sv.setContentsMargins(14, 16, 14, 16)
        sv.setSpacing(4)
        brand = QLabel(APP_NAME)
        brand.setObjectName("brand")
        sv.addWidget(brand)
        nav_scroll = QScrollArea()
        nav_scroll.setWidgetResizable(True)
        nav_scroll.setFrameShape(QFrame.NoFrame)
        nav_scroll.setObjectName("navScroll")
        nav_body = QWidget()
        nav_body.setObjectName("navBody")
        nv = QVBoxLayout(nav_body)
        nv.setContentsMargins(0, 0, 0, 0)
        nv.setSpacing(3)
        nav_scroll.setWidget(nav_body)
        sv.addWidget(nav_scroll, 1)
        foot = QHBoxLayout()
        foot.setContentsMargins(8, 6, 4, 0)
        self.ver_lbl = QLabel(f"버전 {__version__}")
        self.ver_lbl.setObjectName("muted")
        upd = QPushButton("업데이트 확인")
        upd.setObjectName("small")
        upd.setCursor(Qt.PointingHandCursor)
        upd.clicked.connect(lambda: self.check_update(manual=True))
        foot.addWidget(self.ver_lbl)
        foot.addStretch()
        foot.addWidget(upd)
        sv.addLayout(foot)
        cr = QLabel(f"{COPYRIGHT}<br>{FREE_USE} <a href='#about'>정보</a>")
        cr.setObjectName("copyright")
        cr.setWordWrap(True)
        cr.setContentsMargins(8, 4, 4, 0)
        cr.linkActivated.connect(lambda _=None: self.show_about())
        sv.addWidget(cr)

        self.stack = QStackedWidget()
        group = QButtonGroup(self)
        group.setExclusive(True)
        for i, (ic, t, s, cls) in enumerate(TOOLS):
            b = NavButton(ic, t, s)
            group.addButton(b, i)
            nv.addWidget(b)
            self.stack.addWidget(cls())
        nv.addStretch()
        group.idClicked.connect(self.stack.setCurrentIndex)
        group.button(0).setChecked(True)

        h.addWidget(side)
        h.addWidget(self.stack, 1)
        _tidy_spinboxes(self)
        self._threads = []

    def show_about(self):
        box = QMessageBox(self)
        box.setWindowTitle(f"{APP_NAME} 정보")
        box.setTextFormat(Qt.RichText)
        box.setText(
            f"<b>{APP_NAME}</b> 버전 {__version__}<br><br>"
            f"{COPYRIGHT}<br>{FREE_USE}<br>"
            "복사·수정·다른 분께 나눠 드리기도 자유롭습니다. (MIT 라이선스)<br><br>"
            "함께 들어 있는 오픈소스: PyMuPDF(AGPL v3), Qt·PySide6(LGPL v3), "
            "Pillow(MIT-CMU), pywin32·Python(PSF).<br>"
            "자세한 내용은 설치 폴더의 THIRD_PARTY_NOTICES.txt에 있어요.<br><br>"
            f"소스 코드: <a href='{SOURCE_URL}'>{SOURCE_URL}</a>")
        box.setTextInteractionFlags(Qt.TextBrowserInteraction)
        box.exec()

    # ── 자동 업데이트 ──
    def check_update(self, manual: bool = False):
        t = CheckThread()
        t.result.connect(lambda info, err: self._on_checked(info, err, manual))
        self._threads.append(t)
        t.start()

    def _on_checked(self, info, err, manual):
        if err:
            if manual:
                QMessageBox.warning(self, APP_NAME, f"업데이트를 확인하지 못했어요. 인터넷 연결을 확인해 주세요.\n\n({err})")
            return
        if not info:
            if manual:
                QMessageBox.information(self, APP_NAME, f"지금 최신 버전({__version__})을 쓰고 있어요.")
            return
        self.ver_lbl.setText(f"버전 {__version__} → {info['version']} 있음")
        settings = QSettings("SkonPDF", "SkonPDF")
        # 자동 확인일 때는 같은 버전 안내를 한 번만 보여 준다(나중에/닫기를 누르면 다음 새 버전까지 조용히)
        if not manual and settings.value("update/skip_version", "") == info["version"]:
            return
        if UpdateDialog(info, self).exec() == QDialog.Accepted:
            self._download(info)
        else:
            settings.setValue("update/skip_version", info["version"])

    def _download(self, info):
        dlg = QProgressDialog("새 버전을 내려받는 중…", "취소", 0, 1000, self)
        dlg.setWindowTitle(APP_NAME)
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setMinimumDuration(0)
        dlg.setValue(0)
        t = DownloadThread(info)
        t.progress.connect(lambda d, tot: (dlg.setValue(int(d / tot * 1000)) if tot else None,
                                           dlg.setLabelText(f"새 버전을 내려받는 중… {core.human_size(d)}"
                                                            + (f" / {core.human_size(tot)}" if tot else ""))))
        dlg.canceled.connect(t.cancel)

        def finished(path, err):
            dlg.close()
            if err:
                if not t.cancelled:
                    QMessageBox.warning(self, APP_NAME, f"내려받지 못했어요: {err}")
                return
            try:
                updater.run_installer(path)
            except Exception as e:
                QMessageBox.warning(self, APP_NAME, f"설치 프로그램을 실행하지 못했어요: {e}")
                return
            QApplication.quit()

        t.done.connect(finished)
        self._threads.append(t)
        t.start()


class UpdateDialog(QDialog):
    """새 버전 안내 — 바뀐 점을 스크롤해서 읽을 수 있게 보여 준다."""

    def __init__(self, info, parent=None):
        super().__init__(parent)
        self.setWindowTitle("새 버전이 있어요")
        self.setMinimumSize(460, 380)
        v = QVBoxLayout(self)
        v.setContentsMargins(20, 18, 20, 16)
        v.setSpacing(10)
        head = QLabel(f"<b>{APP_NAME} 새 버전 {info['version']}</b>이 나왔어요. (지금 {__version__})")
        head.setWordWrap(True)
        v.addWidget(head)
        v.addWidget(QLabel("바뀐 점"))
        notes = QTextBrowser()
        notes.setOpenExternalLinks(True)
        notes.setMarkdown(info.get("notes") or "개선 사항이 반영됐어요.")
        v.addWidget(notes, 1)
        tip = QLabel("설치가 끝나면 프로그램이 다시 열려요. '나중에'를 누르면 이 버전 안내는 다시 띄우지 않아요"
                     " (왼쪽 아래 '업데이트 확인'으로 언제든 설치할 수 있어요).")
        tip.setObjectName("muted")
        tip.setWordWrap(True)
        v.addWidget(tip)
        row = QHBoxLayout()
        row.addStretch()
        later = QPushButton("나중에")
        later.setObjectName("ghost")
        later.clicked.connect(self.reject)
        yes = QPushButton("지금 업데이트")
        yes.setObjectName("primary")
        yes.setDefault(True)
        yes.clicked.connect(self.accept)
        row.addWidget(later)
        row.addWidget(yes)
        v.addLayout(row)


class CheckThread(QThread):
    result = Signal(object, object)

    def run(self):
        try:
            self.result.emit(updater.check(), None)
        except Exception as e:
            self.result.emit(None, str(e))


class DownloadThread(QThread):
    progress = Signal(int, int)
    done = Signal(object, object)

    def __init__(self, info):
        super().__init__()
        self.info = info
        self.cancelled = False

    def cancel(self):
        self.cancelled = True

    def run(self):
        try:
            p = updater.download(self.info, lambda d, t: self.progress.emit(d, t), lambda: self.cancelled)
            self.done.emit(p, None)
        except Exception as e:
            self.done.emit(None, str(e))


def main():
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("skon.pdfdogu")
        except Exception:
            pass
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    font = QFont("Malgun Gothic" if os.name == "nt" else "Noto Sans CJK KR")
    font.setPointSizeF(10)
    app.setFont(font)
    app.setStyleSheet(STYLE)
    ico = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent)) / "assets" / "app.ico"
    if ico.exists():
        app.setWindowIcon(QIcon(str(ico)))
    w = MainWindow()
    w.show()
    if getattr(sys, "frozen", False):  # 설치된 프로그램에서만 시작할 때 자동 확인
        w.check_update(manual=False)
    sys.exit(app.exec())
