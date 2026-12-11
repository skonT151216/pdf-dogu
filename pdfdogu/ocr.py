"""글자 인식(OCR) — Windows 10/11에 들어 있는 OCR(Windows.Media.Ocr)을 쓴다.

따로 큰 OCR 프로그램을 넣지 않고, PC에 깔린 한국어 인식기를 사용한다.
스캔한 PDF의 각 쪽을 그림으로 그린 뒤 인식하고, 인식한 글자를 보이지 않는 글자 층으로
같은 자리에 깔아 '검색·복사되는 PDF'를 만든다.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf as fitz

from .core import Progress, _open, _p, _save, out_dir_for, parse_pages, unique_path
from .extra import KOREAN_FONT

LANG_HELP = ("이 PC에 Windows 한국어 글자 인식 기능이 없어요.\n\n"
             "Windows 설정 → 시간 및 언어 → 언어 및 지역 → '언어 추가'에서 '한국어'를 추가하면 함께 설치됩니다. "
             "(한국어 Windows에는 보통 이미 들어 있어요.) 설치한 뒤 SkonPDF를 다시 켜 주세요.")


@dataclass
class OcrWord:
    text: str
    rect: fitz.Rect  # 보이는 쪽 기준 좌표(pt)


@dataclass
class OcrLine:
    words: list[OcrWord] = field(default_factory=list)

    @property
    def rect(self) -> fitz.Rect:
        r = fitz.Rect(self.words[0].rect)
        for w in self.words[1:]:
            r |= w.rect
        return r

    @property
    def text(self) -> str:
        """낱말 사이 간격을 보고 띄어쓰기를 정한다(글자마다 띄어 주는 인식기 대비)."""
        words = [w for w in self.words if w.text.strip()]
        sp = _spaces(words)
        return "".join(w.text.strip() + (" " if s else "") for w, s in zip(words, sp)).strip()


def _is_cjk(ch: str) -> bool:
    o = ord(ch)
    return 0xAC00 <= o <= 0xD7A3 or 0x3130 <= o <= 0x318F or 0x4E00 <= o <= 0x9FFF


# ──────────────────────────────── Windows OCR 엔진 ────────────────────────────────

def _spaces(words: list["OcrWord"]) -> list[bool]:
    """낱말마다 뒤에 띄어쓰기를 둘지 정한다.

    Windows 인식기는 한국어를 어절 단위로 주기도 하고, 글자 하나씩 쪼개 주기도 한다.
    낱말이 대부분 한 글자면 '글자 단위'로 보고, 줄 안의 보통 글자 간격보다 확실히 넓은 곳만 띄운다.
    """
    n = len(words)
    out = [False] * n
    if n < 2:
        return out
    texts = [w.text.strip() for w in words]
    single = sum(1 for t in texts if len(t) == 1 and _is_cjk(t)) / n
    gaps = []
    for a, b, ta, tb in zip(words, words[1:], texts, texts[1:]):
        h = max(1.0, min(a.rect.height, b.rect.height))
        gaps.append(((b.rect.x0 - a.rect.x1) / h, _is_cjk(ta[-1]) and _is_cjk(tb[0])))
    cjk_gaps = sorted(g for g, c in gaps if c)
    if single >= 0.6 and len(cjk_gaps) >= 3:
        base = cjk_gaps[len(cjk_gaps) // 3]  # 글자 사이 보통 간격
        thr = max(0.15, base + 0.12)
    else:
        thr = 0.05  # 어절 단위로 받은 경우: 거의 붙어 있지 않으면 띄운다
    for i, (g, cjk) in enumerate(gaps):
        out[i] = (not cjk) or g > thr
    return out


def _winrt():
    try:
        from winrt.windows.globalization import Language
        from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
        from winrt.windows.media.ocr import OcrEngine
        from winrt.windows.security.cryptography import CryptographicBuffer
    except Exception as e:  # Windows가 아니거나 너무 오래된 Windows
        raise RuntimeError("글자 인식은 Windows 10 이상에서만 쓸 수 있어요.") from e
    return Language, BitmapPixelFormat, SoftwareBitmap, OcrEngine, CryptographicBuffer


def available_languages() -> list[str]:
    try:
        *_, OcrEngine, _cb = _winrt()
        return [l.language_tag for l in OcrEngine.available_recognizer_languages]
    except Exception:
        return []


def check_korean() -> tuple[bool, str]:
    """(쓸 수 있는지, 안내 문구)."""
    try:
        Language, _f, _s, OcrEngine, _cb = _winrt()
    except RuntimeError as e:
        return False, str(e)
    for tag in ("ko-KR", "ko"):
        try:
            if OcrEngine.is_language_supported(Language(tag)):
                return True, "이 PC의 Windows 한국어 글자 인식을 사용합니다."
        except Exception:
            pass
    return False, LANG_HELP


def _init_com() -> None:
    """작업 스레드에서도 Windows 런타임을 쓸 수 있게 준비한다(이미 돼 있으면 그냥 넘어감)."""
    try:
        import ctypes
        ctypes.windll.ole32.CoInitializeEx(None, 0)  # COINIT_MULTITHREADED
    except Exception:
        pass


class Recognizer:
    def __init__(self, lang: str = "ko-KR"):
        _init_com()
        Language, self.Fmt, self.SB, OcrEngine, self.CB = _winrt()
        eng = None
        for tag in (lang, lang.split("-")[0]):
            try:
                eng = OcrEngine.try_create_from_language(Language(tag))
            except Exception:
                eng = None
            if eng:
                break
        if eng is None:
            raise RuntimeError(LANG_HELP)
        self.engine = eng
        try:
            self.max_dim = int(OcrEngine.max_image_dimension)
        except Exception:
            self.max_dim = 4000

    def recognize_rgba(self, data: bytes, w: int, h: int):
        buf = self.CB.create_from_byte_array(data)
        bmp = self.SB.create_copy_from_buffer(buf, self.Fmt.BGRA8, w, h)
        return asyncio.run(self._run(bmp))

    async def _run(self, bmp):
        return await self.engine.recognize_async(bmp)


def _pix_to_bgra(pix: fitz.Pixmap) -> bytes:
    from PIL import Image
    im = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    return im.convert("RGBA").tobytes("raw", "BGRA")


def recognize_page(rec: Recognizer, page: fitz.Page, dpi: int = 300) -> list[OcrLine]:
    vis = page.rect
    longest = max(vis.width, vis.height) * dpi / 72
    if longest > rec.max_dim:
        dpi = int(rec.max_dim * 72 / max(vis.width, vis.height)) - 1
    pix = page.get_pixmap(dpi=dpi, alpha=False, colorspace=fitz.csRGB)
    res = rec.recognize_rgba(_pix_to_bgra(pix), pix.width, pix.height)
    k = 72 / dpi
    lines = []
    for ln in res.lines:
        ws = []
        for w in ln.words:
            b = w.bounding_rect
            ws.append(OcrWord(w.text, fitz.Rect(b.x * k, b.y * k, (b.x + b.width) * k, (b.y + b.height) * k)))
        if ws:
            lines.append(OcrLine(ws))
    return lines


# ──────────────────────────────── 보이지 않는 글자 층 ────────────────────────────────

def add_text_layer(page: fitz.Page, lines: list[OcrLine], font: fitz.Font | None = None) -> int:
    """인식 결과를 같은 자리에 보이지 않는 글자(render_mode=3)로 깐다. 넣은 낱말 수를 돌려준다."""
    font = font or fitz.Font(KOREAN_FONT)
    page.insert_font(fontname="SkonKR", fontbuffer=font.buffer)
    n = 0
    for ln in lines:
        words = [w for w in ln.words if w.text.strip()]
        # 낱말 뒤에 진짜 빈칸을 붙여야 복사할 때 띄어쓰기가 살아난다.
        for w, space in zip(words, _spaces(words)):
            text = w.text.strip()
            text_out = text + " " if space else text
            vr = w.rect
            size = max(4.0, vr.height * 0.9)
            tl = font.text_length(text, fontsize=size) or 1
            sx = vr.width / tl
            # 보이는 좌표 → 원래 좌표, 글자 기준선은 상자 아래쪽 근처
            start_vis = fitz.Point(vr.x0, vr.y1 - vr.height * 0.18)
            start = start_vis * page.derotation_matrix
            m = fitz.Matrix(sx, 0, 0, 1, 0, 0) * fitz.Matrix(page.rotation)
            page.insert_text(start, text_out, fontname="SkonKR", fontsize=size, render_mode=3,
                             morph=(start, m))
            n += 1
    return n


def page_has_text(page: fitz.Page, min_chars: int = 15) -> bool:
    return len(page.get_text("text").strip()) >= min_chars


def ocr_pdf(src, pages: str = "", skip_text_pages: bool = True, out_dir=None, dpi: int = 300,
            recognizer: Recognizer | None = None, progress: Progress = None) -> list[Path]:
    rec = recognizer or Recognizer("ko-KR")
    doc = _open(src)
    sel = parse_pages(pages, doc.page_count)
    font = fitz.Font(KOREAN_FONT)
    done = skipped = 0
    for i, pno in enumerate(sel):
        page = doc[pno]
        if skip_text_pages and page_has_text(page):
            skipped += 1
            _p(progress, i, len(sel), f"{pno + 1}쪽은 이미 글자가 있어 건너뜀")
            continue
        _p(progress, i, len(sel), f"{pno + 1}쪽 글자 인식 중")
        lines = recognize_page(rec, page, dpi=dpi)
        if lines:
            add_text_layer(page, lines, font)
            done += 1
    if not done:
        doc.close()
        if skipped:
            raise ValueError(f"{Path(src).name}: 모든 쪽에 이미 글자가 있어요. 바로 '한글에 붙여넣기' 기능을 쓰면 됩니다.")
        raise ValueError(f"{Path(src).name}: 인식된 글자가 없어요. 스캔 상태(해상도·기울기)를 확인해 주세요.")
    d = out_dir_for(src, out_dir)
    path = unique_path(d / f"{Path(src).stem}_글자인식.pdf")
    doc.subset_fonts()
    _save(doc, path)
    doc.close()
    _p(progress, 1, 1, f"완료 — {done}쪽 인식" + (f", {skipped}쪽 건너뜀" if skipped else ""))
    return [path]
