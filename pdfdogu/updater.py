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
    notes, versions = _notes_since(__version__, data)
    return {"version": latest.lstrip("v"), "notes": notes, "versions": versions,
            "url": asset["browser_download_url"], "size": asset.get("size", 0),
            "page": data.get("html_url", "")}


OWN_END = "<!-- skonpdf:own-end -->"  # 이 줄 뒤는 예전 프로그램용으로 덧붙인 지난 버전 안내


def _own_notes(body: str) -> str:
    """릴리스 글에서 그 버전 자신의 바뀐 점만 꺼내, 한 줄씩 읽히게 다듬는다."""
    body = (body or "").split(OWN_END, 1)[0].strip()
    out = []
    for line in body.splitlines():
        t = line.strip()
        if not t:
            out.append("")
        elif re.match(r"^([-*+]\s|#|\d+[.)]\s|>|\|)", t) or line.startswith((" ", "\t")):
            out.append(line.rstrip())
        elif t.startswith("**") and t.endswith("**"):
            out.append("")
            out.append(t)
            out.append("")
        else:
            out.append("- " + t)  # 그냥 쓴 줄은 한 줄씩 보이도록 목록으로
    return "\n".join(out).strip()


def _notes_since(current: str, latest: dict) -> tuple[str, list[str]]:
    """지금 버전 다음부터 최신 버전까지, 건너뛰는 버전의 바뀐 점을 모두 모은다(새 버전부터)."""
    rels = [latest]
    try:
        req = urllib.request.Request(API.rsplit("/", 1)[0] + "?per_page=100", headers=UA)
        with urllib.request.urlopen(req, timeout=8, context=_ctx()) as r:
            rels = json.load(r) or [latest]
    except Exception:
        pass  # 목록을 못 받으면 최신 버전 안내만 보여 준다
    cur, top = _ver(current), _ver(latest.get("tag_name", ""))
    picked = {}
    for rel in rels:
        if rel.get("draft") or rel.get("prerelease"):
            continue
        v = _ver(rel.get("tag_name", ""))
        if cur < v <= top and v not in picked:
            picked[v] = rel
    if top not in picked:
        picked[top] = latest
    order = sorted(picked, reverse=True)
    versions = [".".join(map(str, v)) for v in order]
    if len(order) == 1:
        return _own_notes(latest.get("body", "")), versions
    parts = []
    for v, name in zip(order, versions):
        parts.append(f"### {name}\n\n" + (_own_notes(picked[v].get("body", "")) or "- 개선 사항이 반영됐어요."))
    return "\n\n".join(parts), versions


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
