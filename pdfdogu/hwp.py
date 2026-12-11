"""한글(HWP·HWPX) 변환 — PC에 설치된 한컴오피스 한글을 자동화로 불러 PDF로 저장한다.

이미지 변환은 한글로 PDF를 만든 뒤 PDF → 이미지로 그린다(원본과 같은 모양 유지).
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path
from typing import Sequence

from . import core

REG_PATH = r"Software\HNC\HwpAutomation\Modules"
MODULE_NAME = "FilePathCheckerModule"


def _security_dll() -> Path | None:
    """설치 폴더에 함께 들어 있는 한컴 공식 보안모듈 DLL 위치."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    for cand in (base / "hwp_security" / "FilePathCheckerModuleExample.dll",
                 Path(sys.executable).parent / "hwp_security" / "FilePathCheckerModuleExample.dll"):
        if cand.exists():
            return cand
    return None


def _register_security_module() -> None:
    """한글이 '파일 접근 허용' 창을 띄우지 않도록 보안모듈을 사용자 레지스트리에 등록."""
    dll = _security_dll()
    if not dll:
        return
    try:
        import winreg
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, REG_PATH) as key:
            winreg.SetValueEx(key, MODULE_NAME, 0, winreg.REG_SZ, str(dll))
    except OSError:
        pass


def hwp_available() -> tuple[bool, str]:
    """이 PC에 한글이 설치돼 있는지(자동화 개체 등록 여부) 확인."""
    if os.name != "nt":
        return False, "한글 변환은 Windows에서만 쓸 수 있어요."
    try:
        import winreg
        winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r"HWPFrame.HwpObject").Close()
        return True, ""
    except OSError:
        return False, "이 PC에서 한컴오피스 한글을 찾지 못했어요. 한글이 설치된 PC에서 사용해 주세요."


class HwpSession:
    """한글을 화면에 띄우지 않고 한 번 실행해 여러 파일을 차례로 변환한다."""

    def __enter__(self):
        import pythoncom
        import win32com.client as win32
        pythoncom.CoInitialize()
        _register_security_module()
        try:
            self.hwp = win32.Dispatch("HWPFrame.HwpObject")
        except Exception as e:
            raise RuntimeError("한글 프로그램을 실행하지 못했어요. 한글이 설치돼 있는지 확인해 주세요.") from e
        try:
            self.hwp.RegisterModule("FilePathCheckDLL", MODULE_NAME)
        except Exception:
            pass
        try:
            self.hwp.XHwpWindows.Item(0).Visible = False
        except Exception:
            pass
        try:
            # 메시지 창은 자동으로 '확인/예' 처리
            self.hwp.SetMessageBoxMode(0x00020021)
        except Exception:
            pass
        return self

    def to_pdf(self, src: Path, out: Path) -> None:
        fmt = "HWPX" if src.suffix.lower() == ".hwpx" else "HWP"
        ok = self.hwp.Open(str(src), fmt, "forceopen:true;suspendpassword:true;versionwarning:false")
        if not ok:
            raise RuntimeError(f"한글에서 파일을 열지 못했어요: {src.name}")
        try:
            ok = self.hwp.SaveAs(str(out), "PDF", "")
            if not ok or not out.exists():
                raise RuntimeError(f"PDF로 저장하지 못했어요: {src.name}")
        finally:
            try:
                self.hwp.Clear(1)  # 저장하지 않고 문서 닫기
            except Exception:
                pass

    def __exit__(self, *exc):
        try:
            self.hwp.Quit()
        except Exception:
            pass
        import pythoncom
        pythoncom.CoUninitialize()
        return False


def hwp_to_pdf(srcs: Sequence, out_dir=None, progress: core.Progress = None) -> list[Path]:
    ok, msg = hwp_available()
    if not ok:
        raise RuntimeError(msg)
    outs: list[Path] = []
    errors: list[str] = []
    with HwpSession() as s:
        for i, src in enumerate(srcs):
            src = Path(src)
            core._p(progress, i, len(srcs), f"{src.name} 변환 중")
            d = core.out_dir_for(src, out_dir)
            out = core.unique_path(d / f"{src.stem}.pdf")
            try:
                s.to_pdf(src, out)
                outs.append(out)
            except Exception as e:  # 한 파일이 실패해도 나머지는 계속
                errors.append(f"{src.name}: {e}")
    core._p(progress, len(srcs), len(srcs), "완료")
    if errors and not outs:
        raise RuntimeError("\n".join(errors))
    return core.Result(outs, errors)


def hwp_to_images(srcs: Sequence, fmt: str = "png", dpi: int = 150, out_dir=None,
                  progress: core.Progress = None) -> list[Path]:
    ok, msg = hwp_available()
    if not ok:
        raise RuntimeError(msg)
    outs: list[Path] = []
    errors: list[str] = []
    tmp = Path(tempfile.mkdtemp(prefix="pdfdogu_"))
    with HwpSession() as s:
        for i, src in enumerate(srcs):
            src = Path(src)
            core._p(progress, i, len(srcs), f"{src.name} 변환 중")
            pdf = tmp / f"{src.stem}.pdf"
            try:
                s.to_pdf(src, pdf)
                d = core.out_dir_for(src, out_dir)
                outs += core.pdf_to_images(pdf, fmt=fmt, dpi=dpi, out_dir=d)
            except Exception as e:
                errors.append(f"{src.name}: {e}")
            finally:
                try:
                    pdf.unlink()
                except OSError:
                    pass
    core._p(progress, len(srcs), len(srcs), "완료")
    if errors and not outs:
        raise RuntimeError("\n".join(errors))
    return core.Result(outs, errors)
