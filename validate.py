#!/usr/bin/env python3
"""校验 holidays.json，作为发布前的门禁。

用法：
  python validate.py                      # 校验同目录 holidays.json
  python validate.py --file x.json
  python validate.py --previous old.json  # 额外做「删除量」对比（防止误删历史数据）

返回码 0 = 通过（可能有 warning），1 = 有 error，CI 会因此失败。
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

VALID_TYPES = {"CLOSED", "EARLY_CLOSE", "OPEN"}

# 每个地区每年的合理区间（超出说明抓取/解析出了问题）
YEARLY_BOUNDS = {
    "US": (9, 12),   # 10 个休市 + 半日市
    "HK": (12, 20),
    "CN": (24, 45),  # 33 天假 + 6 天调休
}


class Report:
    def __init__(self) -> None:
        self.errors: list[str] = []
        self.warnings: list[str] = []

    def error(self, msg: str) -> None:
        self.errors.append(msg)

    def warn(self, msg: str) -> None:
        self.warnings.append(msg)


def check_file(path: Path, previous: Path | None) -> Report:
    report = Report()
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:
        report.error(f"无法解析 JSON：{e}")
        return report

    if payload.get("schema") != 1:
        report.error(f"schema 应为 1，实际 {payload.get('schema')}")
    version = payload.get("version")
    if not version or not isinstance(version, str):
        report.error("缺少 version")

    regions = payload.get("regions")
    if not isinstance(regions, list) or not regions:
        report.error("regions 必须是非空数组")
        return report

    today = dt.date.today()
    seen_ids: set[str] = set()
    counts: dict[str, int] = {}

    for region in regions:
        rid = region.get("id")
        if not rid or rid != rid.upper():
            report.error(f"地区 id 非法：{rid}")
            continue
        if rid in seen_ids:
            report.error(f"地区 id 重复：{rid}")
            continue
        seen_ids.add(rid)
        if not region.get("name"):
            report.error(f"{rid} 缺少 name")

        dates = region.get("dates") or []
        if not dates:
            report.error(f"{rid} 没有任何日期")
            continue
        counts[rid] = len(dates)

        seen_dates: set[str] = set()
        per_year: dict[int, int] = {}
        max_date: dt.date | None = None
        min_date: dt.date | None = None

        for item in dates:
            raw = item.get("date")
            try:
                day = dt.date.fromisoformat(raw)
            except Exception:
                report.error(f"{rid} 日期非法：{raw}")
                continue
            if raw in seen_dates:
                report.error(f"{rid} 日期重复：{raw}")
            seen_dates.add(raw)

            kind = item.get("type", "CLOSED")
            if kind not in VALID_TYPES:
                report.error(f"{rid} {raw} 类型非法：{kind}")
                continue
            per_year[day.year] = per_year.get(day.year, 0) + 1
            min_date = day if min_date is None or day < min_date else min_date
            max_date = day if max_date is None or day > max_date else max_date

            weekday = day.weekday()  # 0=周一 … 6=周日
            if rid in ("US", "HK") and kind == "CLOSED" and weekday >= 5:
                report.error(f"{rid} {raw} 落在周末却标记为休市，检查解析是否错位")
            if rid == "CN" and kind == "OPEN" and weekday < 5:
                report.error(f"{rid} {raw} 是工作日却标记为调休上班")
            if day.year < 1990 or day.year > 2100:
                report.error(f"{rid} {raw} 年份超出合理范围")

        if min_date and max_date:
            if max_date.year < today.year + 1:
                report.warn(f"{rid} 只覆盖到 {max_date}，次年数据尚未生成")
            if max_date.year > today.year + 3:
                report.warn(f"{rid} 覆盖到 {max_date.year}，远期日期建议人工确认")

        bounds = YEARLY_BOUNDS.get(rid)
        if bounds:
            for year, count in sorted(per_year.items()):
                low, high = bounds
                if not low <= count <= high:
                    report.error(f"{rid} {year} 年 {count} 条，超出合理区间 {low}-{high}")

    if previous and previous.exists():
        try:
            old = json.loads(previous.read_text(encoding="utf-8"))
        except Exception:
            old = {}
        old_counts = {
            r["id"]: len(r.get("dates", [])) for r in old.get("regions", [])
        }
        for rid, count in old_counts.items():
            if rid not in counts:
                report.error(f"{rid} 在新的数据里消失了")
            elif counts[rid] < count * 0.8:
                report.error(
                    f"{rid} 条数从 {count} 降到 {counts[rid]}，降幅超过 20%，疑似数据源异常"
                )

    return report


def main() -> int:
    here = Path(__file__).parent
    parser = argparse.ArgumentParser()
    parser.add_argument("--file", default=str(here / "holidays.json"))
    parser.add_argument("--previous", default=None)
    args = parser.parse_args()

    path = Path(args.file)
    if not path.exists():
        print(f"找不到文件：{path}")
        return 1

    report = check_file(path, Path(args.previous) if args.previous else None)
    for w in report.warnings:
        print(f"WARN  {w}")
    for e in report.errors:
        print(f"ERROR {e}")

    if report.errors:
        print(f"校验失败：{len(report.errors)} 个错误，{len(report.warnings)} 个警告")
        return 1
    print(f"校验通过：{len(report.warnings)} 个警告")
    return 0


if __name__ == "__main__":
    sys.exit(main())
