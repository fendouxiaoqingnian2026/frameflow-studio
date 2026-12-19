"""中文字幕：断句、时间轴、SRT / ASS 输出（零依赖）."""
from __future__ import annotations

import re
from typing import Sequence

from .models import Cue, Shot

_SENTENCE_END = "。！？!?…；;"
_SOFT_BREAK = "，,、：:— "
_DROP = "\"'“”‘’()（）【】[]"


def split_cjk(text: str, max_chars: int = 18) -> list[str]:
    """中文断句：先按句末标点，再按逗号类，最后硬切。避免单字成行。"""
    text = (text or "").strip()
    if not text:
        return []

    # 1) 先切成句子，保留标点
    sentences = re.findall(rf"[^{_SENTENCE_END}]+[{_SENTENCE_END}]?", text)
    lines: list[str] = []
    for sent in sentences:
        sent = sent.strip()
        if not sent:
            continue
        if len(sent) <= max_chars:
            lines.append(sent)
            continue
        # 2) 长句按逗号类再切
        buf = ""
        for chunk in re.findall(rf"[^{_SOFT_BREAK}]+[{_SOFT_BREAK}]?", sent):
            chunk = chunk.strip()
            if not chunk:
                continue
            if len(buf) + len(chunk) <= max_chars:
                buf += chunk
            else:
                if buf:
                    lines.append(buf)
                buf = chunk
        if buf:
            lines.append(buf)

    # 3) 仍然超长的段落硬切
    out: list[str] = []
    for line in lines:
        line = line.strip().strip(_DROP).rstrip("· 　")
        while len(line) > max_chars:
            out.append(line[:max_chars])
            line = line[max_chars:]
        if line:
            out.append(line)
    return [line for line in out if line.strip()]


def build_cues(
    shots: Sequence[Shot],
    max_chars: int = 18,
    lead_in: float = 0.12,
    lead_out: float = 0.12,
    max_cps: float = 9.0,
) -> list[Cue]:
    """按镜头切分字幕；一行一条 Cue，行时长按字数比例分配。"""
    cues: list[Cue] = []
    idx = 1
    for shot in shots:
        text = (shot.subtitle or shot.vo or "").strip()
        if not text:
            continue
        lines = split_cjk(text, max_chars=max_chars)
        if not lines:
            continue
        start = round(shot.start + lead_in, 3)
        end = round(max(start + 0.4, shot.end - lead_out), 3)
        span = end - start
        chars = [max(1, len(line)) for line in lines]
        total_chars = sum(chars)
        # 每行至少 0.35s，最长不超过 max_cps 限制
        cursor = start
        for i, (line, n) in enumerate(zip(lines, chars)):
            dur = span * n / total_chars
            if i < len(lines) - 1:
                dur = max(0.35, min(dur, n / max_cps if max_cps else dur))
            else:
                dur = max(0.4, end - cursor)
            line_end = round(min(end, cursor + dur), 3)
            cues.append(Cue(index=idx, start=round(cursor, 3), end=max(line_end, round(cursor + 0.3, 3)), text=line))
            idx += 1
            cursor = line_end
    return cues


def format_srt_time(seconds: float) -> str:
    seconds = max(0.0, seconds)
    ms = int(round(seconds * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def format_ass_time(seconds: float) -> str:
    seconds = max(0.0, seconds)
    cs = int(round(seconds * 100))
    h, cs = divmod(cs, 360_000)
    m, cs = divmod(cs, 6_000)
    s, cs = divmod(cs, 100)
    return f"{h:d}:{m:02d}:{s:02d}.{cs:02d}"


def to_srt(cues: Sequence[Cue]) -> str:
    blocks = []
    for i, cue in enumerate(cues, start=1):
        blocks.append(
            f"{i}\n{format_srt_time(cue.start)} --> {format_srt_time(cue.end)}\n{cue.text}\n"
        )
    return "\n".join(blocks)


DEFAULT_ASS_STYLE = {
    "font": "Microsoft YaHei",
    "size": 42,
    "primary": "&H00FFFFFF",
    "outline": "&H00202020",
    "back": "&H80000000",
    "bold": 0,
    "outline_width": 2,
    "shadow": 0,
    "margin_v": 86,
}


def to_ass(cues: Sequence[Cue], play_res: tuple[int, int] = (1920, 1080), style: dict | None = None) -> str:
    st = {**DEFAULT_ASS_STYLE, **(style or {})}
    w, h = play_res
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 2
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{st['font']},{st['size']},{st['primary']},&H000000FF,{st['outline']},{st['back']},{st['bold']},0,0,0,100,100,0,0,1,{st['outline_width']},{st['shadow']},2,64,64,{st['margin_v']},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = []
    for cue in cues:
        text = cue.text.replace("\n", "\\N")
        lines.append(
            f"Dialogue: 0,{format_ass_time(cue.start)},{format_ass_time(cue.end)},Default,,0,0,0,,{text}"
        )
    return header + "\n".join(lines) + "\n"
