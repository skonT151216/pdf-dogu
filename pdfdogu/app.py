"""SkonPDF — 화면(PySide6)."""
from __future__ import annotations

import os
import subprocess
import sys
import traceback
from pathlib import Path

from PySide6.QtCore import QByteArray, QPoint, QRect, QRectF, QSettings, QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import (QColor, QFont, QIcon, QPainter, QPen, QPixmap, QTextCursor, QTransform)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QButtonGroup, QCheckBox, QComboBox, QDialog, QFileDialog, QFrame,
    QHBoxLayout, QLabel, QLineEdit, QListView, QListWidget, QListWidgetItem, QMainWindow, QMessageBox,
    QPlainTextEdit, QProgressBar, QProgressDialog, QPushButton, QRadioButton, QScrollArea, QSpinBox, QSplitter,
    QStackedWidget, QStyledItemDelegate, QStyleOptionViewItem, QTextBrowser, QVBoxLayout, QWidget)

from . import __version__, core, extra, hwp, pastetext, viewer


class _Later:
    """처음 쓸 때 불러오는 부품(프로그램이 빨리 켜지도록)."""

    def __init__(self, name: str):
        self._name = name
        self._mod = None

    def __getattr__(self, attr):
        if self._mod is None:
            import importlib
            self._mod = importlib.import_module(f"{__package__}.{self._name}")
        return getattr(self._mod, attr)


ocr = _Later("ocr")
updater = _Later("updater")


def _bundle_hint():  # 설치 파일을 만들 때 위 부품도 함께 넣도록 알려 주는 용도(부르지 않음)
    from . import ocr, updater
    return ocr, updater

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
    "view": '<path d="M2 3h6a4 4 0 0 1 4 4v14a3 3 0 0 0-3-3H2z"/><path d="M22 3h-6a4 4 0 0 0-4 4v14a3 3 0 0 1 3-3h7z"/>',
    "split": '<circle cx="6" cy="6" r="3"/><path d="M8.12 8.12 12 12"/><path d="M20 4 8.12 15.88"/><circle cx="6" cy="18" r="3"/><path d="M14.8 14.8 20 20"/>',
    "extract": '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"/><path d="M14 2v4a2 2 0 0 0 2 2h4"/><path d="M10 9H8"/><path d="M16 13H8"/><path d="M16 17H8"/>',
    "merge": '<path d="M12.83 2.18a2 2 0 0 0-1.66 0L2.6 6.08a1 1 0 0 0 0 1.83l8.58 3.91a2 2 0 0 0 1.66 0l8.58-3.9a1 1 0 0 0 0-1.83Z"/><path d="m22 17.65-9.17 4.16a2 2 0 0 1-1.66 0L2 17.65"/><path d="m22 12.65-9.17 4.16a2 2 0 0 1-1.66 0L2 12.65"/>',
    "crop": '<path d="M6 2v14a2 2 0 0 0 2 2h14"/><path d="M18 22V8a2 2 0 0 0-2-2H2"/>',
    "compress": '<polyline points="4 14 10 14 10 20"/><polyline points="20 10 14 10 14 4"/><line x1="14" x2="21" y1="10" y2="3"/><line x1="3" x2="10" y1="21" y2="14"/>',
    "rotate": '<path d="M21 12a9 9 0 1 1-9-9c2.52 0 4.93 1 6.74 2.74L21 8"/><path d="M21 3v5h-5"/>',
    "images": '<path d="M18 22H4a2 2 0 0 1-2-2V6"/><path d="m22 13-1.296-1.296a2.41 2.41 0 0 0-3.408 0L11 18"/><circle cx="12" cy="8" r="2"/><rect width="16" height="16" x="6" y="2" rx="2"/>',
    "fileimage": '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"/><path d="M14 2v4a2 2 0 0 0 2 2h4"/><circle cx="10" cy="12" r="2"/><path d="m20 17-1.296-1.296a2.41 2.41 0 0 0-3.408 0L9 22"/>',
    "organize": '<rect width="7" height="9" x="3" y="3" rx="1"/><rect width="7" height="5" x="14" y="3" rx="1"/><rect width="7" height="9" x="14" y="12" rx="1"/><rect width="7" height="5" x="3" y="16" rx="1"/>',
    "redact": '<path d="M9.88 9.88a3 3 0 1 0 4.24 4.24"/><path d="M10.73 5.08A10.43 10.43 0 0 1 12 5c7 0 10 7 10 7a13.16 13.16 0 0 1-1.67 2.68"/><path d="M6.61 6.61A13.53 13.53 0 0 0 2 12s3 7 10 7a9.74 9.74 0 0 0 5.39-1.61"/><line x1="2" x2="22" y1="2" y2="22"/>',
    "stamp": '<path d="M5 22h14"/><path d="M19.27 13.73A2.5 2.5 0 0 0 17.5 13h-11A2.5 2.5 0 0 0 4 15.5V17a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-1.5c0-.66-.26-1.3-.73-1.77Z"/><path d="M14 13V8.5C14 7 15 7 15 5a3 3 0 0 0-3-3c-1.66 0-3 1-3 3s1 2 1 3.5V13"/>',
    "lock": '<rect width="18" height="11" x="3" y="11" rx="2" ry="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/>',
    "ocr": '<path d="M3 7V5a2 2 0 0 1 2-2h2"/><path d="M17 3h2a2 2 0 0 1 2 2v2"/><path d="M21 17v2a2 2 0 0 1-2 2h-2"/><path d="M7 21H5a2 2 0 0 1-2-2v-2"/><path d="M7 8h8"/><path d="M7 12h10"/><path d="M7 16h6"/>',
    "paste": '<rect width="8" height="4" x="8" y="2" rx="1" ry="1"/><path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2"/><path d="M12 11h4"/><path d="M12 16h4"/><path d="M8 11h.01"/><path d="M8 16h.01"/>',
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
        self._bar = bar
        self._bar_btns: list[QPushButton] = []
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
            self._bar_btns.append(b)
        v.addLayout(bar)
        self._update()

    def compact(self, can_add: bool = False):
        """보기 창에서 연 편집 화면: 파일이 이미 들어 있으니 끌어다 놓는 칸을 숨기고 목록을 줄인다."""
        self.drop.setVisible(False)
        self.list.setMinimumHeight(36)
        self.list.setMaximumHeight(120 if can_add else 40)
        for b in self._bar_btns:
            b.setVisible(can_add)
        if can_add:
            more = QPushButton("＋ 다른 PDF 더하기")
            more.setObjectName("small")
            more.setCursor(Qt.PointingHandCursor)
            more.clicked.connect(self.browse)
            self._bar.insertWidget(2, more)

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
        self.run_row = row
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


# ───────────────────────────── 0. PDF 보기 ─────────────────────────────

class ViewPage(QWidget):
    """PDF를 가볍게 열어 보는 기능의 첫 화면. 파일을 고르면 큰 보기 창이 열린다."""
    open_requested = Signal(str)

    def __init__(self):
        super().__init__()
        self.setAcceptDrops(True)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        body = QWidget()
        body.setObjectName("body")
        scroll.setWidget(body)
        outer.addWidget(scroll)
        v = QVBoxLayout(body)
        v.setContentsMargins(36, 30, 36, 24)
        v.setSpacing(16)
        h = QLabel("PDF 보기")
        h.setObjectName("h1")
        v.addWidget(h)
        v.addWidget(hint("PDF를 큰 창에서 가볍게 열어 봅니다. 확대·축소, 쪽 넘기기, 글자 찾기, 인쇄를 할 수 있고, "
                         "보던 파일을 가리기·한글에 붙여넣기·페이지 정리로 바로 보낼 수 있어요. 쪽이 많아도 "
                         "화면에 보이는 쪽만 그때그때 그려서 가볍게 열려요."))

        c, cv = card("PDF 열기")
        drop = QFrame()
        drop.setObjectName("drop")
        dl = QVBoxLayout(drop)
        dl.setContentsMargins(16, 26, 16, 26)
        ic = QLabel()
        ic.setPixmap(icon_pixmap("view", PINK, 34))
        ic.setAlignment(Qt.AlignCenter)
        msg = QLabel("PDF 파일을 여기에 끌어다 놓거나")
        msg.setAlignment(Qt.AlignCenter)
        msg.setObjectName("muted")
        btn = QPushButton("PDF 열기")
        btn.setObjectName("primary")
        btn.setCursor(Qt.PointingHandCursor)
        btn.clicked.connect(self.browse)
        dl.addWidget(ic)
        dl.addWidget(msg)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(btn)
        row.addStretch()
        dl.addLayout(row)
        cv.addWidget(drop)
        v.addWidget(c)

        c, cv = card("최근에 연 파일")
        self.recent = QListWidget()
        self.recent.setObjectName("files")
        self.recent.setMinimumHeight(120)
        self.recent.setMaximumHeight(260)
        self.recent.itemActivated.connect(lambda it: self.open_requested.emit(it.data(Qt.UserRole)))
        cv.addWidget(self.recent)
        row = QHBoxLayout()
        self.recent_lbl = hint("두 번 누르면 열려요.")
        row.addWidget(self.recent_lbl, 1)
        b = QPushButton("목록 비우기")
        b.setObjectName("small")
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(lambda: (viewer.clear_recent(), self.refresh()))
        row.addWidget(b)
        cv.addLayout(row)
        v.addWidget(c)

        c, cv = card("이렇게 쓰면 편해요")
        cv.addWidget(hint("• 확대·축소: Ctrl을 누른 채 마우스 휠, 또는 Ctrl + / Ctrl -  (Ctrl 0은 너비 맞춤)<br>"
                          "• 쪽 이동: PageUp·PageDown, 위쪽 칸에 쪽 번호를 넣고 Enter<br>"
                          "• 글자 찾기: Ctrl F, 다음은 Enter 또는 F3<br>"
                          "• 인쇄: Ctrl P (찍힐 모양을 미리 보며 쪽 범위·모아 찍기·흑백·양면을 고를 수 있어요)<br>"
                          "• 표시하기: 형광펜·밑줄·메모·서명·도장을 넣고 Ctrl S로 저장 (되돌리기 Ctrl Z)<br>"
                          "• 목차가 있는 PDF는 왼쪽 '목차' 칸에서 장을 눌러 바로 가요. 다시 열면 보던 쪽부터 나와요<br>"
                          "• 편집하기(Ctrl E): 쪽 정리·추출·나누기·합치기·그림 저장 등을 보기 창에서 바로 해요. "
                          "쪽에서 오른쪽 단추를 누르면 그 쪽만 골라 둔 채로 열려요<br>"
                          "• 여러 파일은 한 창에 위쪽 탭으로 열려요. 탭을 눌러 오가거나 Ctrl Tab, 탭 닫기는 Ctrl W, 새 탭으로 열기는 Ctrl T<br>"
                          "• 전체 화면: F11, 나갈 때는 Esc<br>"
                          "• PDF 파일을 두 번 눌러 바로 열려면: 파일에서 오른쪽 단추 → 연결 프로그램 → SkonPDF"))
        v.addWidget(c)
        v.addStretch()
        self.refresh()

    def refresh(self):
        self.recent.clear()
        for p in viewer.recent_files():
            it = QListWidgetItem(f"{Path(p).name}    —    {Path(p).parent}")
            it.setData(Qt.UserRole, p)
            it.setToolTip(p)
            self.recent.addItem(it)
        self.recent_lbl.setText("두 번 누르면 열려요." if self.recent.count() else "아직 연 파일이 없어요.")

    def showEvent(self, e):
        super().showEvent(e)
        self.refresh()

    def browse(self):
        files, _ = QFileDialog.getOpenFileNames(self, "PDF 열기", "", "PDF 파일 (*.pdf)")
        for f in files:  # 여러 개를 고르면 보기 창에 탭으로 하나씩
            self.open_requested.emit(f)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        for u in e.mimeData().urls():
            f = u.toLocalFile()
            if f.lower().endswith(".pdf"):
                self.open_requested.emit(f)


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

class WorkWindow(QDialog):
    """PDF를 보며 하는 작업을 위한 큰 별도 창(최대화·최소화 단추가 있는 보통 창)."""

    def __init__(self, title: str, parent=None):
        super().__init__(parent, Qt.Window | Qt.WindowTitleHint | Qt.WindowSystemMenuHint
                         | Qt.WindowMinMaxButtonsHint | Qt.WindowCloseButtonHint)
        self.setWindowTitle(f"{APP_NAME} — {title}")
        self.setStyleSheet("QDialog { background: #fff7fb; }")
        scr = QApplication.primaryScreen()
        if scr is not None:
            g = scr.availableGeometry()
            self.resize(int(g.width() * 0.9), int(g.height() * 0.9))

    def open_big(self):
        self.showMaximized()
        self.raise_()
        self.activateWindow()
        return self.exec()


def work_card(title: str, text: str, button: str):
    """페이지 안에는 작은 미리보기 대신 큰 창을 여는 단추를 둔다."""
    c, v = card(title)
    v.addWidget(hint(text))
    row = QHBoxLayout()
    b = QPushButton(button)
    b.setObjectName("primary")
    b.setCursor(Qt.PointingHandCursor)
    b.setMinimumHeight(44)
    row.addWidget(b)
    row.addStretch()
    v.addLayout(row)
    lbl = QLabel("")
    lbl.setObjectName("okmsg")
    lbl.setWordWrap(True)
    v.addWidget(lbl)
    return c, b, lbl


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


class CropWindow(WorkWindow):
    """크게 보면서 남길 영역을 고른다."""

    def __init__(self, src: str, pno: int, frac, parent=None):
        super().__init__("영역 자르기 (남길 부분 고르기)", parent)
        self.src = src
        self.n = core.page_count(src)
        self.pno = max(0, min(pno, self.n - 1))
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 14, 18, 14)
        bar = QHBoxLayout()
        for label, d in [("◀", -1), (None, 0), ("▶", 1)]:
            if label is None:
                self.page_lbl = QLabel("")
                self.page_lbl.setMinimumWidth(80)
                self.page_lbl.setAlignment(Qt.AlignCenter)
                bar.addWidget(self.page_lbl)
                continue
            b = QPushButton(label)
            b.setObjectName("small")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, d=d: self.go(self.pno + d))
            bar.addWidget(b)
        reset = QPushButton("다시 고르기")
        reset.setObjectName("small")
        reset.clicked.connect(self._reset)
        bar.addSpacing(12)
        bar.addWidget(reset)
        self.sel_lbl = QLabel("남길 부분을 마우스로 끌어 고르세요. 고른 비율이 적용할 모든 쪽에 똑같이 쓰여요.")
        self.sel_lbl.setObjectName("muted")
        bar.addWidget(self.sel_lbl, 1)
        v.addLayout(bar)
        self.canvas = CropCanvas()
        self.canvas.frac = frac
        self.canvas.selected.connect(self._sel)
        v.addWidget(self.canvas, 1)
        row = QHBoxLayout()
        row.addStretch()
        done = QPushButton("이 영역으로 정하기")
        done.setObjectName("primary")
        done.clicked.connect(self.accept)
        row.addWidget(done)
        v.addLayout(row)
        self.go(self.pno)

    def go(self, pno: int):
        if 0 <= pno < self.n:
            self.pno = pno
            try:
                png, _, _ = core.render_page_png(self.src, pno, 1600, 2200)
                self.canvas.set_page(png)
            except Exception as e:
                self.canvas.set_page(None)
                self.canvas.setText(f"미리보기를 열 수 없어요: {e}")
            self.page_lbl.setText(f"{pno + 1} / {self.n}쪽")

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_PageDown:
            self.go(self.pno + 1)
        elif e.key() == Qt.Key_PageUp:
            self.go(self.pno - 1)
        else:
            super().keyPressEvent(e)

    def _sel(self):
        x0, y0, x1, y1 = self.canvas.frac
        self.sel_lbl.setText(f"선택 영역: 가로 {x0*100:.0f}~{x1*100:.0f}%, 세로 {y0*100:.0f}~{y1*100:.0f}%")

    def _reset(self):
        self.canvas.frac = None
        self.canvas.update()
        self.sel_lbl.setText("남길 부분을 마우스로 끌어 고르세요.")


class CropPage(ToolPage):
    title, desc = "영역 자르기", "미리보기에서 남길 부분을 끌어서 고르세요. 글자는 그림이 아니라 글자 그대로 유지됩니다."

    def build(self):
        c, v = card("1. PDF 선택")
        self.files = FileList(PDF_EXT)
        self.files.changed.connect(self._files_changed)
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
        big = QPushButton("큰 창에서 고르기")
        big.setObjectName("primary")
        big.setCursor(Qt.PointingHandCursor)
        big.clicked.connect(self._open_big)
        side.addWidget(big)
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

    def _files_changed(self):
        self._load_preview()
        f = self.files.current()
        if f and self.canvas.frac is None and f != getattr(self, "_auto_for", None) and self.window().isVisible():
            self._auto_for = f
            QTimer.singleShot(150, self._open_big)  # 처음 PDF를 넣으면 큰 창을 바로 연다

    def _open_big(self):
        f = self.files.current()
        if not f:
            QMessageBox.information(self, APP_NAME, "먼저 PDF를 넣어 주세요.")
            return
        try:
            win = CropWindow(f, self.pno.value() - 1, self.canvas.frac, self)
        except Exception as e:
            QMessageBox.warning(self, APP_NAME, f"PDF를 열 수 없어요: {e}")
            return
        win.open_big()
        if win.canvas.frac:
            self.canvas.frac = win.canvas.frac
            self._sel_changed()
        self.pno.setValue(win.pno + 1)
        self.canvas.update()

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


# ───────────────────────────── 11. 페이지 정리 ─────────────────────────────

class ThumbThread(QThread):
    thumb = Signal(int, bytes)
    failed = Signal(str)

    def __init__(self, src):
        super().__init__()
        self.src, self.stop = src, False

    def run(self):
        try:
            for i, png in extra.thumbnails(self.src, 150):
                if self.stop:
                    return
                self.thumb.emit(i, png)
        except Exception as e:
            self.failed.emit(str(e))


class ThumbDelegate(QStyledItemDelegate):
    """목록 모드에서도 그림 아래에 'n쪽' 글자가 오도록 한다."""

    def initStyleOption(self, option, index):
        super().initStyleOption(option, index)
        option.decorationPosition = QStyleOptionViewItem.Top
        option.decorationAlignment = Qt.AlignHCenter
        option.displayAlignment = Qt.AlignHCenter | Qt.AlignTop
        option.textElideMode = Qt.ElideNone


class OrganizePage(ToolPage):
    title, desc = ("페이지 정리", "쪽을 한눈에 보면서 끌어서 순서를 바꾸고, 돌리거나 지운 뒤 새 PDF로 저장합니다. "
                   "원본 파일은 그대로 남아요.")

    def run_label(self):
        return "정리한 PDF 저장"

    def build(self):
        self._thread = None
        c, v = card("1. PDF 선택")
        self.files = FileList(PDF_EXT, multi=False)
        self.files.changed.connect(self._load)
        v.addWidget(self.files)
        self.v.addWidget(c)

        c, v = card("2. 쪽 정리하기")
        bar = QHBoxLayout()
        for label, fn in [("◀ 앞으로", lambda: self._shift(-1)), ("뒤로 ▶", lambda: self._shift(1)),
                          ("↺ 왼쪽 돌리기", lambda: self._rotate(-90)),
                          ("↻ 오른쪽 돌리기", lambda: self._rotate(90)),
                          ("고른 쪽 지우기", self._delete), ("처음대로", self._load)]:
            b = QPushButton(label)
            b.setObjectName("small")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(fn)
            bar.addWidget(b)
        bar.addStretch()
        v.addLayout(bar)
        self.info = QLabel("")
        self.info.setObjectName("muted")
        v.addWidget(self.info)
        self.grid = QListWidget()
        self.grid.setObjectName("thumbs")
        # 아이콘 모드는 끌어 놓은 자리에 그대로 머물러 빈칸이 생기므로,
        # 목록 모드를 왼쪽→오른쪽으로 감아 격자처럼 보이게 하고 놓으면 순서대로 다시 줄을 맞춘다.
        self.grid.setViewMode(QListView.ListMode)
        self.grid.setFlow(QListView.LeftToRight)
        self.grid.setWrapping(True)
        self.grid.setUniformItemSizes(True)
        self.grid.setIconSize(QSize(120, 160))
        self.grid.setGridSize(QSize(146, 206))
        self.grid.setResizeMode(QListView.Adjust)
        self.grid.setItemDelegate(ThumbDelegate(self.grid))
        self.grid.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.grid.setDragEnabled(True)
        self.grid.setAcceptDrops(True)
        self.grid.setDropIndicatorShown(True)
        self.grid.setDragDropMode(QAbstractItemView.InternalMove)
        self.grid.setDefaultDropAction(Qt.MoveAction)
        self.grid.viewport().setAcceptDrops(True)
        self.grid.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.grid.setMinimumHeight(430)
        self.grid.setWordWrap(True)
        self.grid.model().rowsMoved.connect(lambda *_: self._count())
        v.addWidget(self.grid)
        v.addWidget(hint("쪽을 끌어서 다른 쪽 사이에 놓으면 그 자리로 들어가고 나머지는 차례로 밀려요. "
                         "고른 쪽을 '◀ 앞으로', '뒤로 ▶'로 한 칸씩 옮길 수도 있어요. "
                         "Ctrl이나 Shift를 누른 채 누르면 여러 쪽을 한꺼번에 고를 수 있고, Delete 키로 지울 수 있어요."))
        self.v.addWidget(c)

        c, v = card("3. 저장")
        self.out = OutputBox(filename="정리한 문서")
        v.addWidget(self.out)
        self.v.addWidget(c)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Delete and self.grid.hasFocus():
            self._delete()
        else:
            super().keyPressEvent(e)

    def _load(self):
        if self._thread:
            self._thread.stop = True
            self._thread.wait(2000)
        self.grid.clear()
        self._pix = {}
        f = self.files.current()
        if not f:
            self._count()
            return
        if self.out.name is not None:
            self.out.name.setText(f"{Path(f).stem}_정리")
        self._thread = ThumbThread(f)
        self._thread.thumb.connect(self._add_thumb)
        self._thread.failed.connect(lambda m: QMessageBox.warning(self, APP_NAME, m))
        self._thread.start()

    def _add_thumb(self, i, png):
        pm = QPixmap()
        pm.loadFromData(png)
        self._pix[i] = pm
        it = QListWidgetItem(QIcon(pm), f"{i + 1}쪽")
        it.setData(Qt.UserRole, (i, 0))
        it.setTextAlignment(Qt.AlignHCenter)
        it.setFlags(it.flags() & ~Qt.ItemIsDropEnabled)
        self.grid.addItem(it)
        self._count()

    def _items(self):
        return [self.grid.item(r) for r in range(self.grid.count())]

    def _rotate(self, deg):
        sel = self.grid.selectedItems()
        if not sel:
            QMessageBox.information(self, APP_NAME, "돌릴 쪽을 먼저 눌러 골라 주세요.")
            return
        for it in sel:
            pno, rot = it.data(Qt.UserRole)
            rot = (rot + deg) % 360
            it.setData(Qt.UserRole, (pno, rot))
            pm = self._pix[pno].transformed(QTransform().rotate(rot), Qt.SmoothTransformation)
            it.setIcon(QIcon(pm))
            it.setText(f"{pno + 1}쪽" + (f"  ↻{rot}°" if rot else ""))
        self._count()

    def _shift(self, d: int):
        rows = sorted(self.grid.row(it) for it in self.grid.selectedItems())
        if not rows:
            QMessageBox.information(self, APP_NAME, "옮길 쪽을 먼저 눌러 골라 주세요.")
            return
        n = self.grid.count()
        if (d < 0 and rows[0] == 0) or (d > 0 and rows[-1] == n - 1):
            return
        order = rows if d < 0 else rows[::-1]
        for r in order:
            it = self.grid.takeItem(r)
            self.grid.insertItem(r + d, it)
        self.grid.clearSelection()
        for r in rows:
            self.grid.item(r + d).setSelected(True)
        self.grid.scrollToItem(self.grid.item(rows[0] + d))
        self._count()

    def _delete(self):
        for it in self.grid.selectedItems():
            self.grid.takeItem(self.grid.row(it))
        self._count()

    def _count(self):
        f = self.files.current()
        if not f:
            self.info.setText("")
            return
        try:
            n = core.page_count(f)
        except Exception:
            n = self.grid.count()
        kept = self.grid.count()
        moved = [it.data(Qt.UserRole)[0] for it in self._items()] != sorted(it.data(Qt.UserRole)[0] for it in self._items())
        parts = [f"{kept}/{n}쪽 남김"]
        if moved:
            parts.append("순서 바뀜")
        rot = sum(1 for it in self._items() if it.data(Qt.UserRole)[1])
        if rot:
            parts.append(f"{rot}쪽 돌림")
        self.info.setText(" · ".join(parts))

    def jobs(self):
        f = self.files.current()
        if not f:
            return []
        if self._thread and self._thread.isRunning():
            raise ValueError("쪽 그림을 아직 불러오는 중이에요. 잠시 뒤에 다시 눌러 주세요.")
        order = [it.data(Qt.UserRole) for it in self._items()]
        out = self.out.out_file(f)
        return [("페이지 정리", lambda cb: extra.organize_pdf(f, order, out, progress=cb))]


# ───────────────────────────── 12. 개인정보 가리기 ─────────────────────────────

class RedactCanvas(QWidget):
    """확대·축소되는 쪽 그림 위에 가릴 상자를 그린다. 상자는 쪽 크기에 대한 비율로 저장한다."""
    changed = Signal()
    zoom_wheel = Signal(int)

    def __init__(self):
        super().__init__()
        self.setCursor(Qt.CrossCursor)
        self.setMouseTracking(True)
        self.pm: QPixmap | None = None
        self.boxes: list = []
        self._drag: QPoint | None = None
        self._cur: QPoint | None = None
        self._hover = -1

    def set_pixmap(self, pm: QPixmap | None):
        self.pm = pm
        if pm is not None:
            self.setFixedSize(pm.size() / pm.devicePixelRatio())
        else:
            self.setFixedSize(10, 10)
        self.update()

    def _frac(self, r: QRect):
        w, h = self.width(), self.height()
        return (max(0, r.left()) / w, max(0, r.top()) / h, min(w, r.right()) / w, min(h, r.bottom()) / h)

    def _box_at(self, pt) -> int:
        w, h = self.width(), self.height()
        for i in range(len(self.boxes) - 1, -1, -1):
            x0, y0, x1, y1 = self.boxes[i]
            if QRectF(x0 * w, y0 * h, (x1 - x0) * w, (y1 - y0) * h).contains(pt):
                return i
        return -1

    def mousePressEvent(self, e):
        if not self.pm:
            return
        pt = e.position().toPoint()
        if e.button() == Qt.RightButton:  # 오른쪽 단추로 누르면 그 상자를 지운다
            i = self._box_at(pt)
            if i >= 0:
                self.boxes.pop(i)
                self._hover = -1
                self.update()
                self.changed.emit()
            return
        self._drag = self._cur = pt

    def mouseMoveEvent(self, e):
        pt = e.position().toPoint()
        if self._drag:
            self._cur = pt
            self.update()
        else:
            h = self._box_at(pt)
            if h != self._hover:
                self._hover = h
                self.update()

    def mouseReleaseEvent(self, e):
        if self._drag and e.button() == Qt.LeftButton:
            r = QRect(self._drag, e.position().toPoint()).normalized()
            self._drag = self._cur = None
            if r.width() >= 4 and r.height() >= 3:
                self.boxes.append(self._frac(r))
                self.changed.emit()
            self.update()

    def wheelEvent(self, e):
        if e.modifiers() & Qt.ControlModifier:  # Ctrl + 휠로 확대·축소
            self.zoom_wheel.emit(1 if e.angleDelta().y() > 0 else -1)
            e.accept()
        else:
            e.ignore()

    def paintEvent(self, e):
        p = QPainter(self)
        if not self.pm:
            p.end()
            return
        p.drawPixmap(0, 0, self.pm)
        w, h = self.width(), self.height()
        for i, (x0, y0, x1, y1) in enumerate(self.boxes):
            r = QRectF(x0 * w, y0 * h, (x1 - x0) * w, (y1 - y0) * h)
            p.fillRect(r, QColor(15, 23, 42, 215))
            p.setPen(QPen(QColor("#ef4444" if i == self._hover else PINK), 2 if i == self._hover else 1.5))
            p.drawRect(r)
        if self._drag and self._cur:
            r = QRect(self._drag, self._cur).normalized()
            p.fillRect(r, QColor(15, 23, 42, 120))
            p.setPen(QPen(QColor(PINK), 2, Qt.DashLine))
            p.drawRect(r)
        p.end()


class RedactEditor(QWidget):
    """쪽 넘기기·확대·축소가 되는 가리기 편집기. boxes는 {쪽 번호: [비율 상자]}를 여러 편집기가 함께 쓴다."""
    changed = Signal()
    ZOOMS = (0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 2.5, 3.0)

    def __init__(self, boxes: dict, view_height: int = 760, big_button: bool = True,
                 canvas_cls=None, box_buttons: bool = True, hint_text: str | None = None):
        super().__init__()
        self.boxes = boxes
        self.src: str | None = None
        self.n = 0
        self.pno = 0
        self.zoom = 1.0  # 1.0 = 너비에 맞춤
        self._cache: dict = {}
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)

        bar = QHBoxLayout()
        bar.setSpacing(6)

        def btn(label, fn, tip="", row=None):
            b = QPushButton(label)
            b.setObjectName("small")
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            (row or bar).addWidget(b)
            return b
        btn("◀", lambda: self.go(self.pno - 1), "이전 쪽 (PageUp)")
        self.page_lbl = QLabel("- / -")
        self.page_lbl.setMinimumWidth(70)
        self.page_lbl.setAlignment(Qt.AlignCenter)
        bar.addWidget(self.page_lbl)
        btn("▶", lambda: self.go(self.pno + 1), "다음 쪽 (PageDown)")
        bar.addSpacing(12)
        btn("－", lambda: self.step_zoom(-1), "축소 (Ctrl + 휠)")
        self.zoom_lbl = QLabel("100%")
        self.zoom_lbl.setMinimumWidth(70)
        self.zoom_lbl.setAlignment(Qt.AlignCenter)
        bar.addWidget(self.zoom_lbl)
        btn("＋", lambda: self.step_zoom(1), "확대 (Ctrl + 휠)")
        btn("화면에 맞추기", lambda: self.set_zoom(1.0), "쪽 너비를 화면에 맞춥니다")
        # 좁은 화면에서도 가로로 넘치지 않도록 미리보기 안에서는 상자 단추를 둘째 줄에 둔다.
        bar2 = QHBoxLayout() if big_button else bar
        bar2.setSpacing(6)
        if not big_button:
            bar.addSpacing(12)
        self.bar2 = bar2
        if box_buttons:
            btn("상자 취소", self.undo, "이 쪽에 마지막으로 그린 상자를 지웁니다", bar2)
            btn("이 쪽 상자 지우기", self.clear_page, row=bar2)
        bar.addStretch()
        if big_button:
            bar2.addStretch()
        self.big_btn = None
        if big_button:
            self.big_btn = QPushButton("크게 보기")
            self.big_btn.setObjectName("ghost")
            self.big_btn.setCursor(Qt.PointingHandCursor)
            bar2.addWidget(self.big_btn)
        v.addLayout(bar)
        if big_button:
            v.addLayout(bar2)

        self.scroll = QScrollArea()
        self.scroll.setObjectName("canvasScroll")
        self.scroll.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self.scroll.setMinimumHeight(view_height)
        self.canvas = (canvas_cls or RedactCanvas)()
        self.canvas.changed.connect(self._canvas_changed)
        self.canvas.zoom_wheel.connect(self.step_zoom)
        self.scroll.setWidget(self.canvas)
        v.addWidget(self.scroll, 1)
        self.info = hint(hint_text or ("가릴 곳을 마우스로 끌어 상자를 그리세요. 잘못 그린 상자는 그 위에서 오른쪽 단추를 누르면 "
                                       "지워져요. Ctrl을 누른 채 휠을 굴리면 확대·축소돼요."))
        v.addWidget(self.info)

    # ── 파일·쪽 ──
    def set_file(self, src: str | None):
        self.src, self._cache = src, {}
        self.pno = 0
        try:
            self.n = core.page_count(src) if src else 0
        except Exception:
            self.n = 0
        self.refresh()

    def go(self, pno: int):
        if self.n and 0 <= pno < self.n:
            self.pno = pno
            self.refresh()
            self.scroll.verticalScrollBar().setValue(0)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_PageDown:
            self.go(self.pno + 1)
        elif e.key() == Qt.Key_PageUp:
            self.go(self.pno - 1)
        else:
            super().keyPressEvent(e)

    # ── 확대·축소 ──
    def step_zoom(self, d: int):
        zs = self.ZOOMS
        i = min(range(len(zs)), key=lambda k: abs(zs[k] - self.zoom))
        self.set_zoom(zs[max(0, min(len(zs) - 1, i + d))])

    def set_zoom(self, z: float):
        self.zoom = z
        self.refresh()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.src and abs(self._fit_width() - getattr(self, "_last_fit", 0)) > 30:
            self.refresh()

    def _fit_width(self) -> int:
        return max(300, self.scroll.viewport().width() - 24)

    def refresh(self):
        if not self.src or not self.n:
            self.canvas.set_pixmap(None)
            self.canvas.boxes = []
            self.page_lbl.setText("- / -")
            return
        self._last_fit = fit = self._fit_width()
        width = int(fit * self.zoom)
        key = (self.pno, width)
        pm = self._cache.get(key)
        if pm is None:
            try:
                ratio = self.devicePixelRatioF() or 1.0
                png, _, _ = core.render_page_png(self.src, self.pno, int(width * ratio), 100000)
                pm = QPixmap()
                pm.loadFromData(png)
                pm.setDevicePixelRatio(ratio)
                if len(self._cache) > 12:
                    self._cache.clear()
                self._cache[key] = pm
            except Exception as e:
                QMessageBox.warning(self, APP_NAME, f"쪽을 그리지 못했어요: {e}")
                return
        self.canvas.boxes = self.boxes.setdefault(self.pno, [])
        self.canvas.set_pixmap(pm)
        self.page_lbl.setText(f"{self.pno + 1} / {self.n}쪽")
        self.zoom_lbl.setText(f"{self.zoom * 100:.0f}%")

    # ── 상자 ──
    def _canvas_changed(self):
        self.changed.emit()

    def undo(self):
        if self.canvas.boxes:
            self.canvas.boxes.pop()
            self.canvas.update()
            self.changed.emit()

    def clear_page(self):
        self.canvas.boxes.clear()
        self.canvas.update()
        self.changed.emit()


class PickCanvas(RedactCanvas):
    """끌어서 고른 영역 하나와, 그 안에서 실제로 옮겨질 글자 자리를 파랗게 보여 준다."""

    def __init__(self):
        super().__init__()
        self.setCursor(Qt.IBeamCursor)
        self.marks: list = []

    def mousePressEvent(self, e):
        if self.pm and e.button() == Qt.LeftButton:
            self._drag = self._cur = e.position().toPoint()

    def mouseMoveEvent(self, e):
        if self._drag:
            self._cur = e.position().toPoint()
            self.update()

    def mouseReleaseEvent(self, e):
        if self._drag and e.button() == Qt.LeftButton:
            r = QRect(self._drag, e.position().toPoint()).normalized()
            self._drag = self._cur = None
            if r.width() >= 4 and r.height() >= 3:
                self.boxes[:] = [self._frac(r)]
                self.changed.emit()
            self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        if not self.pm:
            p.end()
            return
        p.drawPixmap(0, 0, self.pm)
        w, h = self.width(), self.height()
        for x0, y0, x1, y1 in self.marks:
            p.fillRect(QRectF(x0 * w, y0 * h, (x1 - x0) * w, (y1 - y0) * h), QColor(59, 130, 246, 70))
        for x0, y0, x1, y1 in self.boxes:
            p.setPen(QPen(QColor(PINK), 1.5, Qt.DashLine))
            p.drawRect(QRectF(x0 * w, y0 * h, (x1 - x0) * w, (y1 - y0) * h))
        if self._drag and self._cur:
            r = QRect(self._drag, self._cur).normalized()
            p.fillRect(r, QColor(59, 130, 246, 45))
            p.setPen(QPen(QColor("#3b82f6"), 1.5))
            p.drawRect(r)
        p.end()


class PickEditor(RedactEditor):
    """PDF를 보며 끌어서 옮길 부분을 고르는 화면. picked(쪽 번호, 비율 상자)를 보낸다."""
    picked = Signal(int, tuple)

    def __init__(self, view_height: int = 620):
        self._sel: dict = {}
        super().__init__(self._sel, view_height=view_height, big_button=False, canvas_cls=PickCanvas,
                         box_buttons=False,
                         hint_text="옮길 부분을 마우스로 끌어 고르세요. 파랗게 칠해진 글자가 정리되어 오른쪽에 나오고 "
                                   "바로 복사돼요. Ctrl을 누른 채 휠을 굴리면 확대·축소, PageUp·PageDown으로 쪽을 넘겨요.")

    def _canvas_changed(self):
        if self.canvas.boxes:
            self.picked.emit(self.pno, tuple(self.canvas.boxes[-1]))

    def refresh(self):
        old = self.canvas.boxes
        super().refresh()
        if self.canvas.boxes is not old:  # 쪽이 바뀌면 칠한 자리를 지운다
            self.canvas.marks = []
            self.canvas.boxes.clear()
            self.canvas.update()

    def set_marks(self, marks):
        self.canvas.marks = list(marks)
        self.canvas.update()


class RedactDialog(WorkWindow):
    """화면 가득 크게 보고 가리기."""

    def __init__(self, src: str, boxes: dict, pno: int, parent=None):
        super().__init__("개인정보 가리기 (상자 그리기)", parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 14, 18, 14)
        self.editor = RedactEditor(boxes, view_height=400, big_button=False)
        v.addWidget(self.editor, 1)
        row = QHBoxLayout()
        row.addStretch()
        done = QPushButton("다 그렸어요")
        done.setObjectName("primary")
        done.clicked.connect(self.accept)
        row.addWidget(done)
        v.addLayout(row)
        self.editor.set_file(src)
        self.editor.go(pno)


class RedactPage(ToolPage):
    title, desc = ("개인정보 가리기", "이름·주민번호·전화번호처럼 남에게 보이면 안 되는 내용을 까맣게 지웁니다. "
                   "위에 덮기만 하는 게 아니라 그 아래 글자와 그림을 실제로 지워서, 복사하거나 검색해도 나오지 않아요.")

    def run_label(self):
        return "가린 PDF 만들기"

    def build(self):
        self.boxes: dict[int, list] = {}
        c, v = card("1. PDF 선택")
        self.files = FileList(PDF_EXT, multi=False)
        self.files.changed.connect(self._file_changed)
        v.addWidget(self.files)
        self.v.addWidget(c)

        c, v = card("2. 자동으로 찾아 가리기")
        row = QHBoxLayout()
        self.kinds = {}
        for key, label in [("rrn", "주민등록번호"), ("phone", "전화번호"), ("email", "이메일 주소")]:
            cb = QCheckBox(label)
            self.kinds[key] = cb
            row.addWidget(cb)
        row.addStretch()
        v.addLayout(row)
        self.words = QLineEdit()
        self.words.setPlaceholderText("예: 홍길동, 김철수   (쉼표로 구분)")
        v.addLayout(form_row("가릴 낱말", self.words))
        self.pages = page_field()
        v.addLayout(form_row("찾을 페이지", self.pages))
        v.addWidget(hint("글자로 된 PDF에서만 찾을 수 있어요. 스캔한 PDF는 먼저 '글자 인식'을 하거나 아래에서 직접 상자를 그려 주세요."))
        self.v.addWidget(c)

        c, b, self.box_lbl = work_card(
            "3. 직접 상자 그리기 (선택)",
            "큰 창이 열리면 PDF를 보면서 가릴 곳을 마우스로 끌어 상자를 그리세요. "
            "확대·축소(Ctrl+휠)와 쪽 넘기기가 되고, 잘못 그린 상자는 오른쪽 단추로 지워져요.",
            "큰 창에서 상자 그리기")
        b.clicked.connect(self._open_big)
        self.v.addWidget(c)
        self._pno = 0

        c, v = card("4. 저장 위치")
        self.out = OutputBox()
        v.addWidget(self.out)
        v.addWidget(hint("새 파일 이름 끝에 '_가림'이 붙고, 원본은 그대로 남아요. 문서 정보(작성자 등)도 함께 지워요."))
        self.v.addWidget(c)

    def _file_changed(self):
        self.boxes.clear()
        self._pno = 0
        self._boxes_changed()

    def _boxes_changed(self):
        total = sum(len(b) for b in self.boxes.values())
        pages = sum(1 for b in self.boxes.values() if b)
        self.box_lbl.setText(f"✓ 그린 상자: {pages}쪽에 모두 {total}개" if total else "")

    def _open_big(self):
        f = self.files.current()
        if not f:
            QMessageBox.information(self, APP_NAME, "먼저 PDF를 넣어 주세요.")
            return
        dlg = RedactDialog(f, self.boxes, self._pno, self)
        dlg.open_big()
        self._pno = dlg.editor.pno
        self._boxes_changed()

    def jobs(self):
        f = self.files.current()
        if not f:
            return []
        kinds = [k for k, cb in self.kinds.items() if cb.isChecked()]
        words = [w.strip() for w in self.words.text().replace("，", ",").split(",") if w.strip()]
        boxes = {k: list(v) for k, v in self.boxes.items() if v}
        if not (kinds or words or boxes):
            raise ValueError("가릴 내용을 정해 주세요. 자동으로 찾을 항목을 고르거나, 낱말을 적거나, 미리보기에 상자를 그리면 돼요.")
        d, pg = self.out.out_dir(), self.pages.text()
        return [(Path(f).name, lambda cb: extra.redact_pdf(f, boxes, words, kinds, pg, d, progress=cb))]


# ───────────────────────────── 13. 워터마크·쪽 번호 ─────────────────────────────

class StampPage(ToolPage):
    title, desc = ("워터마크·쪽 번호", "여러 PDF에 한꺼번에 '대외비' 같은 흐린 글자나 쪽 번호를 넣습니다. "
                   "돌아가 있는 쪽도 똑바로 보이게 넣어요.")

    def build(self):
        c, v = card("1. PDF 선택 (여러 개 가능)")
        self.files = FileList(PDF_EXT)
        v.addWidget(self.files)
        self.v.addWidget(c)

        c, v = card("2. 워터마크")
        self.wm = QLineEdit()
        self.wm.setPlaceholderText("예: 대외비, 학교 내부용, 초안   (비워 두면 넣지 않음)")
        v.addLayout(form_row("글자", self.wm))
        self.wm_size = QSpinBox()
        self.wm_size.setRange(10, 200)
        self.wm_size.setValue(60)
        self.wm_size.setSuffix(" pt")
        self.wm_op = QSpinBox()
        self.wm_op.setRange(5, 100)
        self.wm_op.setValue(15)
        self.wm_op.setSuffix(" %  진하기")
        self.wm_angle = QComboBox()
        for label, val in [("비스듬히 (45°)", 45), ("가로로 (0°)", 0), ("세로로 (90°)", 90)]:
            self.wm_angle.addItem(label, val)
        v.addLayout(form_row("모양", self.wm_size, self.wm_op, self.wm_angle))
        self.v.addWidget(c)

        c, v = card("3. 쪽 번호")
        self.num = QCheckBox("쪽 번호 넣기")
        v.addWidget(self.num)
        self.num_fmt = QComboBox()
        for label, key in [("- 1 -", "dash"), ("1", "plain"), ("1 / 10", "total"), ("1쪽", "korean")]:
            self.num_fmt.addItem(label, key)
        self.num_pos = QComboBox()
        for label, key in [("아래 가운데", "bottom-center"), ("아래 오른쪽", "bottom-right"),
                           ("아래 왼쪽", "bottom-left"), ("위 가운데", "top-center"),
                           ("위 오른쪽", "top-right"), ("위 왼쪽", "top-left")]:
            self.num_pos.addItem(label, key)
        v.addLayout(form_row("모양·위치", self.num_fmt, self.num_pos))
        self.num_start = QSpinBox()
        self.num_start.setRange(0, 99999)
        self.num_start.setValue(1)
        self.num_start.setPrefix("시작 번호 ")
        self.num_size = QSpinBox()
        self.num_size.setRange(6, 40)
        self.num_size.setValue(10)
        self.num_size.setSuffix(" pt")
        v.addLayout(form_row("번호", self.num_start, self.num_size))
        self.v.addWidget(c)

        c, v = card("4. 적용할 페이지와 저장 위치")
        self.pages = page_field()
        v.addLayout(form_row("페이지", self.pages))
        v.addWidget(hint("예: '2-'로 적으면 표지(1쪽)를 빼고 넣어요. 쪽 번호는 고른 페이지 안에서 차례로 매겨집니다."))
        self.out = OutputBox()
        v.addWidget(self.out)
        self.v.addWidget(c)

    def jobs(self):
        wm, numbers = self.wm.text().strip(), self.num.isChecked()
        if self.files.paths() and not wm and not numbers:
            raise ValueError("워터마크 글자를 적거나 '쪽 번호 넣기'를 켜 주세요.")
        kw = dict(watermark=wm, wm_size=self.wm_size.value(), wm_opacity=self.wm_op.value() / 100,
                  wm_angle=self.wm_angle.currentData(), numbers=numbers,
                  num_format=self.num_fmt.currentData(), num_pos=self.num_pos.currentData(),
                  num_start=self.num_start.value(), num_size=self.num_size.value(),
                  pages=self.pages.text(), out_dir=self.out.out_dir())
        return [(Path(f).name, lambda cb, f=f: extra.stamp_pdf(f, progress=cb, **kw))
                for f in self.files.paths()]


# ───────────────────────────── 14. 암호 걸기·풀기 ─────────────────────────────

class PasswordPage(ToolPage):
    title, desc = ("암호 걸기·풀기", "PDF를 열 때 암호를 묻게 하거나(AES-256), 암호를 아는 파일의 암호를 없앱니다.")

    def build(self):
        c, v = card("1. 할 일")
        r, self.mode, b = radio_group([("lock", "암호 걸기"), ("unlock", "암호 풀기")], "lock")
        v.addLayout(r)
        b["unlock"].toggled.connect(self._mode_changed)
        self.v.addWidget(c)

        c, v = card("2. PDF 선택 (여러 개 가능)")
        self.files = FileList(PDF_EXT, show_pages=False)
        v.addWidget(self.files)
        self.v.addWidget(c)

        c, v = card("3. 암호")
        self.pw = QLineEdit()
        self.pw.setEchoMode(QLineEdit.Password)
        self.pw.setPlaceholderText("암호")
        v.addLayout(form_row("암호", self.pw))
        self.pw2 = QLineEdit()
        self.pw2.setEchoMode(QLineEdit.Password)
        self.pw2.setPlaceholderText("한 번 더 입력")
        self.pw2_row = QWidget()
        rr = form_row("암호 확인", self.pw2)
        rr.setContentsMargins(0, 0, 0, 0)
        self.pw2_row.setLayout(rr)
        v.addWidget(self.pw2_row)
        self.show = QCheckBox("암호 보이기")
        self.show.toggled.connect(lambda on: [e.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password)
                                              for e in (self.pw, self.pw2)])
        v.addWidget(self.show)
        self.pw_hint = hint("암호를 잊으면 SkonPDF로도 열 수 없어요. 꼭 따로 적어 두세요. 여러 파일에 같은 암호가 걸려요.")
        v.addWidget(self.pw_hint)
        self.v.addWidget(c)

        c, v = card("4. 저장 위치")
        self.out = OutputBox()
        v.addWidget(self.out)
        self.v.addWidget(c)

    def run_label(self):
        return "실행"

    def _mode_changed(self, unlock):
        self.pw2_row.setVisible(not unlock)
        self.pw_hint.setText("파일을 열 때 쓰는 암호를 넣어 주세요. 암호를 모르는 파일은 풀 수 없어요."
                             if unlock else
                             "암호를 잊으면 SkonPDF로도 열 수 없어요. 꼭 따로 적어 두세요. 여러 파일에 같은 암호가 걸려요.")

    def jobs(self):
        files = self.files.paths()
        if not files:
            return []
        pw, d = self.pw.text(), self.out.out_dir()
        if checked_key(self.mode) == "lock":
            if len(pw) < 4:
                raise ValueError("암호는 4글자 이상으로 정해 주세요.")
            if pw != self.pw2.text():
                raise ValueError("두 번 입력한 암호가 서로 달라요.")
            return [(Path(f).name, lambda cb, f=f: extra.encrypt_pdf(f, pw, d, progress=cb)) for f in files]
        if not pw:
            raise ValueError("파일의 암호를 입력해 주세요.")
        return [(Path(f).name, lambda cb, f=f: extra.decrypt_pdf(f, pw, d, progress=cb)) for f in files]


# ───────────────────────────── 15. 글자 인식(OCR) ─────────────────────────────

class OcrPage(ToolPage):
    title, desc = ("글자 인식(OCR)", "스캔하거나 사진으로 찍은 PDF에서 글자를 읽어, 검색하고 복사할 수 있는 PDF로 만듭니다. "
                   "PC에 들어 있는 Windows 한국어 글자 인식을 써서 인터넷 없이 동작해요.")

    def run_label(self):
        return "글자 인식 시작"

    def build(self):
        self.note, nv = card()
        self.note.setObjectName("notice")
        self.note_lbl = QLabel("")
        self.note_lbl.setWordWrap(True)
        nv.addWidget(self.note_lbl)
        self.v.addWidget(self.note)
        self._check()

        c, v = card("1. PDF 선택 (여러 개 가능)")
        self.files = FileList(PDF_EXT)
        v.addWidget(self.files)
        self.v.addWidget(c)

        c, v = card("2. 설정")
        self.pages = page_field()
        v.addLayout(form_row("페이지", self.pages))
        self.quality = QComboBox()
        self.quality.addItem("보통 (빠름)", 300)
        self.quality.addItem("작은 글씨까지 꼼꼼히 (느림)", 400)
        v.addLayout(form_row("정밀도", self.quality))
        self.skip = QCheckBox("이미 글자가 있는 쪽은 건너뛰기")
        self.skip.setChecked(True)
        v.addWidget(self.skip)
        self.also_hwpx = QCheckBox("한글에 붙여넣기용 파일(.hwpx)도 함께 만들기")
        v.addWidget(self.also_hwpx)
        v.addWidget(hint("만들어진 PDF는 보기에는 원본과 같고, 그 위에 보이지 않는 글자가 깔려 있어요. "
                         "글자가 반듯하고 선명할수록 잘 읽어요."))
        self.v.addWidget(c)

        c, v = card("3. 저장 위치")
        self.out = OutputBox()
        v.addWidget(self.out)
        self.v.addWidget(c)

        self.paste_btn = QPushButton("한글에 붙여넣기용 텍스트 보기")
        self.paste_btn.setObjectName("ghost")
        self.paste_btn.setVisible(False)
        self.paste_btn.clicked.connect(self._to_paste)

    def _check(self):
        ok, msg = ocr.check_korean()
        self.ocr_ok = ok
        self.note_lbl.setText(("✅ " if ok else "⚠️ ") + msg)

    def _on_done(self, outs, errors):
        super()._on_done(outs, errors)
        pdfs = [p for p in outs if str(p).lower().endswith(".pdf")]
        self._last_pdf = pdfs[0] if pdfs else None
        if self._last_pdf and self.run_row.indexOf(self.paste_btn) < 0:
            self.run_row.insertWidget(2, self.paste_btn)
        self.paste_btn.setVisible(bool(self._last_pdf))

    def _to_paste(self):
        win = self.window()
        if hasattr(win, "open_paste") and self._last_pdf:
            win.open_paste(str(self._last_pdf))

    def jobs(self):
        files = self.files.paths()
        if not files:
            return []
        self._check()
        if not self.ocr_ok:
            raise ValueError(self.note_lbl.text().lstrip("⚠️ "))
        pg, d, dpi, skip, hw = (self.pages.text(), self.out.out_dir(), self.quality.currentData(),
                                self.skip.isChecked(), self.also_hwpx.isChecked())

        def job(cb, f):
            res = ocr.ocr_pdf(f, pg, skip_text_pages=skip, out_dir=d, dpi=dpi, progress=cb)
            if hw:
                res += pastetext.export(res[0], "hwpx", out_dir=d)
            return res
        return [(Path(f).name, lambda cb, f=f: job(cb, f)) for f in files]


# ───────────────────────────── 16. 한글에 붙여넣기 ─────────────────────────────

class PasteWindow(WorkWindow):
    """왼쪽은 PDF, 오른쪽은 정리된 글. 끌어 고르면 바로 복사된다."""

    def __init__(self, page, src: str):
        super().__init__("PDF 보며 골라 복사하기", page)
        self.page = page
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 14, 18, 14)
        split = QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)
        self.picker = PickEditor(view_height=300)
        self.picker.picked.connect(page._picked)
        split.addWidget(self.picker)

        side = QWidget()
        sv = QVBoxLayout(side)
        sv.setContentsMargins(14, 0, 0, 0)
        sv.setSpacing(8)
        head = QLabel("옮길 글 (고칠 수 있어요)")
        head.setObjectName("cardTitle")
        sv.addWidget(head)
        self.append = QCheckBox("이어 붙이기 (여러 군데를 차례로 모으기)")
        self.append.setChecked(page._append)
        self.append.toggled.connect(lambda on: setattr(page, "_append", on))
        sv.addWidget(self.append)
        row = QHBoxLayout()
        for label, fn, name in [("이 쪽 전체 고르기", self._pick_page, "ghost"), ("비우기", self._clear, "ghost"),
                                ("복사하기", lambda: page._copy(), "primary")]:
            b = QPushButton(label)
            b.setObjectName(name)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch()
        sv.addLayout(row)
        self.msg = QLabel("왼쪽 PDF에서 옮길 부분을 마우스로 끌어 고르세요.")
        self.msg.setObjectName("okmsg")
        self.msg.setWordWrap(True)
        sv.addWidget(self.msg)
        self.preview = QPlainTextEdit()
        self.preview.setObjectName("preview")
        self.preview.setPlaceholderText("고른 부분의 글이 여기에 나와요.")
        self.preview.setPlainText(page.preview.toPlainText())
        self.preview.textChanged.connect(lambda: page.preview.setPlainText(self.preview.toPlainText()))
        sv.addWidget(self.preview, 1)
        split.addWidget(side)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        v.addWidget(split, 1)

        bottom = QHBoxLayout()
        bottom.addWidget(hint("복사한 뒤 한글로 가서 Ctrl+V로 붙이면 돼요. 이 창은 열어 둔 채로 한글과 오가며 써도 돼요."), 1)
        done = QPushButton("닫기")
        done.setObjectName("primary")
        done.clicked.connect(self.accept)
        bottom.addWidget(done)
        v.addLayout(bottom)
        self.picker.set_file(src)

    def show_text(self, text: str):
        self.preview.blockSignals(True)
        self.preview.setPlainText(text)
        self.preview.blockSignals(False)
        self.preview.moveCursor(QTextCursor.End)

    def _pick_page(self):
        ed = self.picker
        if ed.src and ed.n:
            ed.canvas.boxes[:] = [(0.0, 0.0, 1.0, 1.0)]
            ed.canvas.update()
            self.page._picked(ed.pno, (0.0, 0.0, 1.0, 1.0))

    def _clear(self):
        self.preview.clear()
        self.picker.set_marks([])
        self.msg.setText("비웠어요. 왼쪽 PDF에서 옮길 부분을 끌어 고르세요.")


class PastePage(ToolPage):
    title, desc = ("한글에 붙여넣기", "PDF 글자를 한글(HWP)에 붙였을 때 줄이 끊기거나 띄어쓰기·서식이 깨지지 않도록 정리합니다. "
                   "PDF를 보면서 필요한 부분만 끌어 골라 복사하거나, 문서 전체를 한꺼번에 정리할 수 있어요.")

    def run_label(self):
        return "텍스트 만들기"

    def build(self):
        c, v = card("1. PDF 선택")
        self.files = FileList(PDF_EXT, multi=False)
        v.addWidget(self.files)
        v.addWidget(hint("글자를 고를 수 있는 PDF라면 바로 쓸 수 있어요. 스캔한 PDF는 먼저 '글자 인식(OCR)'을 해 주세요."))
        self.v.addWidget(c)

        c, b, self.pick_msg = work_card(
            "2. PDF 보면서 골라 복사하기",
            "PDF를 넣으면 큰 창이 열려요. 옮길 부분을 마우스로 끌어 고르면 그 부분만 깨지지 않게 정리되어 "
            "바로 복사되고, 한글에서 Ctrl+V로 붙이면 돼요. 창을 닫았다면 아래 단추로 다시 열 수 있어요.",
            "큰 창에서 보며 고르기")
        b.clicked.connect(self._open_big)
        self.v.addWidget(c)
        self._append = False
        self._big = None
        self._auto_for = None
        self.files.changed.connect(self._file_changed)

        c, v = card("3. 설정 (문서 전체를 한꺼번에 정리할 때)")
        self.pages = page_field()
        v.addLayout(form_row("페이지", self.pages))
        self.tables = QCheckBox("선으로 그린 표는 표로 살리기")
        self.tables.setChecked(True)
        self.heads = QCheckBox("머리말·꼬리말·쪽 번호 빼기")
        self.heads.setChecked(True)
        v.addWidget(self.tables)
        v.addWidget(self.heads)
        self.v.addWidget(c)

        c, v = card("4. 미리보기 (고칠 수 있어요)")
        self.preview = QPlainTextEdit()
        self.preview.setObjectName("preview")
        self.preview.setPlaceholderText("위 PDF에서 끌어 고르거나 '텍스트 만들기'를 누르면 여기에 정리된 글이 나와요. "
                                        "필요하면 직접 고친 뒤 복사하거나 저장하세요.")
        self.preview.setMinimumHeight(320)
        v.addWidget(self.preview)
        row = QHBoxLayout()
        self.stats = QLabel("")
        self.stats.setObjectName("muted")
        row.addWidget(self.stats, 1)
        for label, fn, name in [("복사하기", self._copy, "primary"), ("HWPX로 저장", lambda: self._save("hwpx"), "ghost"),
                                ("TXT로 저장", lambda: self._save("txt"), "ghost")]:
            b = QPushButton(label)
            b.setObjectName(name)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(fn)
            row.addWidget(b)
        v.addLayout(row)
        v.addWidget(hint("'복사하기'는 숨은 서식 없이 글자만 복사해요. 한글에 붙이면 지금 커서 위치의 글자 모양을 따라가서 깨지지 않아요. "
                         "표까지 그대로 옮기려면 'HWPX로 저장'한 파일을 한글에서 열어 복사하세요."))
        self.v.addWidget(c)
        self.preview.textChanged.connect(self._stats)

    def set_file(self, path: str):
        self.files.clear()
        self.files.add([path])
        self.preview.clear()
        self.status.setText("PDF에서 옮길 부분을 끌어 고르거나 '텍스트 만들기'를 누르세요.")

    def _picked(self, pno: int, frac: tuple):
        f = self.files.current()
        if not f:
            return
        try:
            blocks, marks = pastetext.extract_region(f, pno, frac, tables=self.tables.isChecked())
        except Exception as e:
            QMessageBox.warning(self, APP_NAME, f"글자를 꺼내지 못했어요: {e}")
            return
        if self._big is not None:
            self._big.picker.set_marks(marks)
        text = pastetext.to_text(blocks)
        if not text.strip():
            msg = "고른 곳에서 글자를 찾지 못했어요. 스캔한 PDF라면 먼저 '글자 인식(OCR)'을 해 주세요."
            self.status.setText(msg)
            self.pick_msg.setText(msg)
            if self._big is not None:
                self._big.msg.setText(msg)
            return
        old = self.preview.toPlainText().rstrip()
        appending = self._append and bool(old)
        self.preview.setPlainText(old + "\n" + text if appending else text)
        if self._big is not None:
            self._big.show_text(self.preview.toPlainText())
        self._copy(quiet=True)
        n = len(text)
        msg = (f"고른 부분({n:,}자)을 복사했어요. 한글에서 Ctrl+V로 붙이면 됩니다."
               + (" 이어 붙이기가 켜져 있어 모은 글 전체가 복사돼요." if appending else ""))
        self.status.setText(msg)
        self.pick_msg.setText("✓ " + msg)
        if getattr(self, "_big", None) is not None:
            self._big.msg.setText(msg)

    def _file_changed(self):
        f = self.files.current()
        if f and f != self._auto_for and self.window().isVisible():
            self._auto_for = f
            QTimer.singleShot(150, self._open_big)  # PDF를 넣으면 큰 창을 바로 연다

    def _open_big(self):
        f = self.files.current()
        if not f:
            QMessageBox.information(self, APP_NAME, "먼저 PDF를 골라 주세요.")
            return
        if self._big is not None:
            self._big.raise_()
            self._big.activateWindow()
            return
        self._auto_for = f
        self._big = win = PasteWindow(self, f)
        try:
            win.open_big()
        finally:
            self._big = None

    def _stats(self):
        t = self.preview.toPlainText()
        if not t.strip():
            self.stats.setText("")
            return
        paras = [b for b in pastetext.blocks_from_text(t)]
        np_ = sum(1 for b in paras if b.kind == "p")
        nt = sum(1 for b in paras if b.kind == "table")
        self.stats.setText(f"문단 {np_}개" + (f" · 표 {nt}개" if nt else "") + f" · {len(t):,}자")

    def jobs(self):
        f = self.files.current()
        if not f:
            return []
        pg, tb, hd = self.pages.text(), self.tables.isChecked(), self.heads.isChecked()
        return [("텍스트 만들기", lambda cb: pastetext.extract_blocks(f, pg, tables=tb, drop_headers=hd, progress=cb))]

    def _on_done(self, outs, errors):
        self._finish()
        text = pastetext.to_text(outs)
        self.preview.setPlainText(text)
        self.status.setText("정리했어요. 미리보기를 확인한 뒤 복사하거나 저장하세요." if text else "글자를 찾지 못했어요.")

    def summary(self, outs):
        return ""

    def _copy(self, quiet: bool = False):
        t = self.preview.toPlainText().strip()
        if not t:
            QMessageBox.information(self, APP_NAME, "먼저 PDF에서 끌어 고르거나 '텍스트 만들기'를 눌러 주세요.")
            return
        QApplication.clipboard().setText(t.replace("\n", "\r\n") if os.name == "nt" else t)
        if not quiet:
            self.status.setText("복사했어요. 한글에서 Ctrl+V로 붙이면 됩니다.")

    def _save(self, fmt):
        t = self.preview.toPlainText().strip()
        f = self.files.current()
        if not t or not f:
            QMessageBox.information(self, APP_NAME, "먼저 '텍스트 만들기'를 눌러 주세요.")
            return
        start = str(Path(f).with_name(f"{Path(f).stem}_텍스트.{fmt}"))
        filt = "한글 문서 (*.hwpx)" if fmt == "hwpx" else "텍스트 (*.txt)"
        path, _ = QFileDialog.getSaveFileName(self, "저장", start, filt)
        if not path:
            return
        if not path.lower().endswith("." + fmt):
            path += "." + fmt
        try:
            blocks = pastetext.blocks_from_text(t)
            if Path(path).exists():
                Path(path).unlink()
            out = pastetext.save_hwpx(blocks, path) if fmt == "hwpx" else pastetext.save_txt(blocks, path)
        except Exception as e:
            QMessageBox.warning(self, APP_NAME, f"저장하지 못했어요: {e}")
            return
        self.last_out = Path(out)
        self.open_btn.setVisible(True)
        self.status.setText(f"저장했어요: {Path(out).name}")


# ───────────────────────────── 메인 창 ─────────────────────────────

TOOLS = [
    ("view", "PDF 보기", "열기·확대·찾기·인쇄", ViewPage),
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
    ("organize", "페이지 정리", "썸네일로 순서·회전·삭제", OrganizePage),
    ("redact", "개인정보 가리기", "이름·번호를 완전히 지우기", RedactPage),
    ("stamp", "워터마크·쪽 번호", "여러 파일에 한꺼번에", StampPage),
    ("lock", "암호 걸기·풀기", "열 때 암호 묻기", PasswordPage),
    ("ocr", "글자 인식(OCR)", "스캔 PDF를 글자로", OcrPage),
    ("paste", "한글에 붙여넣기", "줄·서식 안 깨지게 정리", PastePage),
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
#thumbs {{ border: 1px solid #f1e3ea; border-radius: 12px; background: #f8fafc; padding: 6px; }}
#thumbs::item {{ border-radius: 8px; padding: 4px; color: {INK}; }}
#thumbs::item:selected {{ background: #fce7f3; color: #831843; border: 2px solid {PINK}; }}
#okmsg {{ color: #047857; font-size: 13px; }}
#preview {{ background: white; border: 1px solid #e2e8f0; border-radius: 10px; padding: 8px; font-size: 14px; }}
QCheckBox {{ spacing: 6px; }}
#canvasScroll {{ background: #e2e8f0; border: 1px solid #cbd5e1; border-radius: 12px; }}
#canvasScroll > QWidget > QWidget {{ background: #e2e8f0; }}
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
        self._pages: list[QWidget | None] = []
        for i, (ic, t, s, cls) in enumerate(TOOLS):
            b = NavButton(ic, t, s)
            group.addButton(b, i)
            nv.addWidget(b)
            self.stack.addWidget(QWidget())        # 기능 화면은 처음 누를 때 만든다(빨리 켜지도록)
            self._pages.append(None)
        nv.addStretch()
        group.idClicked.connect(self.show_page)
        group.button(0).setChecked(True)
        self.nav_group = group
        self.show_page(0)

        h.addWidget(side)
        h.addWidget(self.stack, 1)
        self._threads = []
        self._viewers = []

    # ── PDF 보기 창 ──
    def receive_files(self, files: list):
        """뒤에 켜진 SkonPDF가 넘긴 파일을 이 프로그램 안에서 연다."""
        opened = False
        for f in files:
            if Path(f).exists() and self.open_viewer(f):
                opened = True
        if not opened:  # 파일 없이 다시 켠 경우: 켜져 있던 창을 앞으로
            if self.isMinimized():
                self.showNormal()
            self.show()
            self.raise_()
            self.activateWindow()

    def open_viewer(self, path: str | None = None):
        """PDF 보기 창(하나)에 파일을 탭으로 연다."""
        host = self._viewers[0] if self._viewers else None
        if host is not None and not host.isVisible():   # 닫히는 중인 창은 쓰지 않는다
            self._viewers.remove(host)
            host = None
        fresh = host is None
        if fresh:
            host = viewer.ViewerTabs()
            host.send_to.connect(self.send_to)
            host.opened.connect(lambda _p: self._refresh_view_page())
            host.destroyed.connect(lambda _=None, h=host: self._viewers.remove(h) if h in self._viewers else None)
            self._viewers.append(host)
            host.showMaximized()
        win = host.add(path) if path else host.add_empty()
        if win is None:
            return None
        if host.isMinimized():
            host.showMaximized()
        host.raise_()
        host.activateWindow()
        if os.name == "nt":  # 다른 프로그램 뒤에 숨지 않도록 맨 앞으로
            try:
                import ctypes
                ctypes.windll.user32.SetForegroundWindow(int(host.winId()))
            except Exception:
                pass
        self._refresh_view_page()
        return win

    def page(self, i: int) -> QWidget:
        """i번째 기능 화면(아직 없으면 지금 만든다)."""
        w = self._pages[i]
        if w is None:
            w = TOOLS[i][3]()
            if isinstance(w, ViewPage):
                w.open_requested.connect(self.open_viewer)
            _tidy_spinboxes(w)
            old = self.stack.widget(i)
            self.stack.insertWidget(i, w)
            self.stack.removeWidget(old)
            old.deleteLater()
            self._pages[i] = w
        return w

    def show_page(self, i: int):
        self.stack.setCurrentWidget(self.page(i))

    def _index_of(self, cls) -> int:
        return next(i for i, t in enumerate(TOOLS) if t[3] is cls)

    def _refresh_view_page(self):
        for w in self._pages:
            if isinstance(w, ViewPage):
                w.refresh()

    def send_to(self, key: str, path: str, pages: str = ""):
        """보기 창에서 고른 편집 기능을 그 창 위에 바로 연다(이 창의 기능 화면 목록은 건드리지 않음)."""
        old = {"redact": "RedactPage", "paste": "PastePage", "organize": "OrganizePage", "ocr": "OcrPage"}
        cls = {c.__name__: c for *_, c in TOOLS}.get(old.get(key, key))
        if cls is None:
            return None
        host = next((h for h in self._viewers if h.isVisible()), None)
        dlg = ToolDialog(cls, path, pages, host or self)
        dlg.open_pdf.connect(self.open_viewer)
        dlg.open_tool.connect(self.send_to)
        dlg.exec()
        return dlg

    def open_paste(self, path: str):
        i = self._index_of(PastePage)
        w = self.page(i)
        w.set_file(path)
        self.nav_group.button(i).setChecked(True)
        self.show_page(i)

    def show_about(self):
        box = QMessageBox(self)
        box.setWindowTitle(f"{APP_NAME} 정보")
        box.setTextFormat(Qt.RichText)
        box.setText(
            f"<b>{APP_NAME}</b> 버전 {__version__}<br><br>"
            f"{COPYRIGHT}<br>{FREE_USE}<br>"
            "복사·수정·다른 분께 나눠 드리기도 자유롭습니다. (MIT 라이선스)<br><br>"
            "함께 들어 있는 오픈소스: PyMuPDF(AGPL v3), Qt·PySide6(LGPL v3), "
            "Pillow(MIT-CMU), python-hwpx(Apache 2.0), lxml(BSD), pywinrt(MIT), pywin32·Python(PSF).<br>"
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


class ToolDialog(QDialog):
    """보기 창에서 편집 기능 하나를 그 창 위에 띄운다. 지금 보던 파일(과 쪽)을 미리 넣어 둔다."""
    open_pdf = Signal(str)                 # 만든 PDF를 보기 창 탭으로
    open_tool = Signal(str, str, str)      # 다른 편집 기능으로 이어서(글자 인식 → 한글에 붙여넣기)

    def __init__(self, cls, path: str, pages: str = "", parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"{cls.title} — {Path(path).name}")
        self.setModal(True)
        self.outs: list[str] = []
        ref = parent.size() if parent is not None else QApplication.primaryScreen().availableGeometry().size()
        w, h = ref.width(), ref.height()
        self.resize(max(720, min(1100, int(w * 0.75))), max(560, min(900, int(h * 0.88))))
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.page = cls()
        _tidy_spinboxes(self.page)
        if isinstance(self.page, PastePage):
            self.page.set_file(path)
        else:
            self.page.files.clear()
            self.page.files.add([path])
        self.page.files.compact(can_add=isinstance(self.page, MergePage))
        if not isinstance(self.page, (PastePage, MergePage)):
            self.page.status.setText("보던 PDF를 넣어 두었어요. 설정을 확인하고 실행을 누르세요.")
        if pages and getattr(self.page, "pages", None) is not None:
            self.page.pages.setText(pages)
        orig = self.page._on_done
        self.page._on_done = lambda outs, errors: (orig(outs, errors), self._done(outs))
        v.addWidget(self.page, 1)

        self.result = QFrame()
        self.result.setObjectName("resultBar")
        self.result.setStyleSheet("#resultBar { background: #fdf2f8; border-top: 1px solid #f5d0e3; }")
        r = QHBoxLayout(self.result)
        r.setContentsMargins(20, 10, 20, 10)
        self.result_lbl = QLabel()
        self.result_lbl.setWordWrap(True)
        self.tab_btn = QPushButton("새 탭으로 열기")
        self.tab_btn.setObjectName("primary")
        self.tab_btn.clicked.connect(self._open_tabs)
        self.folder_btn = QPushButton("결과 폴더 열기")
        self.folder_btn.setObjectName("ghost")
        self.folder_btn.clicked.connect(lambda: self.outs and open_folder(Path(self.outs[0])))
        r.addWidget(self.result_lbl, 1)
        r.addWidget(self.folder_btn)
        r.addWidget(self.tab_btn)
        self.result.setVisible(False)
        v.addWidget(self.result)

        bottom = QHBoxLayout()
        bottom.setContentsMargins(20, 8, 20, 12)
        tip = QLabel("원본 PDF는 그대로 두고 새 파일로 저장해요.")
        tip.setObjectName("muted")
        close = QPushButton("닫기")
        close.setObjectName("ghost")
        close.clicked.connect(self.reject)
        bottom.addWidget(tip, 1)
        bottom.addWidget(close)
        v.addLayout(bottom)

    def _pdfs(self) -> list[str]:
        return [o for o in self.outs if str(o).lower().endswith(".pdf") and Path(o).exists()]

    def _done(self, outs):
        self.outs = [str(o) for o in (outs or [])]
        if not self.outs:
            return
        pdfs = self._pdfs()
        n = len(self.outs)
        name = Path(self.outs[0]).name if n == 1 else f"파일 {n}개"
        self.result_lbl.setText(f"<b>완료!</b> {name}를 만들었어요."
                                + (" 바로 열어 볼까요?" if pdfs else ""))
        self.tab_btn.setVisible(bool(pdfs))
        self.tab_btn.setText("새 탭으로 열기" if len(pdfs) == 1 else f"{min(len(pdfs), 10)}개를 탭으로 열기")
        self.result.setVisible(True)

    def _open_tabs(self):
        pdfs = self._pdfs()[:10]   # 너무 많이 열어 무거워지지 않게 10개까지
        self.accept()
        for f in pdfs:
            self.open_pdf.emit(f)

    def open_paste(self, path: str):  # 글자 인식 화면의 '한글에 붙여넣기' 단추
        self.accept()
        self.open_tool.emit("PastePage", path, "")

    def _busy(self) -> bool:
        w = self.page.worker
        return w is not None and w.isRunning()

    def reject(self):
        if self._busy():
            QMessageBox.information(self, APP_NAME, "작업이 끝날 때까지 잠시 기다려 주세요.")
            return
        super().reject()

    def closeEvent(self, e):
        if self._busy():
            e.ignore()
            QMessageBox.information(self, APP_NAME, "작업이 끝날 때까지 잠시 기다려 주세요.")
            return
        super().closeEvent(e)


class UpdateDialog(QDialog):
    """새 버전 안내 — 바뀐 점을 스크롤해서 읽을 수 있게 보여 준다."""

    def __init__(self, info, parent=None):
        super().__init__(parent)
        self.setWindowTitle("새 버전이 있어요")
        self.setMinimumSize(460, 380)
        v = QVBoxLayout(self)
        v.setContentsMargins(20, 18, 20, 16)
        v.setSpacing(10)
        n = len(info.get("versions") or [])
        more = f" 그 사이 {n}번 바뀌어서, 건너뛰는 버전의 바뀐 점도 함께 보여 드려요." if n > 1 else ""
        head = QLabel(f"<b>{APP_NAME} 새 버전 {info['version']}</b>이 나왔어요. (지금 {__version__}){more}")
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
    if len(sys.argv) >= 2 and sys.argv[1] == "--selftest":  # 설치 파일을 만들 때 쓰는 자체 시험
        from . import selftest
        sys.exit(selftest.run(sys.argv[2] if len(sys.argv) > 2 else "selftest.txt"))
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("skon.pdfdogu")
        except Exception:
            pass
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    from . import single
    pdfs = [str(Path(a).resolve()) for a in sys.argv[1:] if a.lower().endswith(".pdf") and Path(a).exists()]
    inst = single.Instance()
    if not inst.first and single.send(pdfs):  # 이미 켜진 SkonPDF가 있으면 그쪽에서 연다
        sys.exit(0)
    font = QFont("Malgun Gothic" if os.name == "nt" else "Noto Sans CJK KR")
    font.setPointSizeF(10)
    app.setFont(font)
    app.setStyleSheet(STYLE)
    ico = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent)) / "assets" / "app.ico"
    if ico.exists():
        app.setWindowIcon(QIcon(str(ico)))
    w = MainWindow()
    w.show()
    inst.files_received.connect(w.receive_files)
    for a in pdfs:  # "SkonPDF.exe 파일.pdf"(PDF를 두 번 눌러 연 경우)는 바로 보기 창으로
        w.open_viewer(a)
    if getattr(sys, "frozen", False):  # 설치된 프로그램에서만 시작할 때 자동 확인
        w.check_update(manual=False)
    sys.exit(app.exec())
