"""Public NCHU course timetable client (stdlib only).

The cportal URL (``crseqry_home2_now``) redirects to CAS SSO and cannot be used
anonymously. The public endpoint ``crseqry_all2`` on onepiece.nchu.edu.tw serves
the same course table with a POST form: ``p_year`` (e.g. ``1152``) and
``v_crseno`` (選課號碼). Only public course data is requested; no credentials or
personal records are ever transmitted.

Time code format: comma-separated ``<weekday digit><period chars>`` groups, e.g.
``156,356`` = Monday periods 5-6 and Wednesday periods 5-6. Period codes are
``1``..``9`` and ``A``..``D``.
"""
from __future__ import annotations

import html
import re
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from typing import Any

DEFAULT_URL = "https://onepiece.nchu.edu.tw/cofsys/plsql/crseqry_all2"
USER_AGENT = "course-helper-local/1.0 (+local personal use; no bulk crawling)"

WEEKDAY: dict[str, str] = {"1": "一", "2": "二", "3": "三", "4": "四", "5": "五", "6": "六", "7": "日"}
PERIOD_TIME: dict[str, tuple[str, str, str]] = {
    "1": ("第一節", "08:10", "09:00"),
    "2": ("第二節", "09:10", "10:00"),
    "3": ("第三節", "10:10", "11:00"),
    "4": ("第四節", "11:10", "12:00"),
    "5": ("第五節", "13:10", "14:00"),
    "6": ("第六節", "14:10", "15:00"),
    "7": ("第七節", "15:10", "16:00"),
    "8": ("第八節", "16:10", "17:00"),
    "9": ("第九節", "17:10", "18:00"),
    "A": ("A節", "18:20", "19:10"),
    "B": ("B節", "19:15", "20:05"),
    "C": ("C節", "20:10", "21:00"),
    "D": ("D節", "21:05", "21:55"),
}

COLUMNS = [
    "name", "required_elective", "serial", "prerequisite", "duration", "credits",
    "lecture_hours", "practice_hours", "class_time_raw", "practice_time", "classroom",
    "practice_classroom", "teacher", "practice_teacher", "offered_dept", "capacity",
    "external_capacity", "remaining", "language", "notes",
]


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


class TableParser(HTMLParser):
    """Extract ``<tr class='trall'>`` cell texts from the course result table."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[list[str]] = []
        self._in_head = False
        self._in_row = False
        self._in_cell = False
        self._cell: list[str] = []
        self._row: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("br", "br/"):
            if self._in_cell:
                self._cell.append(" ")
        cls = dict(attrs).get("class") or ""
        if tag == "thead":
            self._in_head = True
        elif tag == "tr" and not self._in_head and "trall" in cls:
            self._in_row = True
            self._row = []
        elif (self._in_head and tag == "th") or (self._in_row and tag == "td"):
            self._in_cell = True
            self._cell = []

    def handle_endtag(self, tag: str) -> None:
        if tag == "br" and self._in_cell:
            self._cell.append(" ")
        if tag == "thead":
            self._in_head = False
        elif tag == "th" and self._in_cell:
            self._in_cell = False
        elif tag == "td" and self._in_cell:
            self._row.append(_clean("".join(self._cell)))
            self._in_cell = False
        elif tag == "tr" and self._in_row:
            if self._row:
                self.rows.append(self._row)
            self._in_row = False

    def handle_data(self, data: str) -> None:
        if self._in_cell:
            self._cell.append(data)


def normalize_year(year: str) -> str:
    y = year.strip().replace("-", "").replace("學年", "")
    if not re.fullmatch(r"\d{3,4}[12]", y):
        raise ValueError(f"學年期格式應為 1131 或 113-1，收到：{year!r}")
    return y


def normalize_code(code: str) -> tuple[str, str | None]:
    """Return ``(exact_code, base_code_without_hyphen_suffix)``."""
    c = code.strip()
    base = re.sub(r"-\d+$", "", c)
    return c, (base if base != c else None)


def parse_time_code(raw: str) -> list[dict[str, Any]]:
    """Decode time code into ``[{"day": int, "periods": [str, ...]}]``."""
    out: list[dict[str, Any]] = []
    for seg in re.split(r"[,，;；]", (raw or "").strip()):
        seg = seg.strip()
        if not seg or seg[0] not in WEEKDAY:
            continue
        periods = sorted({p for p in seg[1:] if p in PERIOD_TIME}, key=lambda p: (p.isdigit(), p))
        if periods:
            out.append({"day": int(seg[0]), "periods": periods})
    # Merge duplicate weekday rows (same day appearing twice).
    merged: dict[int, list[str]] = {}
    for item in out:
        merged.setdefault(item["day"], [])
        for p in item["periods"]:
            if p not in merged[item["day"]]:
                merged[item["day"]].append(p)
    return [
        {"day": day, "periods": sorted(merged[day], key=lambda p: (p.isdigit(), p))}
        for day in sorted(merged)
    ]


def decode_slots(slots: list[dict[str, Any]]) -> str:
    """Human-readable weekday/period/clock summary for structured slots."""
    parts: list[str] = []
    for item in slots:
        day = WEEKDAY.get(str(item.get("day")))
        periods = [str(p) for p in (item.get("periods") or []) if str(p) in PERIOD_TIME]
        if not day or not periods:
            continue
        numeric = sorted({int(p) for p in periods if p.isdigit()})
        letters = sorted({p for p in periods if not p.isdigit()})
        chunks: list[str] = []
        if numeric:
            ranges: list[str] = []
            start = prev = numeric[0]
            for n in numeric[1:]:
                if n == prev + 1:
                    prev = n
                else:
                    ranges.append(f"{start}" if start == prev else f"{start}-{prev}")
                    start = prev = n
            ranges.append(f"{start}" if start == prev else f"{start}-{prev}")
            for r in ranges:
                a, b = (int(x) for x in r.split("-")) if "-" in r else (int(r), int(r))
                span = f"{PERIOD_TIME[str(a)][1]}-{PERIOD_TIME[str(b)][2]}"
                chunks.append(f"{r}節({span})")
        if letters:
            chunks.extend(f"{p}節({PERIOD_TIME[p][1]}-{PERIOD_TIME[p][2]})" for p in letters)
        parts.append(f"週{day} " + "、".join(chunks))
    return "；".join(parts)


def decode_time(raw: str) -> str:
    """Legacy string decoder; preserves unresolved segments as annotations."""
    if not (raw or "").strip():
        return ""
    parts: list[str] = []
    for seg in re.split(r"[,，;；]", raw.strip()):
        seg = seg.strip()
        if not seg:
            continue
        if seg[0] not in WEEKDAY:
            parts.append(f"(未解析:{seg})")
            continue
        decoded = decode_slots(parse_time_code(seg))
        if decoded:
            parts.append(decoded)
        else:
            parts.append(f"週{WEEKDAY[seg[0]]} (未解析節次:{seg[1:]})")
    return "；".join(parts)


def parse_rows(html_text: str) -> list[dict[str, str]]:
    p = TableParser()
    p.feed(html_text)
    out: list[dict[str, str]] = []
    seen: set[tuple[str, ...]] = set()
    for row in p.rows:
        key = tuple(row)
        if key in seen:
            continue
        seen.add(key)
        out.append({COLUMNS[i]: (row[i] if i < len(row) else "") for i in range(len(COLUMNS))})
    return out


def _extract_syllabus_url(html_text: str, row: dict[str, str]) -> str:
    serial = row.get("serial", "")
    if not serial:
        return ""
    m = re.search(
        r"href=(Syllabus_main\?v_strm=[^&\"\s]+&v_class_nbr=[^>\"\s]+)[^>]*>\s*"
        + re.escape(serial) + r"\s*</a>",
        html_text,
    )
    return urllib.parse.urljoin(DEFAULT_URL, html.unescape(m.group(1))) if m else ""


def _post_form(url: str, form: dict[str, str], timeout: float) -> str:
    req = urllib.request.Request(
        url,
        data=urllib.parse.urlencode(form).encode("utf-8"),
        headers={"User-Agent": USER_AGENT, "Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read().decode("utf-8", errors="replace")
    except urllib.error.URLError as e:
        raise RuntimeError(f"查詢失敗（{form.get('p_year')} {form.get('v_crseno')}）：{e}") from e


def _form(year: str, code: str) -> dict[str, str]:
    return {
        "p_year": year, "v_subject": "", "v_text": "", "v_teach": "",
        "v_week": "", "v_mtg": "", "v_lang": "", "v_emi": "", "v_crseno": code,
    }


def query_with_body(
    year: str, code: str, *, url: str = DEFAULT_URL, timeout: float = 20.0
) -> tuple[list[dict[str, str]], str]:
    """Return ``(rows, raw_html)``; tries base code when hyphen suffix misses."""
    exact, base = normalize_code(code)
    last_body = ""
    for candidate in [exact] + ([base] if base else []):
        last_body = _post_form(url, _form(year, candidate), timeout)
        rows = parse_rows(last_body)
        rows = [r for r in rows if r["serial"] == candidate] or rows
        if rows:
            return rows, last_body
    return [], last_body


def query(year: str, code: str, *, url: str = DEFAULT_URL, timeout: float = 20.0) -> list[dict[str, str]]:
    """Raw table rows for ``code`` (tries base code when hyphen suffix misses)."""
    return query_with_body(year, code, url=url, timeout=timeout)[0]


def fetch_class_time(
    year: str, code: str, *, url: str = DEFAULT_URL, timeout: float = 20.0
) -> dict[str, Any]:
    """Fetch and normalize one course's public timetable info.

    Returns a dict with ``found`` count and ``rows`` (each containing structured
    ``slots``, ``class_time`` text, classroom, teacher, offered_dept, notes,
    syllabus_url).
    """
    y = normalize_year(year)
    exact, base = normalize_code(code)
    rows, body = query_with_body(y, code, url=url, timeout=timeout)
    results: list[dict[str, Any]] = []
    for r in rows:
        name = re.sub(r"\s+" + re.escape(r["serial"]) + r"\b", "", r["name"])
        slots = parse_time_code(r["class_time_raw"])
        results.append({
            "year": y,
            "query_code": exact,
            "lookup_code": r["serial"] or (base or exact),
            "course_name": name.strip(),
            "required_elective": r["required_elective"],
            "credits": r["credits"],
            "class_time_raw": r["class_time_raw"],
            "class_time": decode_time(r["class_time_raw"]) if slots else "",
            "slots": slots,
            "classroom": r["classroom"],
            "teacher": r["teacher"],
            "offered_dept": r["offered_dept"],
            "language": r["language"],
            "notes": r["notes"],
            "syllabus_url": _extract_syllabus_url(body, r),
        })
    return {"year": y, "query_code": exact, "found": len(results), "rows": results}
