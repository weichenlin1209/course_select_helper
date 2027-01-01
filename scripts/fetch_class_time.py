#!/usr/bin/env python3
"""Query NCHU public course timetable by 選課號碼 (class number).

The cportal.nchu.edu.tw URL redirects to CAS SSO, so this script uses the public
`onepiece.nchu.edu.tw/cofsys/plsql/crseqry_all2` endpoint instead. Only public
course data is requested; no login credentials or personal records are sent.
The parser/decoder lives in `backend/app/services/nchu_timetable.py` so the CLI
and the FastAPI timetable endpoints share one implementation.

Examples:
  python3 scripts/fetch_class_time.py --year 1131 --code 1200
  python3 scripts/fetch_class_time.py --year 113-1 --code 0312 --code 0631 --format json
  python3 scripts/fetch_class_time.py --input private/grades.csv --output private/class_times.csv
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.services import nchu_timetable as nt  # noqa: E402

DEFAULT_URL = nt.DEFAULT_URL


def load_targets(args: argparse.Namespace) -> list[tuple[str, str]]:
    if args.input:
        with open(args.input, encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            fields = {k.strip(): k for k in (reader.fieldnames or [])}
            if "course_code" not in fields or "semester" not in fields:
                raise ValueError("輸入 CSV 需含 course_code、semester 欄位")
            return [
                (row[fields["semester"]], row[fields["course_code"]])
                for row in reader
                if (row.get(fields["course_code"]) or "").strip()
            ]
    codes: list[str] = []
    for c in args.code or []:
        codes.extend(x.strip() for x in c.split(",") if x.strip())
    if not codes:
        raise ValueError("請提供 --code 或 --input")
    return [(args.year, c) for c in codes]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="以選課號碼查詢中興大學公開課程上課時間")
    ap.add_argument("--year", "-y", default="1152", help="學年期，例如 1131 或 113-1（預設 1152）")
    ap.add_argument("--code", "-c", action="append", help="選課號碼，可重複或逗號分隔；如 0909-1 會自動嘗試 0909")
    ap.add_argument("--input", help="CSV 檔（需含 course_code、semester 欄位），逐列查詢")
    ap.add_argument("--output", help="輸出檔路徑；請放 private/ 或 /tmp/opencode，勿 commit")
    ap.add_argument("--format", choices=["table", "json", "csv"], default="table")
    ap.add_argument("--url", default=DEFAULT_URL, help="查詢端點（預設公開 onepiece）")
    ap.add_argument("--timeout", type=float, default=20.0)
    ap.add_argument("--delay", type=float, default=0.3, help="每筆查詢間隔秒數（禮貌性延遲）")
    args = ap.parse_args(argv)

    try:
        targets = load_targets(args)
    except (ValueError, OSError) as e:
        print(f"錯誤：{e}", file=sys.stderr)
        return 2

    all_rows: list[dict[str, Any]] = []
    for i, (year, code) in enumerate(targets):
        try:
            res = nt.fetch_class_time(year, code, url=args.url, timeout=args.timeout)
        except (ValueError, RuntimeError) as e:
            print(f"警告：{e}", file=sys.stderr)
            all_rows.append({"year": year, "query_code": code, "found": 0, "rows": []})
            continue
        all_rows.append(res)
        if args.delay > 0 and i < len(targets) - 1:
            time.sleep(args.delay)

    flat = [r for res in all_rows for r in res["rows"]]
    not_found = [f"{res['year']} {res['query_code']}" for res in all_rows if res["found"] == 0]

    if args.format == "json":
        text = json.dumps(all_rows, ensure_ascii=False, indent=2)
    elif args.format == "csv":
        buf = io.StringIO()
        fields = ["year", "query_code", "lookup_code", "course_name", "credits", "class_time_raw", "class_time", "classroom", "teacher", "offered_dept", "language", "notes", "syllabus_url"]
        w = csv.DictWriter(buf, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in flat:
            w.writerow(r)
        text = buf.getvalue().lstrip("\ufeff")
    else:
        lines: list[str] = []
        for res in all_rows:
            lines.append(f"== {res['year']} {res['query_code']} ==")
            if not res["rows"]:
                lines.append("  查無資料")
            for r in res["rows"]:
                lines.append(f"  {r['lookup_code']} {r['course_name']} ({r['credits']} 學分, {r['required_elective']}, {r['offered_dept']})")
                lines.append(f"    上課時間：{r['class_time_raw'] or '—'}  →  {r['class_time'] or '—'}")
                lines.append(f"    教室：{r['classroom'] or '—'}  教師：{r['teacher'] or '—'}")
                if r["notes"]:
                    lines.append(f"    備註：{r['notes']}")
        if not_found:
            lines.append("\n查無資料：" + ", ".join(not_found))
        text = "\n".join(lines)

    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(text + ("\n" if not text.endswith("\n") else ""))
        print(f"已寫入 {args.output}（找到 {len(flat)} 筆；查無 {len(not_found)} 筆）")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
