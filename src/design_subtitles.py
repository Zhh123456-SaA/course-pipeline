"""Read SRT and WebVTT cues without inferring missing times or words."""
from __future__ import annotations

import html
import re

_TIME = r"(?:(\d{1,5}):)?([0-5]\d):([0-5]\d)[.,](\d{3})"
_TIMING = re.compile(rf"{_TIME}[ \t]*-->[ \t]*{_TIME}(?:[ \t]+.*)?")
_TAG = re.compile(r"</?(?:c|i|b|u|v|ruby|rt|lang|em|strong)(?=[.\s/>])[^<>]*>"
                  r"|<\d{1,5}:\d{2}(?::\d{2})?[.,]\d{3}>", re.I)


def _seconds(hours, minutes, seconds, millis):
    return int(hours or 0) * 3600 + int(minutes) * 60 + int(seconds) + int(millis) / 1000


def parse_cues(text: str) -> list[dict]:
    normalized = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    cues = []
    for block in re.split(r"\n[ \t]*\n", normalized):
        lines = block.strip().splitlines()
        if not lines or lines[0].split()[0] in {"WEBVTT", "NOTE", "STYLE", "REGION"}:
            continue
        index = 0 if "-->" in lines[0] else 1
        if len(lines) <= index:
            continue
        timing = _TIMING.fullmatch(lines[index].strip())
        if not timing:
            continue
        start = _seconds(*timing.groups()[:4])
        end = _seconds(*timing.groups()[4:])
        body = html.unescape(_TAG.sub("", " ".join(lines[index + 1:])))
        body = " ".join(body.split())
        if end > start and body:
            cues.append({"start": start, "end": end, "text": body})
    if not cues:
        raise ValueError("未找到有效的字幕片段，请检查 SRT 或 VTT 的时间码")
    return cues
