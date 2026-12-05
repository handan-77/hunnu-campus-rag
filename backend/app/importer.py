"""文本类导入文件解析与切片。

只处理 CSV / TXT / Markdown：PDF、DOCX 等二进制文件直接报「不支持」，
不假装解析成功。解析结果统一成 ``{speaker, time, text}`` 行，再按字数切片，
交给路由写进个人知识库（与校园 Chroma 库完全隔离）。
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
from dataclasses import dataclass, field
from pathlib import Path

MAX_BYTES = 50 * 1024 * 1024
MAX_ROWS = 200_000
CHUNK_MAX_CHARS = 320
CHUNK_MAX_ROWS = 8

SUPPORTED_SOURCE_TYPES = ("wechat", "qq", "markdown", "txt", "csv")
AUTO_SOURCE_TYPES = ("", "auto", "file")

TEXT_SUFFIXES = {".csv", ".txt", ".md", ".markdown", ".log"}
BINARY_SUFFIXES = {
    ".pdf",
    ".doc",
    ".docx",
    ".xls",
    ".xlsx",
    ".ppt",
    ".pptx",
    ".zip",
    ".rar",
    ".7z",
    ".png",
    ".jpg",
    ".jpeg",
}

SOURCE_LABELS = {
    "wechat": "微信聊天记录",
    "qq": "QQ 聊天记录",
    "markdown": "Markdown 笔记",
    "txt": "纯文本",
    "csv": "CSV 表格",
}

DATE_PATTERN = re.compile(
    r"(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})日?(?:[ T]+(\d{1,2}):(\d{2})(?::\d{2})?)?"
)
HEADER_TIME_FIRST = re.compile(
    r"^\s*(\d{4}[-/]\d{1,2}[-/]\d{1,2})[ T]+(\d{1,2}:\d{2}(?::\d{2})?)\s+(\S.*)$"
)
HEADER_SPEAKER_FIRST = re.compile(
    r"^\s*(\S.*?)\s+(\d{4}[-/]\d{1,2}[-/]\d{1,2})[ T]+(\d{1,2}:\d{2}(?::\d{2})?)\s*$"
)
COLON_LINE = re.compile(r"^\s*([^:：]{1,20})[:：]\s*(.+)$")
HEADING = re.compile(r"^(#{1,6})\s+(.*)$")

NOISE_MARKERS = (
    "消息记录",
    "消息分组",
    "消息对象",
    "导出时间",
    "不支持重新导入",
    "以下为",
    "===========",
    "-----------",
)

TIME_KEYS = ("时间", "time", "日期", "date", "createtime", "strtime", "发送时间")
SPEAKER_KEYS = (
    "发送者",
    "发送人",
    "昵称",
    "用户",
    "好友",
    "speaker",
    "sender",
    "from",
    "talker",
    "strtalker",
    "username",
    "nickname",
)
TEXT_KEYS = (
    "内容",
    "消息",
    "正文",
    "text",
    "content",
    "strcontent",
    "message",
    "msg",
    "聊天内容",
)


class ParseError(Exception):
    """解析失败，消息可以直接展示给用户。"""

    def __init__(self, message: str, hint: str = ""):
        super().__init__(message)
        self.message = message
        self.hint = hint

    def display(self) -> str:
        return f"{self.message}（{self.hint}）" if self.hint else self.message


@dataclass
class ParseResult:
    source_type: str
    rows: list[dict] = field(default_factory=list)
    detected_columns: dict = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def safe_name(filename: str | None) -> str:
    name = (filename or "").replace("\\", "/").split("/")[-1].strip()
    return name or "未命名文件"


def decode(raw: bytes) -> str:
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace")
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def normalize_time(value: str) -> str:
    text = (value or "").strip()
    match = DATE_PATTERN.search(text)
    if not match:
        return text[:19]
    year, month, day, hour, minute = match.groups()
    stamp = f"{year}-{int(month):02d}-{int(day):02d}"
    if hour and minute:
        stamp += f" {int(hour):02d}:{minute}"
    return stamp


def _is_noise(line: str) -> bool:
    """只保留含有文字或数字的行，纯符号行当噪声丢掉。"""
    stripped = line.strip()
    if not stripped:
        return True
    if any(marker in stripped for marker in NOISE_MARKERS):
        return True
    return not re.search(r"[\w\u4e00-\u9fff]", stripped, re.UNICODE)


def resolve_source_type(source_type: str | None, filename: str) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix in BINARY_SUFFIXES:
        raise ParseError(
            f"暂不支持解析 {suffix.lstrip('.').upper()} 文件",
            "请把聊天记录导出为 CSV / TXT，或把文档另存为 TXT / Markdown 后再导入",
        )
    key = (source_type or "").strip().lower()
    if key in SUPPORTED_SOURCE_TYPES:
        return key
    if key not in AUTO_SOURCE_TYPES:
        raise ParseError(f"不支持的来源类型：{source_type}")
    if suffix == ".csv":
        return "csv"
    if suffix in {".md", ".markdown"}:
        return "markdown"
    if suffix in {".txt", ".log"}:
        return "txt"
    raise ParseError(
        "无法判断文件类型",
        "请选择来源（微信 / QQ / 文件），或改用 CSV / TXT / Markdown 格式",
    )


def _find_column(header: list[str], keys: tuple[str, ...]) -> int:
    for index, cell in enumerate(header):
        name = (cell or "").strip().lower()
        if not name:
            continue
        for key in keys:
            if key in name:
                return index
    return -1


def _cell(row: list[str], index: int) -> str:
    if index < 0 or index >= len(row):
        return ""
    return (row[index] or "").strip()


def parse_chat_csv(text: str) -> tuple[list[dict], dict, list[str]]:
    sample = text[:8192]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",\t;")
    except csv.Error:
        dialect = csv.excel
    table = [
        row
        for row in csv.reader(io.StringIO(text), dialect)
        if any((cell or "").strip() for cell in row)
    ]
    if not table:
        return [], {}, ["CSV 里没有读到任何内容"]

    header = table[0]
    time_index = _find_column(header, TIME_KEYS)
    speaker_index = _find_column(header, SPEAKER_KEYS)
    text_index = _find_column(header, TEXT_KEYS)

    if text_index >= 0:
        detected = {"text": header[text_index].strip()}
        if time_index >= 0:
            detected["time"] = header[time_index].strip()
        if speaker_index >= 0:
            detected["speaker"] = header[speaker_index].strip()
        rows = []
        for row in table[1:]:
            content = _cell(row, text_index)
            if not content:
                continue
            rows.append(
                {
                    "speaker": _cell(row, speaker_index),
                    "time": normalize_time(_cell(row, time_index)),
                    "text": content,
                }
            )
        warnings = [] if rows else ["表头识别成功，但内容列全为空"]
        return rows, detected, warnings

    width = max(len(row) for row in table)
    if width >= 3:
        rows = [
            {
                "time": normalize_time(_cell(row, 0)),
                "speaker": _cell(row, 1),
                "text": _cell(row, 2),
            }
            for row in table
            if _cell(row, 2)
        ]
        return (
            rows,
            {"time": "第 1 列", "speaker": "第 2 列", "text": "第 3 列"},
            ["未识别表头，已按「时间 / 发送者 / 内容」列序解析"],
        )
    if width == 2:
        rows = [
            {"speaker": _cell(row, 0), "time": "", "text": _cell(row, 1)}
            for row in table
            if _cell(row, 1)
        ]
        return rows, {"speaker": "第 1 列", "text": "第 2 列"}, [
            "未识别表头，已按「发送者 / 内容」列序解析"
        ]
    return [], {}, ["CSV 只有一列，无法区分发送者与内容"]


def _clean_speaker(value: str) -> str:
    speaker = (value or "").strip()
    speaker = re.sub(r"[（(][^）)]*[）)]\s*$", "", speaker)
    return speaker.strip()[:24]


def _parse_headers(text: str) -> tuple[list[dict], dict]:
    rows: list[dict] = []
    current: dict | None = None
    for line in text.splitlines():
        if not line.strip():
            continue
        match = HEADER_TIME_FIRST.match(line)
        stamp = ""
        speaker = ""
        if match:
            stamp = normalize_time(f"{match.group(1)} {match.group(2)}")
            speaker = _clean_speaker(match.group(3))
        else:
            match = HEADER_SPEAKER_FIRST.match(line)
            if match:
                speaker = _clean_speaker(match.group(1))
                stamp = normalize_time(f"{match.group(2)} {match.group(3)}")
        if speaker:
            if current and current["text"]:
                rows.append(current)
            current = {"speaker": speaker, "time": stamp, "text": ""}
            continue
        stripped = line.strip()
        if current is None or _is_noise(stripped):
            continue
        current["text"] = f"{current['text']}\n{stripped}".strip()
    if current and current["text"]:
        rows.append(current)
    if not rows:
        return [], {}
    return rows, {
        "time": "行首时间戳",
        "speaker": "时间戳后的发送者",
        "text": "发送者下面的正文",
    }


def _parse_colon_lines(text: str) -> list[dict]:
    rows = []
    for line in text.splitlines():
        if _is_noise(line):
            continue
        match = COLON_LINE.match(line)
        if not match:
            continue
        rows.append(
            {
                "speaker": match.group(1).strip()[:24],
                "time": "",
                "text": match.group(2).strip(),
            }
        )
    return rows


def parse_chat_text(text: str) -> tuple[list[dict], dict, list[str]]:
    header_rows, columns = _parse_headers(text)
    if header_rows:
        return header_rows, columns, []
    colon_rows = _parse_colon_lines(text)
    if len(colon_rows) >= 3:
        return colon_rows, {"speaker": "冒号前", "text": "冒号后"}, [
            "未识别到时间戳，时间列留空"
        ]
    return [], {}, []


def split_long(text: str, limit: int = CHUNK_MAX_CHARS) -> list[str]:
    if len(text) <= limit:
        return [text]
    pieces: list[str] = []
    buffer = ""
    for sentence in re.split(r"(?<=[。！？!?；;\n])", text):
        if buffer and len(buffer) + len(sentence) > limit:
            pieces.append(buffer.strip())
            buffer = ""
        buffer += sentence
    if buffer.strip():
        pieces.append(buffer.strip())
    out: list[str] = []
    for piece in pieces:
        while len(piece) > limit:
            out.append(piece[:limit])
            piece = piece[limit:]
        if piece:
            out.append(piece)
    return out


def parse_plain_text(text: str) -> tuple[list[dict], dict]:
    blocks = [block.strip() for block in re.split(r"\n\s*\n", text) if block.strip()]
    if not blocks and text.strip():
        blocks = [text.strip()]
    rows = [{"speaker": "", "time": "", "text": piece} for block in blocks for piece in split_long(block)]
    return rows, {"text": "段落"}


def parse_markdown(text: str) -> tuple[list[dict], dict, list[str]]:
    rows: list[dict] = []
    title = ""
    buffer: list[str] = []

    def flush() -> None:
        body = "\n".join(buffer).strip()
        if body:
            rows.append({"speaker": title, "time": "", "text": body})

    for line in text.splitlines():
        match = HEADING.match(line.strip())
        if match:
            flush()
            buffer.clear()
            title = match.group(2).strip()
        else:
            buffer.append(line)
    flush()

    if not rows:
        plain_rows, columns = parse_plain_text(text)
        return plain_rows, columns, ["没有识别到标题层级，已按段落切分"]
    return rows, {"speaker": "标题", "text": "正文"}, [f"按 {len(rows)} 个标题切分"]


def parse(raw: bytes, filename: str, source_type: str | None = "auto") -> ParseResult:
    if len(raw) > MAX_BYTES:
        raise ParseError("文件超过 50 MB 上限", "请拆分后再导入")
    if not raw.strip():
        raise ParseError("文件是空的，没有可导入的内容")

    name = safe_name(filename)
    kind = resolve_source_type(source_type, name)
    suffix = Path(name).suffix.lower()
    text = decode(raw)

    warnings: list[str] = []
    if kind in ("wechat", "qq", "csv") and suffix == ".csv":
        rows, columns, warnings = parse_chat_csv(text)
    elif kind in ("wechat", "qq"):
        rows, columns, warnings = parse_chat_text(text)
    elif kind == "markdown":
        rows, columns, warnings = parse_markdown(text)
    else:
        rows, columns, warnings = parse_chat_text(text)
        # 纯文本里「· 招募人数：15人」这类行会被误判成聊天发言，
        # 导致没有冒号的开头段落被整段丢弃；识别出的内容不足原文一半时改按段落切分。
        if rows:
            captured = sum(len(row["text"]) + len(row["speaker"]) for row in rows)
            meaningful = len(re.sub(r"\s+", "", text))
            if meaningful and captured < meaningful * 0.6:
                rows = []
        if not rows:
            rows, columns = parse_plain_text(text)
            warnings = ["未识别到完整聊天结构，已按纯文本段落切分"]

    if not rows:
        raise ParseError(
            "没有解析出任何内容",
            "请确认文件是导出的聊天记录（CSV / TXT），且包含发送者与内容",
        )
    if len(rows) > MAX_ROWS:
        raise ParseError(
            f"记录条数超过 {MAX_ROWS // 10000} 万条上限",
            "请按时间拆分文件后分批导入",
        )
    return ParseResult(kind, rows, columns, warnings)


def format_line(row: dict) -> str:
    prefix = ""
    if row["time"]:
        prefix += f"[{row['time']}] "
    if row["speaker"]:
        prefix += f"{row['speaker']}："
    return prefix + row["text"]


def _flush(buffer: list[dict]) -> dict:
    first = buffer[0]
    return {
        "speaker": first["speaker"],
        "happened_at": first["time"],
        "text": "\n".join(format_line(row) for row in buffer),
    }


def chunk_rows(rows: list[dict]) -> list[dict]:
    chunks: list[dict] = []
    buffer: list[dict] = []
    size = 0
    for row in rows:
        line = format_line(row)
        if len(line) > CHUNK_MAX_CHARS:
            if buffer:
                chunks.append(_flush(buffer))
                buffer, size = [], 0
            for piece in split_long(line):
                chunks.append(
                    {"speaker": row["speaker"], "happened_at": row["time"], "text": piece}
                )
            continue
        if buffer and (
            size + len(line) > CHUNK_MAX_CHARS or len(buffer) >= CHUNK_MAX_ROWS
        ):
            chunks.append(_flush(buffer))
            buffer, size = [], 0
        buffer.append(row)
        size += len(line)
    if buffer:
        chunks.append(_flush(buffer))
    return chunks
