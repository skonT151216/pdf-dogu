"""빌드 확인용 자체 시험(사용자 화면에는 나오지 않음).

  SkonPDF.exe --selftest 결과.txt

설치 파일을 만들 때 묶인 프로그램이 글자 인식(Windows OCR)과 HWPX 저장을 실제로 할 수 있는지
확인한다. 결과는 파일로 남긴다(창 프로그램이라 콘솔 출력이 없음).
"""
from __future__ import annotations

import os
import sys
import tempfile
import threading
import traceback
from pathlib import Path


def _make_scan(path: Path) -> None:
    import pymupdf as fitz
    from PIL import Image, ImageDraw, ImageFont
    im = Image.new("RGB", (2480, 1200), "white")
    d = ImageDraw.Draw(im)
    win = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    ko = next((str(p) for p in [win / "malgun.ttf", win / "gulim.ttc"] if p.exists()), None)
    en = str(win / "arial.ttf") if (win / "arial.ttf").exists() else ko
    f_en = ImageFont.truetype(en, 90) if en else ImageFont.load_default()
    d.text((120, 150), "Hello SkonPDF 2026 OCR test", fill="black", font=f_en)
    if ko:
        d.text((120, 450), "안녕하세요 선생님 글자 인식 시험입니다", fill="black", font=ImageFont.truetype(ko, 90))
    doc = fitz.open()
    page = doc.new_page(width=595, height=288)
    import io
    buf = io.BytesIO()
    im.save(buf, "PNG")
    page.insert_image(page.rect, stream=buf.getvalue())
    doc.save(str(path))


def _check_annotate(tmp: Path, annotate) -> str:
    """형광펜·메모(한글)·도장 그림이 설치본에서도 들어가고 그려지는지."""
    import html
    import pymupdf as fitz
    from PIL import Image, ImageDraw
    png = tmp / "stamp.png"
    im = Image.new("RGBA", (200, 200), (0, 0, 0, 0))
    ImageDraw.Draw(im).ellipse((10, 10, 190, 190), outline=(220, 30, 30, 255), width=14)
    im.save(png)
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 100), "highlight me", fontsize=14)
    page.add_highlight_annot(page.search_for("highlight")).update()
    body = f'<p style="margin:0">{html.escape("한글 메모 확인")}</p>'
    page.add_freetext_annot(fitz.Rect(72, 150, 300, 190), body, richtext=True, fill_color=annotate.MEMO_FILL,
                            style="margin:0;padding:3px 4px;font-size:11pt;").update()
    page.add_stamp_annot(fitz.Rect(72, 220, 132, 280), stamp=str(png)).update()
    out = tmp / "annot.pdf"
    doc.save(str(out))
    with fitz.open(str(out)) as d:
        kinds = [a.type[1] for a in d[0].annots()]
        pix = d[0].get_pixmap(dpi=40)
    if kinds != ["Highlight", "FreeText", "Stamp"]:
        raise RuntimeError(f"annotations: {kinds}")
    return f"{kinds} {pix.width}x{pix.height}"


def run(out_file: str) -> int:
    lines: list[str] = []
    ok = True
    tmp = Path(tempfile.mkdtemp(prefix="skonpdf_selftest_"))
    try:
        from . import annotate, ocr, pastetext, updater
        from PySide6.QtPrintSupport import QPrinter  # PDF 보기의 인쇄 기능이 묶였는지
        from . import single
        from PySide6.QtNetwork import QLocalServer  # 한 번만 켜지기 기능이 묶였는지
        lines.append(f"single: {single.SERVER} ({QLocalServer.__name__})")
        lines.append(f"print support: {QPrinter.__name__}, updater: {updater.__name__}")
        lines.append("annotate: " + _check_annotate(tmp, annotate))
        lines.append(f"languages: {ocr.available_languages()}")
        lines.append(f"korean: {ocr.check_korean()}")
        scan = tmp / "scan.pdf"
        _make_scan(scan)
        result: dict = {}

        def work():  # 프로그램처럼 작업 스레드에서 돌린다
            try:
                lang = "ko-KR" if ocr.check_korean()[0] else "en-US"
                rec = ocr.Recognizer(lang)
                result["lang"] = lang
                result["out"] = ocr.ocr_pdf(scan, out_dir=tmp, recognizer=rec)[0]
            except Exception:
                result["err"] = traceback.format_exc()

        t = threading.Thread(target=work)
        t.start()
        t.join(180)
        if "err" in result or "out" not in result:
            ok = False
            lines.append("ocr: FAIL\n" + result.get("err", "timeout"))
        else:
            import pymupdf as fitz
            with fitz.open(str(result["out"])) as d:
                text = d[0].get_text().strip()
            lines.append(f"ocr({result['lang']}): {text!r}")
            if "SkonPDF" not in text.replace(" ", ""):
                ok = False
                lines.append("ocr: english text not found")
            blocks = pastetext.extract_blocks(result["out"])
            hw = pastetext.save_hwpx(blocks, tmp / "t.hwpx")
            lines.append(f"hwpx: {hw.stat().st_size} bytes, paste text: {pastetext.to_text(blocks)!r}")
    except Exception:
        ok = False
        lines.append("FAIL\n" + traceback.format_exc())
    lines.append("RESULT: " + ("OK" if ok else "FAIL"))
    Path(out_file).write_text("\n".join(lines), encoding="utf-8")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(run(sys.argv[1] if len(sys.argv) > 1 else "selftest.txt"))
