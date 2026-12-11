"""1.2.0에 더한 기능: 페이지 정리, 개인정보 가리기, 워터마크·페이지 번호, 암호 걸기·풀기.

core.py와 같은 규칙: 결과 파일 경로 목록을 돌려주고 progress(현재, 전체, 메시지)를 받는다.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Sequence

import pymupdf as fitz

from .core import Progress, _open, _p, _save, out_dir_for, parse_pages, unique_path

KOREAN_FONT = "korea"  # PyMuPDF에 들어 있는 한글 글꼴(Droid Sans Fallback)


def _vis_to_page(page: fitz.Page, r: fitz.Rect) -> fitz.Rect:
    """화면에 보이는(회전 반영) 좌표 → 페이지 원래 좌표."""
    r = fitz.Rect(r) * page.derotation_matrix
    r.normalize()
    return r


def _frac_to_rect(page: fitz.Page, frac) -> fitz.Rect:
    vis = page.rect
    x0, y0, x1, y1 = frac
    r = fitz.Rect(vis.x0 + vis.width * x0, vis.y0 + vis.height * y0,
                  vis.x0 + vis.width * x1, vis.y0 + vis.height * y1)
    return _vis_to_page(page, r)


# ──────────────────────────────── 11. 페이지 정리 ────────────────────────────────

def organize_pdf(src, order: Sequence[tuple[int, int]], out_path, progress: Progress = None) -> list[Path]:
    """order = [(원래 쪽 번호(0부터), 더 돌릴 각도)] — 목록 순서대로 새 PDF를 만든다. 빠진 쪽은 버린다."""
    if not order:
        raise ValueError("남길 페이지가 하나도 없어요.")
    doc = _open(src)
    new = fitz.open()
    for i, (pno, rot) in enumerate(order):
        _p(progress, i, len(order), f"{pno + 1}쪽 담는 중")
        new.insert_pdf(doc, from_page=pno, to_page=pno)
        if rot % 360:
            pg = new[-1]
            pg.set_rotation((pg.rotation + rot) % 360)
    path = unique_path(Path(out_path))
    path.parent.mkdir(parents=True, exist_ok=True)
    _save(new, path)
    new.close()
    doc.close()
    _p(progress, 1, 1, "완료")
    return [path]


def thumbnails(src, width: int = 150, progress: Progress = None):
    """(쪽 번호, PNG 바이트)를 차례로 돌려준다."""
    with fitz.open(str(src)) as doc:
        if doc.needs_pass:
            raise ValueError(f"암호가 걸린 PDF는 열 수 없어요: {Path(src).name}")
        n = doc.page_count
        for i in range(n):
            page = doc[i]
            z = width / page.rect.width
            pix = page.get_pixmap(matrix=fitz.Matrix(z, z), alpha=False)
            _p(progress, i, n, f"{i + 1}/{n}쪽")
            yield i, pix.tobytes("png")


# ──────────────────────────────── 12. 개인정보 가리기 ────────────────────────────────

PATTERNS = {
    # 주민등록번호·외국인등록번호: 6자리-7자리 (뒷자리 첫 숫자 1~8)
    "rrn": re.compile(r"(?<!\d)\d{6}\s?[-–~]\s?[1-8]\d{6}(?!\d)"),
    # 휴대전화·일반전화
    "phone": re.compile(r"(?<!\d)(?:01[016789]|0[2-6]\d?)\s?[-.)]?\s?\d{3,4}\s?[-.]?\s?\d{4}(?!\d)"),
    "email": re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"),
}


def _line_chars(page: fitz.Page):
    """줄마다 (글자들 이어 붙인 문자열, 글자별 사각형 목록)."""
    raw = page.get_text("rawdict", flags=fitz.TEXT_PRESERVE_WHITESPACE)
    for b in raw["blocks"]:
        for ln in b.get("lines", []):
            text, boxes = [], []
            for sp in ln["spans"]:
                for ch in sp["chars"]:
                    text.append(ch["c"])
                    boxes.append(fitz.Rect(ch["bbox"]))
            if text:
                yield "".join(text), boxes


def find_sensitive(page: fitz.Page, words: Sequence[str] = (), kinds: Sequence[str] = ()) -> list[fitz.Rect]:
    """찾을 낱말(이름 등)과 종류(rrn/phone/email)에 맞는 글자 영역을 돌려준다(페이지 원래 좌표)."""
    regs = [PATTERNS[k] for k in kinds if k in PATTERNS]
    for w in words:
        w = w.strip()
        if w:
            # 글자 사이에 빈칸이 끼어 있어도 찾는다('홍 길 동')
            regs.append(re.compile(r"\s*".join(re.escape(c) for c in w if not c.isspace())))
    found = []
    if not regs:
        return found
    for text, boxes in _line_chars(page):
        for rg in regs:
            for m in rg.finditer(text):
                rs = [boxes[i] for i in range(m.start(), m.end()) if not text[i].isspace()]
                if rs:
                    r = fitz.Rect(rs[0])
                    for x in rs[1:]:
                        r |= x
                    found.append(r)
    return found


def redact_pdf(src, boxes: dict[int, list] | None = None, words: Sequence[str] = (),
               kinds: Sequence[str] = (), pages: str = "", out_dir=None,
               progress: Progress = None) -> list[Path]:
    """boxes = {쪽 번호: [(왼,위,오른,아래) 비율]} + 찾을 낱말/종류.

    덮기만 하는 것이 아니라 그 아래 글자·그림·선을 실제로 지운다(복사·검색해도 안 나옴).
    """
    boxes = boxes or {}
    doc = _open(src)
    sel = parse_pages(pages, doc.page_count) if (words or kinds) else []
    targets = sorted(set(sel) | set(boxes))
    total = 0
    for i, pno in enumerate(targets):
        _p(progress, i, len(targets), f"{pno + 1}쪽 가리는 중")
        page = doc[pno]
        rects = [_frac_to_rect(page, f) for f in boxes.get(pno, [])]
        if pno in sel:
            rects += [r + (-1, -1, 1, 1) for r in find_sensitive(page, words, kinds)]
        for r in rects:
            page.add_redact_annot(r, fill=(0, 0, 0))
        if rects:
            page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_PIXELS,
                                  graphics=fitz.PDF_REDACT_LINE_ART_REMOVE_IF_TOUCHED)
            total += len(rects)
    if not total:
        doc.close()
        raise ValueError("가릴 곳을 찾지 못했어요. 미리보기에서 영역을 끌어 고르거나, 찾을 낱말을 확인해 주세요.")
    # 문서 정보(작성자 등)와 숨은 데이터도 지운다
    doc.set_metadata({})
    try:
        doc.del_xml_metadata()
    except Exception:
        pass
    d = out_dir_for(src, out_dir)
    path = unique_path(d / f"{Path(src).stem}_가림.pdf")
    doc.save(str(path), garbage=4, deflate=True, clean=True)
    doc.close()
    _p(progress, 1, 1, f"완료 — {total}곳을 지웠어요")
    res = [path]
    return res


# ──────────────────────────────── 13. 워터마크·페이지 번호 ────────────────────────────────

NUMBER_FORMATS = {
    "plain": "{n}",
    "dash": "- {n} -",
    "total": "{n} / {t}",
    "korean": "{n}쪽",
}
POSITIONS = ("bottom-center", "bottom-right", "bottom-left", "top-center", "top-right", "top-left")


def _insert_vis_text(page: fitz.Page, font: fitz.Font, text: str, size: float, vis_center: fitz.Point,
                     angle: float = 0, color=(0, 0, 0), opacity: float = 1.0) -> None:
    """보이는 화면 기준 가운데 점에 글자를 넣는다(페이지가 돌아가 있어도 똑바로 보이게)."""
    w = font.text_length(text, fontsize=size)
    # 보이는 좌표의 가운데 점을 페이지 원래 좌표로 옮기고, 페이지 회전만큼 글자 방향을 되돌린다
    c = vis_center * page.derotation_matrix
    page.insert_font(fontname="SkonKR", fontbuffer=font.buffer)  # 글자 폭이 맞게 실제 글꼴을 넣는다
    page.insert_text(fitz.Point(c.x - w / 2, c.y + size * 0.35), text, fontname="SkonKR",
                     fontsize=size, color=color, fill_opacity=opacity,
                     morph=(c, fitz.Matrix(angle + page.rotation)))


def stamp_pdf(src, watermark: str = "", wm_size: int = 60, wm_opacity: float = 0.15,
              wm_angle: int = 45, numbers: bool = False, num_format: str = "dash",
              num_pos: str = "bottom-center", num_start: int = 1, num_size: int = 10,
              pages: str = "", out_dir=None, progress: Progress = None) -> list[Path]:
    watermark = (watermark or "").strip()
    if not watermark and not numbers:
        raise ValueError("넣을 워터마크 글자를 적거나 페이지 번호를 켜 주세요.")
    doc = _open(src)
    sel = parse_pages(pages, doc.page_count)
    font = fitz.Font(KOREAN_FONT)
    fmt = NUMBER_FORMATS.get(num_format, "{n}")
    total = len(sel)
    for i, pno in enumerate(sel):
        _p(progress, i, total, f"{pno + 1}쪽 넣는 중")
        page = doc[pno]
        page.clean_contents()
        vis = page.rect
        if watermark:
            size = float(wm_size)
            # 페이지보다 크면 줄인다
            diag = (vis.width ** 2 + vis.height ** 2) ** 0.5
            lim = (diag if wm_angle else vis.width) * 0.85
            w = font.text_length(watermark, fontsize=size)
            if w > lim:
                size *= lim / w
            _insert_vis_text(page, font, watermark, size, fitz.Point(vis.width / 2, vis.height / 2),
                             angle=wm_angle, color=(0.55, 0.55, 0.6), opacity=wm_opacity)
        if numbers:
            text = fmt.format(n=num_start + i, t=num_start + total - 1)
            margin = 24
            vpos, hpos = num_pos.split("-")
            y = vis.height - margin if vpos == "bottom" else margin
            tw = font.text_length(text, fontsize=num_size)
            x = {"center": vis.width / 2, "right": vis.width - margin - tw / 2,
                 "left": margin + tw / 2}[hpos]
            _insert_vis_text(page, font, text, num_size, fitz.Point(x, y), color=(0.2, 0.2, 0.25))
    d = out_dir_for(src, out_dir)
    tag = "_".join(x for x in ["워터마크" if watermark else "", "쪽번호" if numbers else ""] if x)
    path = unique_path(d / f"{Path(src).stem}_{tag}.pdf")
    doc.subset_fonts()
    _save(doc, path)
    doc.close()
    _p(progress, 1, 1, "완료")
    return [path]


# ──────────────────────────────── 14. 암호 걸기·풀기 ────────────────────────────────

def is_encrypted(src) -> bool:
    with fitz.open(str(src)) as doc:
        return bool(doc.needs_pass)


def encrypt_pdf(src, password: str, out_dir=None, progress: Progress = None) -> list[Path]:
    if not password:
        raise ValueError("걸 암호를 입력해 주세요.")
    doc = fitz.open(str(src))
    if doc.needs_pass:
        doc.close()
        raise ValueError(f"이미 암호가 걸려 있어요: {Path(src).name}")
    _p(progress, 0, 1, "암호 거는 중")
    d = out_dir_for(src, out_dir)
    path = unique_path(d / f"{Path(src).stem}_암호.pdf")
    perm = int(fitz.PDF_PERM_ACCESSIBILITY | fitz.PDF_PERM_PRINT | fitz.PDF_PERM_COPY
               | fitz.PDF_PERM_ANNOTATE | fitz.PDF_PERM_MODIFY | fitz.PDF_PERM_FORM
               | fitz.PDF_PERM_ASSEMBLE | fitz.PDF_PERM_PRINT_HQ)
    doc.save(str(path), garbage=3, deflate=True, encryption=fitz.PDF_ENCRYPT_AES_256,
             user_pw=password, owner_pw=password, permissions=perm)
    doc.close()
    _p(progress, 1, 1, "완료")
    return [path]


def decrypt_pdf(src, password: str, out_dir=None, progress: Progress = None) -> list[Path]:
    doc = fitz.open(str(src))
    if not doc.needs_pass and not doc.is_encrypted:
        doc.close()
        raise ValueError(f"암호가 걸려 있지 않은 파일이에요: {Path(src).name}")
    if doc.needs_pass and not doc.authenticate(password or ""):
        doc.close()
        raise ValueError(f"암호가 맞지 않아요: {Path(src).name}")
    _p(progress, 0, 1, "암호 푸는 중")
    d = out_dir_for(src, out_dir)
    path = unique_path(d / f"{Path(src).stem}_암호해제.pdf")
    doc.save(str(path), garbage=3, deflate=True, encryption=fitz.PDF_ENCRYPT_NONE)
    doc.close()
    _p(progress, 1, 1, "완료")
    return [path]
