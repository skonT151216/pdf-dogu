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


def run(out_file: str) -> int:
    lines: list[str] = []
    ok = True
    tmp = Path(tempfile.mkdtemp(prefix="skonpdf_selftest_"))
    try:
        from . import ocr, pastetext
        from PySide6.QtPrintSupport import QPrinter  # PDF 보기의 인쇄 기능이 묶였는지
        lines.append(f"print support: {QPrinter.__name__}")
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
