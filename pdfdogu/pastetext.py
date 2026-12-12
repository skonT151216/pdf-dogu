"""한글(HWPX)에 붙여넣기 좋은 텍스트 만들기.

PDF에서 글자를 그냥 복사하면 줄마다 끊기고, 띄어쓰기가 이상하거나 머리말·쪽 번호가 섞여서
한글에 붙이면 서식이 깨진다. 여기서는 글자 위치를 보고
  1) 읽는 순서대로 줄을 다시 만들고
  2) 문장 중간에서 끊긴 줄은 이어 붙여 문단으로 만들고(진짜 문단 나눔은 유지)
  3) 머리말·꼬리말·쪽 번호를 빼고
  4) 이상한 공백·보이지 않는 글자·하이픈 끊김을 고친 뒤
숨은 서식이 없는 순수 텍스트, .txt, .hwpx(문단·표)로 내보낸다.
"""
from __future__ import annotations

import re
import statistics
import unicodedata
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import pymupdf as fitz

from .core import Progress, _open, _p, out_dir_for, parse_pages, unique_path


@dataclass
class Line:
    text: str
    rect: fitz.Rect  # 보이는 쪽 기준
    size: float
    page: int


@dataclass
class Block:
    kind: str  # "p"(문단) 또는 "table"
    text: str = ""
    rows: list | None = None


LIST_MARK = re.compile(
    r"^\s*(?:[-–•·∙◦▪▫■□◆◇○●◎※▶▷►☞✓✔❍❑]|"
    r"[①-⑳⑴-⒇❶-❿]|"
    r"\(?\d{1,3}[.)]\s|\d{1,3}\.\d|"
    r"\(?[가-하][.)]\s|"
    r"\(?[a-zA-Z][.)]\s|"
    r"[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ]+[.)]?\s|[IVX]{1,4}\.\s)")
PAGE_NUM = re.compile(r"^\s*(?:[-–—]\s*)?(?:\d{1,4}|[ivxIVX]{1,6})(?:\s*[-–—])?\s*$|"
                      r"^\s*\d{1,4}\s*/\s*\d{1,4}\s*$|^\s*(?:-\s*)?\d{1,4}\s*쪽\s*(?:-)?\s*$|"
                      r"^\s*(?:page|p\.)\s*\d{1,4}(\s*(?:of|/)\s*\d{1,4})?\s*$", re.I)
SENT_END = re.compile(r"[.?!。」』”\"')\]]\s*$|[다요죠음함임됨까][.]?\s*$")


def _is_cjk(ch: str) -> bool:
    o = ord(ch)
    return 0xAC00 <= o <= 0xD7A3 or 0x3130 <= o <= 0x318F or 0x4E00 <= o <= 0x9FFF


def clean_text(s: str) -> str:
    s = unicodedata.normalize("NFC", s)
    s = (s.replace(" ", " ").replace("　", " ").replace("\t", " ")
         .replace("ﬁ", "fi").replace("ﬂ", "fl").replace("ﬀ", "ff").replace("ﬃ", "ffi"))
    s = re.sub(r"[­​-‏⁠﻿]", "", s)
    s = re.sub(r"[-]", "", s)  # 글꼴 전용 글자(복사하면 깨지는 기호)
    s = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", s)
    s = re.sub(r" {2,}", " ", s)
    s = re.sub(r" +([,.;:!?%)\]}」』”’])", r"\1", s)
    s = re.sub(r"([(\[{「『“‘]) +", r"\1", s)
    return s.strip()


# ──────────────────────────────── 줄 다시 만들기 ────────────────────────────────

def _page_words(page: fitz.Page) -> tuple[list[tuple], float]:
    """쪽의 낱말을 (x0, y0, x1, y1, 낱말) 목록으로 돌려준다.

    굵게 보이려고 같은 글자를 두 번 찍었거나, 글자 위에 글자 인식 층이 한 번 더 깔린 PDF는
    같은 글자가 같은 자리에 두 겹으로 들어 있어 '카페가카페가'처럼 두 번씩 붙어 나온다.
    그래서 같은 글자가 거의 같은 자리에 또 있으면 하나만 남긴다.
    두 번째 값은 겹쳐서 버린 글자의 비율이다."""
    raw = page.get_text("rawdict", flags=fitz.TEXT_PRESERVE_LIGATURES | fitz.TEXT_PRESERVE_WHITESPACE
                        | fitz.TEXT_MEDIABOX_CLIP)
    cell = 6.0
    seen: dict[tuple[int, int], list[tuple[str, fitz.Rect]]] = {}
    total = dropped = 0
    words = []

    def dup(ch: str, r: fitz.Rect) -> bool:
        h = max(1.0, r.height)
        cx, cy = (r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2
        gx, gy = int(cx // cell), int(cy // cell)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for c2, r2 in seen.get((gx + dx, gy + dy), ()):
                    if c2 != ch:
                        continue
                    d = ((cx - (r2.x0 + r2.x1) / 2) ** 2 + (cy - (r2.y0 + r2.y1) / 2) ** 2) ** 0.5
                    inter = fitz.Rect(r) & r2
                    ia = 0.0 if inter.is_empty else inter.get_area()
                    ua = r.get_area() + r2.get_area() - ia
                    if d < 0.25 * min(h, max(1.0, r2.height)) and (ua <= 0 or ia / ua > 0.3):
                        return True
        seen.setdefault((gx, gy), []).append((ch, fitz.Rect(r)))
        return False

    for b in raw.get("blocks", []):
        for ln in b.get("lines", []):
            cur: list[tuple[str, fitz.Rect]] = []

            def flush():
                if cur:
                    rr = fitz.Rect(cur[0][1])
                    for _, q in cur[1:]:
                        rr |= q
                    words.append((rr.x0, rr.y0, rr.x1, rr.y1, "".join(c for c, _ in cur)))
                    cur.clear()
            for sp in ln.get("spans", []):
                for chd in sp.get("chars", []):
                    ch = chd.get("c", "")
                    if not ch or ch.isspace():
                        flush()
                        continue
                    r = fitz.Rect(chd["bbox"])
                    total += 1
                    if dup(ch, r):
                        dropped += 1
                        flush()
                        continue
                    if cur and r.x0 - cur[-1][1].x1 > max(1.0, r.height) * 0.6:
                        flush()  # 같은 줄이라도 멀리 떨어지면 다른 낱말
                    cur.append((ch, r))
            flush()
    return words, (dropped / total if total else 0.0)


def _undouble(s: str) -> str:
    """두 겹 글자가 든 쪽의 표 칸 글자: 'PERPER', 'PER PER' → 'PER'."""
    t = s.strip()
    n = len(t)
    if n >= 2 and n % 2 == 0 and t[: n // 2] == t[n // 2:]:
        return t[: n // 2]
    parts = t.split()
    if len(parts) >= 2 and len(parts) % 2 == 0 and parts[: len(parts) // 2] == parts[len(parts) // 2:]:
        return " ".join(parts[: len(parts) // 2])
    out = []
    for w in parts:
        m = len(w)
        if m >= 2 and m % 2 == 0 and w[: m // 2] == w[m // 2:]:
            w = w[: m // 2]
        if not out or out[-1] != w:
            out.append(w)
    return " ".join(out)


def _page_lines(page: fitz.Page, skip: Sequence[fitz.Rect] = (), raw_words=None,
                clip: fitz.Rect | None = None) -> list[Line]:
    rm = page.rotation_matrix
    words = []
    if raw_words is None:
        raw_words = _page_words(page)[0]
    for x0, y0, x1, y1, w in raw_words:
        r = fitz.Rect(x0, y0, x1, y1) * rm
        r.normalize()
        if not w.strip() or r.is_empty:
            continue
        if clip is not None and not clip.contains(fitz.Point((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2)):
            continue
        if any(fitz.Rect(r).intersect(s).get_area() > 0.5 * r.get_area() for s in skip):
            continue
        words.append((r, w))
    words.sort(key=lambda t: ((t[0].y0 + t[0].y1) / 2, t[0].x0))
    rows: list[list[tuple[fitz.Rect, str]]] = []
    for r, w in words:
        cy, h = (r.y0 + r.y1) / 2, r.height
        for row in reversed(rows[-3:]):
            rr = row[0][0]
            ov = min(r.y1, rr.y1) - max(r.y0, rr.y0)
            if ov > 0.5 * min(h, rr.height) and abs(cy - (rr.y0 + rr.y1) / 2) < 0.6 * max(h, rr.height):
                row.append((r, w))
                break
        else:
            rows.append([(r, w)])
    lines = []
    for row in rows:
        row.sort(key=lambda t: t[0].x0)
        seg: list[tuple[fitz.Rect, str]] = []
        for item in row:
            if seg:
                h = max(1.0, min(item[0].height, seg[-1][0].height))
                if item[0].x0 - seg[-1][0].x1 > h * 2.5:  # 넓은 빈칸 = 다른 단·칸
                    lines.append(_make_line(seg, page.number))
                    seg = []
            seg.append(item)
        if seg:
            lines.append(_make_line(seg, page.number))
    lines.sort(key=lambda l: (round(l.rect.y0 / max(2.0, l.size * 0.5)), l.rect.x0))
    return lines


def _make_line(seg, pno) -> Line:
    text = ""
    prev = None
    for r, w in seg:
        if prev is not None:
            gap = r.x0 - prev[0].x1
            h = max(1.0, min(r.height, prev[0].height))
            tight = gap < h * 0.12
            if not (tight and (_is_cjk(prev[1][-1]) or _is_cjk(w[0]) or not w[0].isalnum())):
                text += " "
        text += w
        prev = (r, w)
    rect = fitz.Rect(seg[0][0])
    for r, _ in seg[1:]:
        rect |= r
    size = statistics.median(r.height for r, _ in seg)
    return Line(clean_text(text), rect, size, pno)


# ──────────────────────────────── 머리말·꼬리말 ────────────────────────────────

def _norm(s: str) -> str:
    return re.sub(r"\d+", "#", s.replace(" ", ""))


def _drop_headers(pages: list[list[Line]], heights: list[float]) -> list[list[Line]]:
    n = len(pages)
    zone = lambda l, h: l.rect.y1 < h * 0.08 or l.rect.y0 > h * 0.92
    cnt = Counter()
    for lines, h in zip(pages, heights):
        cnt.update({_norm(l.text) for l in lines if zone(l, h)})
    repeat = {k for k, v in cnt.items() if n >= 2 and v >= max(2, 0.4 * n)}
    out = []
    for lines, h in zip(pages, heights):
        keep = []
        for l in lines:
            if zone(l, h) and (PAGE_NUM.match(l.text) or _norm(l.text) in repeat):
                continue
            keep.append(l)
        out.append(keep)
    return out


# ──────────────────────────────── 문단 만들기 ────────────────────────────────

def _join(a: str, b: str) -> str:
    if not a:
        return b
    if re.search(r"[A-Za-z]-$", a) and b[:1].islower():
        return a[:-1] + b  # infor- / mation
    return a + " " + b


def _paragraphs(lines: list[Line], layout: dict) -> list[Block]:
    blocks: list[Block] = []
    cur = ""
    prev: Line | None = None
    left, right, gap = layout["left"], layout["right"], layout["gap"]
    for l in lines:
        if l.kind == "table" if hasattr(l, "kind") else False:
            pass
        brk = prev is None
        if prev is not None:
            h = max(l.size, 1.0)
            same_page = l.page == prev.page
            vgap = l.rect.y0 - prev.rect.y1 if same_page else 0
            prev_short = prev.rect.x1 < right - max(3 * h, (right - left) * 0.12)
            indented = l.rect.x0 > left + 1.2 * h and prev.rect.x0 <= left + 1.2 * h
            size_jump = abs(l.size - prev.size) > 0.22 * max(l.size, prev.size)
            if (same_page and vgap > max(gap * 1.6, h * 0.9)) or LIST_MARK.match(l.text) \
                    or size_jump or (prev_short and (SENT_END.search(prev.text) or len(prev.text) < 40)) \
                    or indented or (not same_page and prev_short):
                brk = True
        if brk and cur:
            blocks.append(Block("p", clean_text(cur)))
            cur = ""
        cur = _join(cur, l.text)
        prev = l
    if cur:
        blocks.append(Block("p", clean_text(cur)))
    return blocks


def _layout(lines: list[Line]) -> dict:
    if not lines:
        return {"left": 0, "right": 1, "gap": 4}
    xs = sorted(round(l.rect.x0) for l in lines)
    left = Counter(xs).most_common(1)[0][0]
    ends = sorted(l.rect.x1 for l in lines)
    right = ends[int(len(ends) * 0.9) - 1 if len(ends) > 1 else 0]
    gaps = [b.rect.y0 - a.rect.y1 for a, b in zip(lines, lines[1:])
            if a.page == b.page and 0 < b.rect.y0 - a.rect.y1 < a.size * 3]
    gap = statistics.median(gaps) if gaps else 4
    return {"left": left, "right": right, "gap": gap}


# ──────────────────────────────── 표 ────────────────────────────────

def _tables(page: fitz.Page, doubled: bool = False):
    """선으로 그려진 표만 찾는다(오인식을 줄이려고 2행·2열 이상)."""
    found = []
    try:
        tabs = page.find_tables(strategy="lines")
    except Exception:
        return found
    rm = page.rotation_matrix
    for t in tabs.tables:
        try:
            rows = t.extract()
        except Exception:
            continue
        rows = [[clean_text((c or "").replace("\n", " ")) for c in r] for r in rows]
        if doubled:
            rows = [[_undouble(c) for c in r] for r in rows]
        rows = [r for r in rows if any(r)]
        if len(rows) >= 2 and max(len(r) for r in rows) >= 2:
            r = fitz.Rect(t.bbox) * rm
            r.normalize()
            found.append((r, rows))
    return found


# ──────────────────────────────── 전체 흐름 ────────────────────────────────

def _fix_doubled_punct(lines: list[Line]) -> None:
    """두 겹 글자 쪽: 살짝 어긋나 남은 문장부호 한 겹을 걷어 낸다."""
    for ln in lines:
        ln.text = re.sub(r"(?<!\.)\.\.(?!\.)", ".", ln.text.replace(",,", ","))
        ln.text = re.sub(r"([.,!?]) \1(?=\s|$)", r"\1", ln.text)


def _assemble(lines: list[Line], tabs, lay: dict) -> list[Block]:
    """표 위치를 기준으로 문단을 나눠서 표가 제자리에 들어가게 한다."""
    blocks: list[Block] = []
    rest = lines
    for r, rows in sorted(tabs, key=lambda t: t[0].y0):
        before = [l for l in rest if l.rect.y1 <= r.y0 + 2]
        rest = [l for l in rest if l.rect.y1 > r.y0 + 2]
        blocks += _paragraphs(before, lay)
        blocks.append(Block("table", rows=rows))
    blocks += _paragraphs(rest, lay)
    return blocks


def extract_region(src, pno: int, frac, tables: bool = True):
    """보이는 쪽에서 비율 상자 frac=(x0, y0, x1, y1)로 고른 부분만 정리한다.

    (블록 목록, 고른 낱말 상자들의 비율 좌표 목록)을 돌려준다."""
    doc = _open(src)
    try:
        page = doc[pno]
        W, H = page.rect.width, page.rect.height
        clip = fitz.Rect(frac[0] * W, frac[1] * H, frac[2] * W, frac[3] * H)
        raw_words, ratio = _page_words(page)
        tabs = []
        if tables:
            for r, rows in _tables(page, ratio > 0.2):
                inter = fitz.Rect(r) & clip
                if not inter.is_empty and inter.get_area() > 0.6 * r.get_area():
                    tabs.append((r, rows))
        lines = _page_lines(page, [r for r, _ in tabs], raw_words, clip=clip)
        if ratio > 0.2:
            _fix_doubled_punct(lines)
        if frac[0] <= 0.01 and frac[1] <= 0.01 and frac[2] >= 0.99 and frac[3] >= 0.99:
            # 쪽 전체를 고르면 쪽 번호만 있는 줄은 뺀다
            lines = [l for l in lines if not re.fullmatch(r"[\s\-–—(]*\d{1,4}[\s\-–—)]*(/\s*\d+)?\s*(쪽|페이지)?", l.text)]
        rm = page.rotation_matrix
        marks = []
        for x0, y0, x1, y1, w in raw_words:
            r = fitz.Rect(x0, y0, x1, y1) * rm
            r.normalize()
            if w.strip() and clip.contains(fitz.Point((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2)):
                marks.append((r.x0 / W, r.y0 / H, r.x1 / W, r.y1 / H))
        for r, _ in tabs:
            marks.append((r.x0 / W, r.y0 / H, r.x1 / W, r.y1 / H))
    finally:
        doc.close()
    blocks = _assemble(lines, tabs, _layout(lines)) if (lines or tabs) else []
    return [b for b in blocks if b.kind == "table" or b.text], marks


def extract_blocks(src, pages: str = "", tables: bool = True, drop_headers: bool = True,
                   progress: Progress = None) -> list[Block]:
    doc = _open(src)
    sel = parse_pages(pages, doc.page_count)
    per_page, heights, tabs_pp = [], [], []
    for i, pno in enumerate(sel):
        _p(progress, i, len(sel), f"{pno + 1}쪽 읽는 중")
        page = doc[pno]
        raw_words, dup_ratio = _page_words(page)
        tabs = _tables(page, dup_ratio > 0.2) if tables else []
        lines = _page_lines(page, [r for r, _ in tabs], raw_words)
        if dup_ratio > 0.2:
            _fix_doubled_punct(lines)
        per_page.append(lines)
        heights.append(page.rect.height)
        tabs_pp.append(tabs)
    doc.close()
    if drop_headers:
        per_page = _drop_headers(per_page, heights)
    all_lines = [l for ls in per_page for l in ls]
    if not all_lines and not any(tabs_pp):
        raise ValueError(f"{Path(src).name}: 글자를 찾지 못했어요. 스캔한 PDF라면 먼저 '글자 인식(OCR)'을 해 주세요.")
    lay = _layout(all_lines)
    blocks: list[Block] = []
    for lines, tabs in zip(per_page, tabs_pp):
        blocks += _assemble(lines, tabs, lay)
    # 쪽이 바뀌며 끊긴 문장을 이어 붙인다
    merged: list[Block] = []
    for b in blocks:
        if (merged and b.kind == "p" and merged[-1].kind == "p"
                and not SENT_END.search(merged[-1].text) and not LIST_MARK.match(b.text)
                and len(merged[-1].text) > 40):
            merged[-1] = Block("p", _join(merged[-1].text, b.text))
        else:
            merged.append(b)
    return [b for b in merged if b.kind == "table" or b.text]


def to_text(blocks: Sequence[Block], newline: str = "\n") -> str:
    out = []
    for b in blocks:
        if b.kind == "table":
            out.append(newline.join("\t".join(r) for r in b.rows))
        else:
            out.append(b.text)
    return newline.join(out)


def save_txt(blocks: Sequence[Block], path) -> Path:
    path = unique_path(Path(path))
    path.write_text(to_text(blocks, "\r\n") + "\r\n", encoding="utf-8-sig")
    return path


def save_hwpx(blocks: Sequence[Block], path) -> Path:
    from hwpx import HwpxDocument
    doc = HwpxDocument.new()
    for b in blocks:
        if b.kind == "table":
            ncol = max(len(r) for r in b.rows)
            t = doc.add_table(len(b.rows), ncol)
            for ri, row in enumerate(b.rows):
                for ci in range(ncol):
                    t.set_cell_text(ri, ci, row[ci] if ci < len(row) else "")
            doc.add_paragraph("")
        else:
            doc.add_paragraph(b.text)
    path = unique_path(Path(path))
    doc.save(str(path))
    return path


def export(src, fmt: str, pages: str = "", tables: bool = True, out_dir=None,
           progress: Progress = None) -> list[Path]:
    """일괄 내보내기용: fmt = 'txt' 또는 'hwpx'."""
    blocks = extract_blocks(src, pages, tables=tables, progress=progress)
    d = out_dir_for(src, out_dir)
    base = d / f"{Path(src).stem}_텍스트.{fmt}"
    path = save_hwpx(blocks, base) if fmt == "hwpx" else save_txt(blocks, base)
    _p(progress, 1, 1, "완료")
    return [path]


def blocks_from_text(text: str) -> list[Block]:
    """미리보기에서 고친 글을 다시 문단·표로 나눈다(탭이 든 줄이 이어지면 표)."""
    blocks: list[Block] = []
    rows: list[list[str]] = []
    for line in text.replace("\r\n", "\n").split("\n"):
        if "\t" in line:
            rows.append(line.split("\t"))
            continue
        if rows:
            blocks.append(Block("table", rows=rows) if len(rows) >= 2 else Block("p", " ".join(rows[0]).strip()))
            rows = []
        line = line.strip()
        if line:
            blocks.append(Block("p", line))
    if rows:
        blocks.append(Block("table", rows=rows) if len(rows) >= 2 else Block("p", " ".join(rows[0]).strip()))
    return blocks
