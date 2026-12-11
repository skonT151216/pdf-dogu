"""자동 업데이트 — GitHub 릴리스에서 새 버전을 확인하고 설치 파일을 내려받아 실행한다."""
from __future__ import annotations

import json
import os
import re
import ssl
import subprocess
import tempfile
import urllib.request
from pathlib import Path
from typing import Callable

from . import __version__

REPO = "skonT151216/pdf-dogu"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
UA = {"User-Agent": f"SkonPDF/{__version__}", "Accept": "application/vnd.github+json"}


def _ver(s: str) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", s)[:3]) or (0,)


def _ctx() -> ssl.SSLContext:
    # Windows 인증서 저장소를 쓴다(학교 보안 프록시 인증서도 포함)
    return ssl.create_default_context()


def check() -> dict | None:
    """새 버전이 있으면 {'version','notes','url','size','page'}를, 없으면 None을 돌려준다."""
    req = urllib.request.Request(API, headers=UA)
    with urllib.request.urlopen(req, timeout=8, context=_ctx()) as r:
        data = json.load(r)
    latest = data.get("tag_name", "")
    if _ver(latest) <= _ver(__version__):
        return None
    asset = next((a for a in data.get("assets", [])
                  if a["name"].lower().endswith(".exe") and "setup" in a["name"].lower()), None)
    if not asset:
        return None
    return {"version": latest.lstrip("v"), "notes": (data.get("body") or "").strip(),
            "url": asset["browser_download_url"], "size": asset.get("size", 0),
            "page": data.get("html_url", "")}


def download(info: dict, progress: Callable[[int, int], None] | None = None,
             cancelled: Callable[[], bool] = lambda: False) -> Path:
    dest = Path(tempfile.gettempdir()) / f"SkonPDF_Setup_{info['version']}.exe"
    part = dest.with_suffix(".part")
    req = urllib.request.Request(info["url"], headers={"User-Agent": UA["User-Agent"]})
    with urllib.request.urlopen(req, timeout=30, context=_ctx()) as r, open(part, "wb") as f:
        total = int(r.headers.get("Content-Length") or info.get("size") or 0)
        done = 0
        while True:
            if cancelled():
                raise InterruptedError("취소했어요.")
            chunk = r.read(256 * 1024)
            if not chunk:
                break
            f.write(chunk)
            done += len(chunk)
            if progress:
                progress(done, total)
    if total and part.stat().st_size != total:
        raise IOError("내려받은 파일이 완전하지 않아요. 다시 시도해 주세요.")
    if dest.exists():
        dest.unlink()
    part.rename(dest)
    return dest


def run_installer(path: Path) -> None:
    """설치 파일을 조용히 실행한다. 설치가 끝나면 설치 프로그램이 SkonPDF를 다시 띄운다."""
    args = [str(path), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS"]
    flags = 0
    if os.name == "nt":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    subprocess.Popen(args, close_fds=True, creationflags=flags)
