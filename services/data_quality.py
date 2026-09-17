"""水文观测数据校验与质量评价。

本模块只对用户录入或导入的观测数据进行检查，不生成、补造观测值。
缺测日期会被报告，但不会被插值后写回数据库，保证原始数据可追溯。
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date, datetime
from typing import Iterable, Mapping

import numpy as np
import pandas as pd


SUPPORTED_TYPES = {"flow", "water_level", "rainfall"}

# 这里只设置物理意义上的宽松边界，业务阈值仍由各站点预警规则决定。
PHYSICAL_LIMITS = {
    "flow": (0.0, 200000.0),
    "water_level": (-20.0, 1000.0),
    "rainfall": (0.0, 3000.0),
}


@dataclass
class RowIssue:
    row_number: int
    field: str
    message: str
    value: str = ""


@dataclass
class ImportValidation:
    accepted: list[tuple]
    issues: list[RowIssue]
    total_rows: int

    @property
    def rejected_rows(self) -> int:
        return len({item.row_number for item in self.issues})


def _clean_text(value: object) -> str:
    if value is None or pd.isna(value):
        return ""
    return str(value).strip()


def _parse_date(value: object) -> str:
    text = _clean_text(value)
    if not text:
        raise ValueError("日期为空")
    parsed = pd.to_datetime(text, errors="raise")
    if getattr(parsed, "tzinfo", None) is not None:
        parsed = parsed.tz_localize(None)
    result = parsed.date()
    if result > date.today():
        raise ValueError("观测日期不能晚于当前日期")
    return result.isoformat()


def _parse_value(value: object, data_type: str) -> float:
    number = float(value)
    if not np.isfinite(number):
        raise ValueError("数值不是有限数")
    lower, upper = PHYSICAL_LIMITS[data_type]
    if number < lower or number > upper:
        raise ValueError(f"超出合理物理范围 [{lower}, {upper}]")
    return number


def validate_import_rows(
    rows: Iterable[Mapping[str, object]],
    valid_station_ids: set[str],
    source_name: str,
) -> ImportValidation:
    """逐行校验导入数据，返回可入库记录与问题清单。"""
    accepted: list[tuple] = []
    issues: list[RowIssue] = []
    seen_keys: set[tuple[str, str, str]] = set()
    total_rows = 0

    for row_number, row in enumerate(rows, start=2):
        total_rows += 1
        station_id = _clean_text(row.get("station_id"))
        data_type = _clean_text(row.get("data_type")).lower()
        remark = _clean_text(row.get("remark"))
        row_failed = False

        if station_id not in valid_station_ids:
            issues.append(RowIssue(row_number, "station_id", "站点编号不存在", station_id))
            row_failed = True
        if data_type not in SUPPORTED_TYPES:
            issues.append(RowIssue(row_number, "data_type", "不支持的数据类型", data_type))
            row_failed = True

        try:
            record_date = _parse_date(row.get("record_date"))
        except (ValueError, TypeError, OverflowError) as exc:
            issues.append(RowIssue(row_number, "record_date", str(exc), _clean_text(row.get("record_date"))))
            row_failed = True
            record_date = ""

        if data_type in SUPPORTED_TYPES:
            try:
                value = _parse_value(row.get("value"), data_type)
            except (ValueError, TypeError, OverflowError) as exc:
                issues.append(RowIssue(row_number, "value", str(exc), _clean_text(row.get("value"))))
                row_failed = True
                value = 0.0
        else:
            value = 0.0

        key = (station_id, data_type, record_date)
        if record_date and key in seen_keys:
            issues.append(RowIssue(row_number, "record_date", "文件内存在重复的站点、类型和日期", record_date))
            row_failed = True

        if row_failed:
            continue

        seen_keys.add(key)
        accepted.append((
            station_id,
            data_type,
            record_date,
            value,
            remark,
            source_name,
            "observed",
        ))

    return ImportValidation(accepted=accepted, issues=issues, total_rows=total_rows)


def inspect_series(rows: list[dict]) -> dict:
    """评价已入库序列的完整性、重复性、异常值和连续性。"""
    if not rows:
        return {
            "record_count": 0,
            "quality_score": 0,
            "status": "无数据",
            "missing_count": 0,
            "outlier_count": 0,
            "duplicate_count": 0,
            "coverage_rate": 0,
            "issues": ["尚未导入观测数据"],
        }

    frame = pd.DataFrame(rows)
    frame["record_date"] = pd.to_datetime(frame["record_date"], errors="coerce")
    frame["value"] = pd.to_numeric(frame["value"], errors="coerce")
    invalid_count = int(frame[["record_date", "value"]].isna().any(axis=1).sum())
    frame = frame.dropna(subset=["record_date", "value"]).sort_values("record_date")
    duplicate_count = int(frame.duplicated(subset=["record_date"]).sum())
    frame = frame.drop_duplicates(subset=["record_date"], keep="last")

    start = frame["record_date"].min()
    end = frame["record_date"].max()
    expected = max(1, int((end - start).days) + 1)
    missing_count = max(0, expected - len(frame))
    coverage_rate = len(frame) / expected * 100

    values = frame["value"].astype(float)
    q1, q3 = values.quantile([0.25, 0.75])
    iqr = q3 - q1
    if iqr > 0:
        outlier_mask = (values < q1 - 3 * iqr) | (values > q3 + 3 * iqr)
        outlier_count = int(outlier_mask.sum())
    else:
        outlier_count = 0

    constant_days = 0
    if len(values) >= 7:
        groups = (values.ne(values.shift())).cumsum()
        constant_days = int(values.groupby(groups).size().max())

    penalties = min(45.0, (100.0 - coverage_rate) * 0.8)
    penalties += min(25.0, outlier_count / max(len(frame), 1) * 100)
    penalties += min(20.0, invalid_count * 2.0 + duplicate_count)
    if constant_days >= 14:
        penalties += min(15.0, constant_days / 10)
    score = max(0, round(100 - penalties))

    issues: list[str] = []
    if missing_count:
        issues.append(f"时间范围内缺少 {missing_count} 个日观测")
    if outlier_count:
        issues.append(f"发现 {outlier_count} 个统计异常点，建议结合测站记录复核")
    if invalid_count:
        issues.append(f"发现 {invalid_count} 条日期或数值无效记录")
    if duplicate_count:
        issues.append(f"发现 {duplicate_count} 条重复日期记录")
    if constant_days >= 14:
        issues.append(f"最长连续 {constant_days} 天数值不变，可能存在设备停报")
    if not issues:
        issues.append("未发现明显完整性或统计异常")

    status = "优" if score >= 90 else "良" if score >= 75 else "待复核" if score >= 60 else "不宜训练"
    return {
        "record_count": len(frame),
        "start_date": start.strftime("%Y-%m-%d"),
        "end_date": end.strftime("%Y-%m-%d"),
        "quality_score": score,
        "status": status,
        "missing_count": missing_count,
        "outlier_count": outlier_count,
        "duplicate_count": duplicate_count,
        "constant_days": constant_days,
        "coverage_rate": round(coverage_rate, 2),
        "mean": round(float(values.mean()), 3),
        "std": round(float(values.std(ddof=0)), 3),
        "minimum": round(float(values.min()), 3),
        "maximum": round(float(values.max()), 3),
        "issues": issues,
    }


def issues_as_dicts(issues: list[RowIssue]) -> list[dict]:
    return [asdict(item) for item in issues]

