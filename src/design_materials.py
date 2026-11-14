"""Local, content-addressed inputs for an Astra course-design brief."""
from __future__ import annotations

from contextlib import closing
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import threading
from urllib.parse import urlsplit

from design_subtitles import parse_cues
from ledger import dumps
from selfstudy import component, contained

BOOK = {".pdf", ".md", ".txt"}
CAPTIONS = {".srt", ".vtt"}
VIDEO = {".mp4", ".m4v", ".webm", ".mkv", ".mov", ".avi"}
LIMIT = {"book": 512 << 20, "text": 8 << 20, "video": 8 << 30}
MAX_ITEMS = 240
LOCK = threading.RLock()
PDF_LOCK = threading.Lock()  # PDFium does not support concurrent calls from multiple threads.
FFBIN = Path(__file__).resolve().parents[2] / ".course-tools" / "bin"


def web_url(value):
    if not isinstance(value, str) or len(value) > 4096 or re.search(r"[\s\\\x00-\x1f]", value):
        raise ValueError("请填写完整的 http 或 https 网址")
    parsed = urlsplit(value)
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("请填写完整的 http 或 https 网址")
    return value


def _root(lib):
    return contained(Path(lib), "课程包", ".materials")


def _entry(lib, mid):
    if not isinstance(mid, str) or not re.fullmatch("[a-f0-9]{64}", mid):
        raise ValueError("材料编号无效，请重新选择材料")
    return contained(_root(lib), mid)


def record(lib, mid):
    path = _entry(lib, mid) / "index.json"
    if not path.is_file():
        raise ValueError("材料已移走或不在这个学习库，请重新导入")
    return json.loads(path.read_text("utf-8"))


def original(lib, mid):
    row = record(lib, mid)
    if row["kind"] == "url":
        raise ValueError("该材料是外部链接")
    path = contained(_entry(lib, mid), "original" + Path(row["name"]).suffix.lower())
    if not path.is_file():
        raise ValueError("材料原件缺失，请重新导入")
    return path


def _summary(row):
    return {k: row[k] for k in ("id", "kind", "name", "detail")}


def _publish(staged, dest, row):
    (staged / "index.json").write_text(dumps(row), "utf-8", newline="\n")
    try:
        staged.rename(dest)
    except FileExistsError:
        return _summary(json.loads((dest / "index.json").read_text("utf-8")))
    return _summary(row)


def add_link(lib, url):
    url = web_url(url.strip() if isinstance(url, str) else url)
    mid = hashlib.sha256(("url\0" + url).encode()).hexdigest()
    row = {"id": mid, "kind": "url", "name": url, "url": url,
           "detail": "公开链接 · 内容及分集待 Astra 联网核对", "entries": [], "frames": []}
    dest = _entry(lib, mid)
    with LOCK:
        if dest.exists():
            return _summary(record(lib, mid))
        dest.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
            return _publish(Path(tmp), dest, row)


def _sample(items, count):
    if len(items) <= count:
        return list(items)
    if count == 1:
        return [items[0]]
    return [items[round(i * (len(items) - 1) / (count - 1))] for i in range(count)]


def _pdf(path):
    import pypdfium2 as pdfium
    entries, frames, toc, readable = [], [], [], 0
    with PDF_LOCK, pdfium.PdfDocument(path) as doc:
        pages = len(doc)
        if not pages:
            raise ValueError("PDF 没有页面")
        for bookmark in doc.get_toc():
            dest = bookmark.get_dest()
            if dest and dest.get_index() is not None:
                toc.append({"page": dest.get_index() + 1, "title": bookmark.get_title()[:180]})
        preview_pages = set(_sample(range(pages), 4))
        for i in range(pages):
            with closing(doc[i]) as pg:
                with closing(pg.get_textpage()) as tp:
                    text = " ".join(tp.get_text_range(0, min(450, tp.count_chars())).split())
                if text:
                    readable += 1
                    entries.append({"page": i + 1, "text": text})
                if i in preview_pages:
                    filename = f"page-{i + 1}.jpg"
                    scale = min(1.5, 940 / max(1, pg.get_width(), pg.get_height()))
                    with closing(pg.render(scale=scale)) as bitmap:
                        bitmap.to_pil().convert("RGB").save(path.parent / filename, quality=83)
                    frames.append({"page": i + 1, "file": filename})
    return dict(pages=pages, toc=toc, entries=entries, frames=frames,
                detail=f"PDF {pages} 页 · {readable} 页有文字 · {len(frames)} 张抽样页图"
                       + (" · 扫描页须按原图核对" if readable < pages else ""))


def _text(path, kind):
    raw = path.read_bytes()
    try:
        encoding = "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
        text = raw.decode(encoding)
    except UnicodeError:
        try:
            text = raw.decode("gb18030")
        except UnicodeError:
            raise ValueError("请将文本或字幕保存为 UTF-8 后重试") from None
    if "\0" in text or not text.strip():
        raise ValueError("文本为空或无法识别其编码")
    if kind == "captions":
        entries = parse_cues(text)
        return dict(entries=entries, frames=[], detail=f"{len(entries)} 条带时间码字幕")
    entries = [{"line": i, "text": line.strip()[:450]}
               for i, line in enumerate(text.splitlines(), 1) if line.strip()]
    return dict(entries=entries, frames=[], detail=f"文本教材 · {len(entries)} 行有内容")


def _binary(name):
    local = FFBIN / (name + ".exe")
    return str(local) if local.is_file() else shutil.which(name)


def _media_command(tool, args, timeout):
    return subprocess.run([tool, "-v", "error", "-protocol_whitelist", "file,pipe", *args],
                          capture_output=True, timeout=timeout,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def _video(path):
    probe = _binary("ffprobe")
    result = {"entries": [], "frames": [], "detail": "视频已收录 · 时长和内容待核对"}
    if not probe:
        return result
    info = _media_command(probe, ["-select_streams", "v:0", "-show_entries",
                          "stream=codec_type:format=duration", "-of", "json", str(path)], 45)
    if info.returncode or not json.loads(info.stdout).get("streams"):
        raise ValueError("没有识别到视频画面，请检查文件是否完整")
    try:
        duration = float(json.loads(info.stdout)["format"]["duration"])
    except (KeyError, ValueError, TypeError):
        return result
    if not math.isfinite(duration) or duration <= 0:
        return result
    result["duration"] = duration
    ffmpeg = _binary("ffmpeg")
    if ffmpeg:
        for at in sorted({0.0, round(duration * .4, 3), round(duration * .8, 3)}):
            filename = f"frame-{len(result['frames']) + 1}.jpg"
            frame = _media_command(ffmpeg, ["-ss", str(at), "-i", str(path), "-map", "0:v:0",
                                   "-frames:v", "1", "-vf", "scale=640:360:force_original_aspect_ratio=decrease",
                                   "-y", str(path.parent / filename)], 35)
            if frame.returncode == 0 and (path.parent / filename).is_file():
                result["frames"].append({"start": at, "file": filename})
    result["detail"] = f"视频 {duration:g} 秒 · {len(result['frames'])} 张抽样画面 · 口述内容可配同名字幕"
    return result


def upload(lib, name, stream, length):
    name = component(name)
    ext = Path(name).suffix.lower()
    if ext not in BOOK | CAPTIONS | VIDEO:
        raise ValueError("请选择 PDF、Markdown、TXT、视频或 SRT/VTT 字幕")
    kind = "video" if ext in VIDEO else "captions" if ext in CAPTIONS else "book"
    limit = LIMIT["video" if kind == "video" else "book" if ext == ".pdf" else "text"]
    if not 0 < length <= limit:
        raise ValueError(f"文件为空或超过 {limit >> 20} MB")
    root = _root(lib)
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="incoming-", dir=root) as tmp:
        staged = Path(tmp)
        path = staged / ("original" + ext)
        digest = hashlib.sha256(name.encode() + b"\0")
        left = length
        with path.open("wb") as out:
            while left:
                chunk = stream.read(min(1 << 20, left))
                if not chunk:
                    raise ValueError("上传不完整，请重新选择文件")
                digest.update(chunk)
                out.write(chunk)
                left -= len(chunk)
        mid = digest.hexdigest()
        dest = _entry(lib, mid)
        if dest.exists():
            return _summary(record(lib, mid))
        try:
            if ext == ".pdf":
                from pypdfium2 import PdfiumError
                try:
                    info = _pdf(path)
                except PdfiumError as exc:
                    raise ValueError("PDF 无法读取，请检查密码或文件是否完整") from exc
            elif kind == "video":
                info = _video(path)
            else:
                info = _text(path, kind)
        except subprocess.TimeoutExpired as exc:
            raise ValueError("读取视频超时，请检查文件是否完整或分段后导入") from exc
        with LOCK:
            if dest.exists():
                return _summary(record(lib, mid))
            return _publish(staged, dest, dict(info, id=mid, kind=kind, name=name))


def brief(lib, ids):
    if not isinstance(ids, list) or len(ids) > MAX_ITEMS:
        raise ValueError(f"一次最多选择 {MAX_ITEMS} 份材料")
    if not ids:
        return "按学习目标设计；本次没有导入主材料。"
    ordered = []
    for mid in ids:
        _entry(lib, mid)
        if mid not in ordered:
            ordered.append(mid)
    rows = [record(lib, mid) for mid in ordered]
    videos = {}
    for row in rows:
        if row["kind"] == "video":
            videos.setdefault(Path(row["name"]).stem.casefold(), []).append(row["id"])
    result = []
    for row in rows:
        mid = row["id"]
        entry = dict(_summary(row))
        if row["kind"] == "url":
            entry["url"] = row["url"]
        else:
            path = original(lib, mid)
            entry.update(original=str(path), index=str(path.parent / "index.json"))
            samples = _sample(row["entries"], max(1, min(12, 90 // len(rows))))
            entry["samples"] = [dict(s, text=s["text"][:260]) for s in samples]
            entry["toc"] = _sample(row.get("toc", []), max(1, min(24, 90 // len(rows))))
            entry["frames"] = row["frames"]
            if row["kind"] == "captions":
                matches = videos.get(Path(row["name"]).stem.casefold(), [])
                if len(matches) == 1:
                    entry["video_id"] = matches[0]
        result.append(entry)
    return json.dumps(result, ensure_ascii=False, indent=2)
