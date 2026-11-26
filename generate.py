#!/usr/bin/env python3
"""生成 Atore 节假日数据源 holidays.json。

数据来源（全部开源、可离线复现）：
  US / HK : python-holidays 的 NYSE / HKEX（含 half_day 半日市）
  CN      : chinese-days 的年度 JSON（法定节假日 + 调休补班，社区跟进国务院公告）

用法：
  python generate.py                      # 生成/更新 holidays.json
  python generate.py --out x.json         # 指定输出
  python generate.py --asset ../../app/src/main/assets/holidays.json
                                          # 同时写一份到 App 内置资源
  python generate.py --cn-ahead 1         # 额外尝试抓取下一年中国数据

设计要点：
  - 只生成「官方已公布」的年份，不猜未来：美股官方提前约 3 年，港股次年 9-11 月，中国次年 11 月
  - 与已有文件合并：本次不重新生成的年份保留旧数据，避免用户历史数据被删掉
  - version 用日期（YYYY.MM.DD），App 端只认「比本地新」的版本
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

CN_YEAR_URL = "https://cdn.jsdelivr.net/npm/chinese-days/dist/years/{year}.json"

REGION_META = {
    "CN": {"name": "中国", "note": "法定节假日与调休上班（来源：chinese-days）"},
    "US": {"name": "美国（美股）", "note": "NYSE 休市日与半日市（来源：python-holidays）"},
    "HK": {"name": "中国香港（港股）", "note": "HKEX 休市日与半日市（来源：python-holidays）"},
}


def fetch_cn_year(year: int) -> dict | None:
    url = CN_YEAR_URL.format(year=year)
    try:
        with urllib.request.urlopen(url, timeout=25) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        print(f"  · 中国 {year} 年数据尚未发布（HTTP {e.code}），跳过")
        return None
    except Exception as e:  # 网络问题不应让整个流程失败
        print(f"  · 中国 {year} 年数据抓取失败：{e}，跳过")
        return None


def cn_dates(years: list[int]) -> dict[str, tuple[str, str]]:
    """chinese-days → {date: (name, type)}"""
    out: dict[str, tuple[str, str]] = {}
    for year in years:
        payload = fetch_cn_year(year)
        if not payload:
            continue
        for date, raw in payload.get("holidays", {}).items():
            name = raw.split(",")[1] if "," in raw else "节假日"
            out[date] = (name, "CLOSED")
        for date, raw in payload.get("workdays", {}).items():
            name = raw.split(",")[1] if "," in raw else "调休上班"
            out[date] = (f"{name}调休上班", "OPEN")
        print(f"  · 中国 {year}：{len(payload.get('holidays', {}))} 天假 + "
              f"{len(payload.get('workdays', {}))} 天调休")
    return out


def exchange_dates(holidays_cls, years: list[int], zh: bool = False) -> dict[str, tuple[str, str]]:
    """python-holidays 交易所 → {date: (name, type)}，public=CLOSED，half_day=EARLY_CLOSE"""
    out: dict[str, tuple[str, str]] = {}
    public = holidays_cls(years=years, categories=("public",))
    for day, name in public.items():
        out[day.isoformat()] = (name, "CLOSED")
    half = holidays_cls(years=years, categories=("half_day",))
    for day, name in half.items():
        out[day.isoformat()] = (name, "EARLY_CLOSE")
    return out


def merge_dates(
    existing: dict[str, tuple[str, str]],
    fresh: dict[str, tuple[str, str]],
    regenerated_years: set[int],
) -> dict[str, tuple[str, str]]:
    """本次重新生成覆盖的年份用新数据，其余年份保留旧数据。"""
    kept = {
        date: value
        for date, value in existing.items()
        if int(date[:4]) not in regenerated_years
    }
    kept.update(fresh)
    return kept


def load_existing(path: Path) -> dict[str, dict[str, tuple[str, str]]]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:
        print(f"已有文件无法解析，按全新生成处理：{e}")
        return {}
    result: dict[str, dict[str, tuple[str, str]]] = {}
    for region in payload.get("regions", []):
        result[region["id"]] = {
            d["date"]: (d.get("name", "节假日"), d.get("type", "CLOSED"))
            for d in region.get("dates", [])
        }
    return result


def data_version(dates: dict[str, tuple[str, str]]) -> str:
    years = sorted({int(d[:4]) for d in dates})
    if not years:
        return "0"
    return f"{years[0]}-{years[-1]}" if len(years) > 1 else str(years[0])


def build(now: dt.date, us_ahead: int, hk_ahead: int, cn_ahead: int,
          existing: dict[str, dict[str, tuple[str, str]]]) -> dict:
    import holidays  # 延后导入，便于在未安装时给出清晰提示

    regions = []

    # 中国：法定节假日 + 调休。只取已经发布的年份。
    cn_years = [now.year + i for i in range(cn_ahead + 1)]
    fresh_cn = cn_dates(cn_years)
    if fresh_cn:
        all_cn = merge_dates(existing.get("CN", {}), fresh_cn, set(cn_years))
        regions.append(("CN", all_cn))

    # 美股：官方提前约 3 年公布，默认取今年起 3 年。
    us_years = [now.year + i for i in range(us_ahead + 1)]
    fresh_us = exchange_dates(holidays.NYSE, us_years)
    all_us = merge_dates(existing.get("US", {}), fresh_us, set(us_years))
    regions.append(("US", all_us))

    # 港股：次年安排通常 9-11 月公布，默认取今年起 2 年。
    hk_years = [now.year + i for i in range(hk_ahead + 1)]
    fresh_hk = exchange_dates(holidays.HKEX, hk_years)
    all_hk = merge_dates(existing.get("HK", {}), fresh_hk, set(hk_years))
    regions.append(("HK", all_hk))

    payload_regions = []
    for region_id, dates in sorted(regions):
        meta = REGION_META[region_id]
        payload_regions.append(
            {
                "id": region_id,
                "name": meta["name"],
                "note": meta["note"],
                "dataVersion": data_version(dates),
                "dates": [
                    {"date": date, "name": name, "type": kind}
                    for date, (name, kind) in sorted(dates.items())
                ],
            }
        )

    return {
        "schema": 1,
        "version": now.strftime("%Y.%m.%d"),
        "generatedAt": now.isoformat(),
        "note": "由 holiday-data/generate.py 自动生成。数据来源：python-holidays（NYSE/HKEX）、"
                "chinese-days（中国法定节假日）。可被 App 内置数据或用户导入覆盖。",
        "regions": payload_regions,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(Path(__file__).with_name("holidays.json")))
    parser.add_argument("--asset", default=None, help="同时写一份到 App 的 assets 目录")
    parser.add_argument("--us-ahead", type=int, default=2, help="美股向后生成几年（默认 2）")
    parser.add_argument("--hk-ahead", type=int, default=1, help="港股向后生成几年（默认 1）")
    parser.add_argument("--cn-ahead", type=int, default=1, help="中国向后尝试几年（默认 1）")
    parser.add_argument("--date", default=None, help="覆盖生成日期（YYYY-MM-DD，便于测试）")
    args = parser.parse_args()

    now = dt.date.fromisoformat(args.date) if args.date else dt.date.today()
    out_path = Path(args.out)
    existing = load_existing(out_path)

    print(f"生成节假日数据（基准日期 {now}）")
    payload = build(now, args.us_ahead, args.hk_ahead, args.cn_ahead, existing)

    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    out_path.write_text(text, encoding="utf-8")
    print(f"已写入 {out_path}")

    if args.asset:
        asset_path = Path(args.asset)
        asset_path.parent.mkdir(parents=True, exist_ok=True)
        asset_path.write_text(text, encoding="utf-8")
        print(f"已同步到 {asset_path}")

    total = sum(len(r["dates"]) for r in payload["regions"])
    for region in payload["regions"]:
        kinds = {}
        for d in region["dates"]:
            kinds[d["type"]] = kinds.get(d["type"], 0) + 1
        print(f"  {region['id']}: {len(region['dates'])} 条  {kinds}  版本 {region['dataVersion']}")
    print(f"合计 {total} 条，feed 版本 {payload['version']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
