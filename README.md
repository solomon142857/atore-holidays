# Atore 节假日数据源

App 的节假日数据**不写死在代码里**，由这里的脚本生成一份 `holidays.json`，App 通过网络拉取并与内置数据合并。

## 数据来源

| 地区 | 来源 | 说明 |
|---|---|---|
| 中国 | [chinese-days](https://github.com/vsme/chinese-days) | 法定节假日 + 调休上班，社区跟进国务院公告 |
| 美国（美股） | [python-holidays](https://github.com/vacanza/holidays) 的 `NYSE` | 含 half_day 半日市 |
| 中国香港（港股） | 同上，`HKEX` | 含 half_day 半日市 |

两者都是 MIT / 开源许可，可离线复现，不需要任何 API key。

## 本地运行

```bash
pip install -r requirements.txt
python generate.py            # 生成 holidays.json
python validate.py            # 校验（不通过会返回非 0）
```

把数据同步进 App 的内置资源（可选，让新装用户直接拿到最新数据）：

```bash
python generate.py --asset ../app/src/main/assets/holidays.json
```

## 发布与 App 对接

1. 把本目录内容放到一个**公开**仓库（如 `atore-holidays`），`holidays.json` 在仓库根目录
2. App 通过 jsDelivr 读取：
   `https://cdn.jsdelivr.net/gh/<owner>/<repo>@main/holidays.json`
   （同一内容也可用 `https://raw.githubusercontent.com/<owner>/<repo>/main/holidays.json`）
3. App 端在 `app/build.gradle.kts` 的 `HOLIDAY_FEED_URL` 填入上面地址

## 自动更新

`.github/workflows/update-holidays.yml` 每月 1 日自动：生成 → 校验 → 有变化才提交。
校验不通过会直接失败，不会把可疑数据推上去。

需要人工确认的两个时点：
- **11 月**：中国次年放假安排公布（脚本会自动抓，但建议看一眼 PR/commit）
- **9–11 月**：港交所次年假期通告（脚本按农历推算，建议对照官方通告核对）

## 校验规则（防呆）

- 日期合法、不重复、`type` 只能是 `CLOSED` / `EARLY_CLOSE` / `OPEN`
- 美股与港股：休市日不能落在周末（解析错位的典型特征）
- 中国：`OPEN`（调休上班）必须落在周末
- 每个地区每年条数在合理区间内（美股 9–12、港股 12–20、中国 24–45）
- 与上一版对比：地区不能消失，单地区条数降幅不能超过 20%

## 文件格式

```json
{
  "schema": 1,
  "version": "2026.11.26",
  "regions": [
    {
      "id": "US",
      "name": "美国（美股）",
      "dataVersion": "2026-2028",
      "dates": [
        { "date": "2026-11-26", "name": "Thanksgiving Day", "type": "CLOSED" }
      ]
    }
  ]
}
```

`version` 变化即视为有新数据；App 只接受比本地更新的版本。
