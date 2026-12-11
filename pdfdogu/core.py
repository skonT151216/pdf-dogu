"""PDF 처리 핵심 기능 (화면과 분리된 순수 함수 모음).

모든 함수는 결과 파일 경로 목록을 돌려주며, progress(현재, 전체, 메시지) 콜백을 받을 수 있다.
"""
from __future__ import annotations

import io
import re
from pathlib import Path
from typing import Callable, Sequence

import pymupdf as fitz
from PIL import Image, ImageOps

Progress = Callable[[int, int, str], None] | None


class Result(list):
    """결과 파일 목록 + 일부 실패한 항목 메시지."""

    def __init__(self, items=(), errors=()):
        super().__init__(items)
        self.errors = list(errors)


def _p(progress: Progress, cur: int, total: int, msg: str = "") -> None:
    if progress:
        progress(cur, total, msg)


# ──────────────────────────────── 공통 도우미 ────────────────────────────────

def parse_pages(text: str, page_count: int) -> list[int]:
    """'1-3, 5, 8-' 같은 문자열을 0부터 시작하는 페이지 번호 목록으로 바꾼다.

    빈 문자열이면 전체 페이지. '-3'은 1~3, '8-'은 8~끝.
    """
    text = (text or "").strip()
    if not text:
        return list(range(page_count))
    result: list[int] = []
    for part in re.split(r"[,\s]+", text.replace("~", "-")):
        if not part:
            continue
        m = re.fullmatch(r"(\d*)-(\d*)", part)
        if m:
            a = int(m.group(1)) if m.group(1) else 1
            b = int(m.group(2)) if m.group(2) else page_count
        elif part.isdigit():
            a = b = int(part)
        else:
            raise ValueError(f"페이지 표기를 이해할 수 없어요: '{part}'  (예: 1-3, 5, 8-)")
        if a < 1 or b > page_count or a > b:
            raise ValueError(f"'{part}'는 범위를 벗어났어요. 이 문서는 1~{page_count}쪽입니다.")
        result.extend(range(a - 1, b))
    return result


def parse_groups(text: str, page_count: int) -> list[list[int]]:
    """'1-3, 4-6, 7-' → [[0,1,2],[3,4,5],[6..]] (범위 하나가 파일 하나)."""
    groups = []
    for part in re.split(r"[,\s]+", (text or "").strip()):
        if part:
            groups.append(parse_pages(part, page_count))
    if not groups:
        raise ValueError("나눌 범위를 입력해 주세요. (예: 1-3, 4-6, 7-)")
    return groups


def unique_path(path: Path) -> Path:
    """같은 이름이 있으면 '이름 (2).pdf'처럼 번호를 붙인다."""
    if not path.exists():
        return path
    stem, suf = path.stem, path.suffix
    i = 2
    while True:
        cand = path.with_name(f"{stem} ({i}){suf}")
        if not cand.exists():
            return cand
        i += 1


def out_dir_for(src: str | Path, out_dir: str | Path | None) -> Path:
    d = Path(out_dir) if out_dir else Path(src).parent
    d.mkdir(parents=True, exist_ok=True)
    return d


def _open(src: str | Path) -> fitz.Document:
    doc = fitz.open(str(src))
    if doc.needs_pass:
        raise ValueError(f"암호가 걸린 PDF는 열 수 없어요: {Path(src).name}")
    return doc


def _save(doc: fitz.Document, path: Path) -> None:
    doc.save(str(path), garbage=3, deflate=True)


def human_size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return str(n)


# ──────────────────────────────── 1. 분할 ────────────────────────────────

def split_pdf(src, out_dir=None, mode: str = "every", every: int = 1,
              ranges: str = "", progress: Progress = None) -> list[Path]:
    """mode='every' → every쪽씩, mode='ranges' → 범위마다 한 파일."""
    doc = _open(src)
    n = doc.page_count
    if mode == "every":
        every = max(1, int(every))
        groups = [list(range(i, min(i + every, n))) for i in range(0, n, every)]
    else:
        groups = parse_groups(ranges, n)
    d = out_dir_for(src, out_dir)
    stem = Path(src).stem
    outs = []
    for i, g in enumerate(groups, 1):
        _p(progress, i - 1, len(groups), f"{i}/{len(groups)} 파일 만드는 중")
        new = fitz.open()
        for pno in g:
            new.insert_pdf(doc, from_page=pno, to_page=pno)
        label = f"{g[0] + 1}" if len(g) == 1 else f"{g[0] + 1}-{g[-1] + 1}"
        path = unique_path(d / f"{stem}_{label}쪽.pdf")
        _save(new, path)
        new.close()
        outs.append(path)
    doc.close()
    _p(progress, len(groups), len(groups), "완료")
    return outs


# ──────────────────────────────── 2. 페이지 추출 ────────────────────────────────

def extract_pages(src, pages: str, out_dir=None, progress: Progress = None) -> list[Path]:
    doc = _open(src)
    sel = parse_pages(pages, doc.page_count)
    if not pages.strip():
        raise ValueError("추출할 페이지를 입력해 주세요. (예: 1, 3-5)")
    new = fitz.open()
    for i, pno in enumerate(sel):
        _p(progress, i, len(sel), f"{pno + 1}쪽 복사")
        new.insert_pdf(doc, from_page=pno, to_page=pno)
    d = out_dir_for(src, out_dir)
    safe = re.sub(r"[^\d,\-]", "", pages.replace(" ", ""))[:40]
    path = unique_path(d / f"{Path(src).stem}_추출({safe}).pdf")
    _save(new, path)
    new.close()
    doc.close()
    _p(progress, 1, 1, "완료")
    return [path]


# ──────────────────────────────── 3. 합치기 ────────────────────────────────

def merge_pdfs(srcs: Sequence, out_path, progress: Progress = None) -> list[Path]:
    if len(srcs) < 2:
        raise ValueError("합칠 PDF를 2개 이상 넣어 주세요.")
    new = fitz.open()
    for i, s in enumerate(srcs):
        _p(progress, i, len(srcs), f"{Path(s).name} 붙이는 중")
        doc = _open(s)
        new.insert_pdf(doc)
        doc.close()
    path = unique_path(Path(out_path))
    path.parent.mkdir(parents=True, exist_ok=True)
    _save(new, path)
    new.close()
    _p(progress, 1, 1, "완료")
    return [path]


# ──────────────────────────────── 4. 영역 자르기 ────────────────────────────────

def crop_pdf(src, frac_rect: tuple[float, float, float, float], pages: str = "",
             out_dir=None, progress: Progress = None) -> list[Path]:
    """frac_rect = (왼, 위, 오른, 아래) — 화면에 보이는 쪽 기준 0~1 비율.

    내용은 지우지 않고 보이는 영역(CropBox)만 바꾸므로 글자·벡터가 그대로 남는다.
    """
    x0, y0, x1, y1 = frac_rect
    if not (0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1):
        raise ValueError("자를 영역을 먼저 지정해 주세요.")
    doc = _open(src)
    sel = parse_pages(pages, doc.page_count)
    for i, pno in enumerate(sel):
        _p(progress, i, len(sel), f"{pno + 1}쪽 자르는 중")
        page = doc[pno]
        vis = page.rect  # 회전이 반영된, 지금 보이는 크기
        r = fitz.Rect(vis.x0 + vis.width * x0, vis.y0 + vis.height * y0,
                      vis.x0 + vis.width * x1, vis.y0 + vis.height * y1)
        r = r * page.derotation_matrix          # 회전 전 좌표로
        r.normalize()
        cb = page.cropbox                        # 기존 CropBox 위치만큼 이동
        r = fitz.Rect(r.x0 + cb.x0, r.y0 + cb.y0, r.x1 + cb.x0, r.y1 + cb.y0)
        r = r & page.mediabox
        page.set_cropbox(r)
    d = out_dir_for(src, out_dir)
    path = unique_path(d / f"{Path(src).stem}_자르기.pdf")
    _save(doc, path)
    doc.close()
    _p(progress, 1, 1, "완료")
    return [path]


# ──────────────────────────────── 5. 용량 줄이기 ────────────────────────────────

COMPRESS_PRESETS = {
    "high":   dict(label="높은 화질", dpi_threshold=250, dpi_target=200, quality=85),
    "medium": dict(label="보통",      dpi_threshold=180, dpi_target=150, quality=70),
    "low":    dict(label="작은 용량", dpi_threshold=120, dpi_target=96,  quality=50),
}


def compress_pdf(src, preset: str = "medium", out_dir=None,
                 progress: Progress = None) -> list[Path]:
    cfg = COMPRESS_PRESETS[preset]
    _p(progress, 0, 3, "이미지 다시 압축하는 중")
    doc = _open(src)
    try:
        doc.rewrite_images(dpi_threshold=cfg["dpi_threshold"], dpi_target=cfg["dpi_target"],
                           quality=cfg["quality"], lossy=True, lossless=True, bitonal=False,
                           color=True, gray=True, set_to_gray=False)
    except Exception:
        pass  # 이미지가 없거나 지원하지 않는 형식이면 구조 정리만 한다
    _p(progress, 1, 3, "글꼴·구조 정리 중")
    try:
        doc.subset_fonts()
    except Exception:
        pass
    d = out_dir_for(src, out_dir)
    path = unique_path(d / f"{Path(src).stem}_압축({cfg['label']}).pdf")
    _p(progress, 2, 3, "저장 중")
    doc.save(str(path), garbage=4, deflate=True, deflate_images=True, deflate_fonts=True,
             clean=True, use_objstms=1)
    doc.close()
    # 원본보다 커졌으면 원본을 그대로 복사해 둔다(이미 최적화된 파일)
    if path.stat().st_size >= Path(src).stat().st_size:
        path.write_bytes(Path(src).read_bytes())
    _p(progress, 3, 3, "완료")
    return [path]


# ──────────────────────────────── 6. 회전·대칭 ────────────────────────────────

def _flip_page(doc: fitz.Document, page: fitz.Page, horizontal: bool) -> None:
    mb = page.mediabox
    if horizontal:
        m = f"-1 0 0 1 {mb.x0 + mb.x1:g} 0 cm"
    else:
        m = f"1 0 0 -1 0 {mb.y0 + mb.y1:g} cm"
    # PyMuPDF 좌표(y 아래로)와 PDF 좌표(y 위로)는 대칭축만 같으면 결과가 같다
    page.wrap_contents()
    contents = page.get_contents()
    pre = doc.get_new_xref()
    doc.update_object(pre, "<<>>")
    doc.update_stream(pre, f"q {m}\n".encode())
    post = doc.get_new_xref()
    doc.update_object(post, "<<>>")
    doc.update_stream(post, b"\nQ\n")
    arr = " ".join(f"{x} 0 R" for x in [pre, *contents, post])
    doc.xref_set_key(page.xref, "Contents", f"[{arr}]")


def rotate_flip_pdf(src, rotate: int = 0, flip: str = "", pages: str = "",
                    out_dir=None, progress: Progress = None) -> list[Path]:
    """rotate: 0/90/180/270(시계 방향), flip: ''/'h'(좌우)/'v'(상하)."""
    if not rotate and not flip:
        raise ValueError("회전 각도나 반전 방향을 골라 주세요.")
    doc = _open(src)
    sel = parse_pages(pages, doc.page_count)
    for i, pno in enumerate(sel):
        _p(progress, i, len(sel), f"{pno + 1}쪽 처리 중")
        page = doc[pno]
        if flip:
            # 화면에서 본 '좌우'가 회전된 쪽에서는 축이 바뀐다
            horizontal = (flip == "h") ^ (page.rotation in (90, 270))
            _flip_page(doc, page, horizontal)
        if rotate:
            page.set_rotation((page.rotation + rotate) % 360)
    d = out_dir_for(src, out_dir)
    tag = "_".join(x for x in [f"회전{rotate}" if rotate else "",
                               {"h": "좌우반전", "v": "상하반전"}.get(flip, "")] if x)
    path = unique_path(d / f"{Path(src).stem}_{tag}.pdf")
    _save(doc, path)
    doc.close()
    _p(progress, 1, 1, "완료")
    return [path]


# ──────────────────────────────── 7. PDF → 이미지 ────────────────────────────────

def pdf_to_images(src, fmt: str = "png", dpi: int = 150, pages: str = "",
                  out_dir=None, jpg_quality: int = 90, subfolder: bool = True,
                  progress: Progress = None) -> list[Path]:
    fmt = fmt.lower()
    doc = _open(src)
    sel = parse_pages(pages, doc.page_count)
    d = out_dir_for(src, out_dir)
    stem = Path(src).stem
    if subfolder and len(sel) > 1:
        d = unique_path(d / stem)
        d.mkdir(parents=True, exist_ok=True)
    width = len(str(doc.page_count))
    outs = []
    for i, pno in enumerate(sel):
        _p(progress, i, len(sel), f"{pno + 1}쪽 그리는 중")
        pix = doc[pno].get_pixmap(dpi=dpi, alpha=False)
        path = unique_path(d / f"{stem}_{pno + 1:0{width}d}.{fmt}")
        if fmt == "png":
            pix.save(str(path))
        else:
            pix.save(str(path), output="jpg", jpg_quality=jpg_quality)
        outs.append(path)
    doc.close()
    _p(progress, len(sel), len(sel), "완료")
    return outs


# ──────────────────────────────── 8. 이미지 → PDF ────────────────────────────────

PAGE_SIZES = {"A4": fitz.paper_rect("a4"), "B5": fitz.paper_rect("b5"),
              "Letter": fitz.paper_rect("letter")}


def images_to_pdf(images: Sequence, out_path, page_size: str = "A4", margin_mm: float = 10,
                  progress: Progress = None) -> list[Path]:
    """page_size='image'이면 이미지 크기 그대로, 아니면 용지에 맞춰(가로·세로 자동) 가운데 배치."""
    if not images:
        raise ValueError("이미지를 넣어 주세요.")
    new = fitz.open()
    margin = margin_mm * 72 / 25.4
    for i, img_path in enumerate(images):
        _p(progress, i, len(images), f"{Path(img_path).name} 넣는 중")
        with Image.open(img_path) as im:
            im = ImageOps.exif_transpose(im)
            dpi = im.info.get("dpi", (96, 96))[0] or 96
            if im.mode in ("RGBA", "LA", "P"):
                im = im.convert("RGBA")
                bg = Image.new("RGB", im.size, "white")
                bg.paste(im, mask=im.split()[-1])
                im = bg
            elif im.mode not in ("RGB", "L"):
                im = im.convert("RGB")
            buf = io.BytesIO()
            if (img_path.lower().endswith((".jpg", ".jpeg"))):
                im.save(buf, "JPEG", quality=92)
            else:
                im.save(buf, "PNG")
            w, h = im.size
        if page_size == "image":
            rect = fitz.Rect(0, 0, w * 72 / dpi, h * 72 / dpi)
            page = new.new_page(width=rect.width, height=rect.height)
            page.insert_image(rect, stream=buf.getvalue())
        else:
            paper = PAGE_SIZES[page_size]
            pw, ph = (paper.height, paper.width) if w > h else (paper.width, paper.height)
            page = new.new_page(width=pw, height=ph)
            box = fitz.Rect(margin, margin, pw - margin, ph - margin)
            page.insert_image(box, stream=buf.getvalue(), keep_proportion=True)
    path = unique_path(Path(out_path))
    path.parent.mkdir(parents=True, exist_ok=True)
    _save(new, path)
    new.close()
    _p(progress, 1, 1, "완료")
    return [path]


# ──────────────────────────────── 미리보기 ────────────────────────────────

def page_count(src) -> int:
    with fitz.open(str(src)) as doc:
        return doc.page_count


def render_page_png(src, pno: int, max_w: int, max_h: int) -> tuple[bytes, int, int]:
    with fitz.open(str(src)) as doc:
        page = doc[pno]
        zoom = min(max_w / page.rect.width, max_h / page.rect.height)
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
        return pix.tobytes("png"), pix.width, pix.height
