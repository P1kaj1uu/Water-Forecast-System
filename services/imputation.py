"""缺测检测与插补服务。

原则：
- 插补只用于"预览"或"导出"，绝不把推算值写回原始观测表；
- 超过最大允许缺测长度的连续缺口会标记为"不可插补"；
- 提供交叉验证，量化不同插补方法的误差，辅助选择方法。
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from config import IMPUTATION_MAX_GAP

METHODS = {
    "linear": "线性插值",
    "time": "时间加权插值",
    "spline": "三次样条插值",
    "seasonal": "季节均值插补",
    "ffill": "前向填充",
}


@dataclass
class GapInfo:
    """一段连续缺测。"""
    start_date: str
    end_date: str
    length: int
    imputable: bool


def detect_missing(rows: list[dict], max_gap: int = IMPUTATION_MAX_GAP) -> dict:
    """检测序列中的缺测日期与连续缺测段。"""
    if not rows:
        raise ValueError("没有可用于检测的观测数据")
    frame = pd.DataFrame(rows)
    frame["record_date"] = pd.to_datetime(frame["record_date"], errors="coerce")
    frame = frame.dropna(subset=["record_date"])
    frame = frame.sort_values("record_date").drop_duplicates("record_date", keep="last")
    if frame.empty:
        raise ValueError("没有有效观测")

    start, end = frame["record_date"].min(), frame["record_date"].max()
    full_index = pd.date_range(start, end, freq="D")
    observed = set(frame["record_date"])
    missing_dates = [d for d in full_index if d not in observed]

    gaps: list[GapInfo] = []
    if missing_dates:
        # 把连续缺测日期分组成段
        groups: list[list[pd.Timestamp]] = []
        for d in missing_dates:
            if groups and (d - groups[-1][-1]).days == 1:
                groups[-1].append(d)
            else:
                groups.append([d])
        for g in groups:
            gaps.append(GapInfo(
                start_date=g[0].strftime("%Y-%m-%d"),
                end_date=g[-1].strftime("%Y-%m-%d"),
                length=len(g),
                imputable=len(g) <= max_gap,
            ))

    total_missing = len(missing_dates)
    span_days = (end - start).days + 1
    return {
        "start_date": start.strftime("%Y-%m-%d"),
        "end_date": end.strftime("%Y-%m-%d"),
        "observed_count": len(frame),
        "expected_count": span_days,
        "missing_count": total_missing,
        "coverage_rate": round(len(frame) / span_days * 100, 2),
        "gap_count": len(gaps),
        "imputable_count": sum(1 for g in gaps if g.imputable),
        "too_long_count": sum(1 for g in gaps if not g.imputable),
        "max_gap": max_gap,
        "gaps": [
            {"start_date": g.start_date, "end_date": g.end_date,
             "length": g.length, "imputable": g.imputable}
            for g in gaps
        ],
    }


def _build_series(rows: list[dict]) -> pd.Series:
    """构造规则日频序列（无插值）。"""
    frame = pd.DataFrame(rows)
    frame["record_date"] = pd.to_datetime(frame["record_date"], errors="coerce")
    frame["value"] = pd.to_numeric(frame["value"], errors="coerce")
    frame = frame.dropna(subset=["record_date", "value"])
    frame = frame.sort_values("record_date").drop_duplicates("record_date", keep="last")
    if frame.empty:
        raise ValueError("没有有效观测")
    series = frame.set_index("record_date")["value"].astype(float).asfreq("D")
    return series


def _impute_seasonal(series: pd.Series) -> pd.Series:
    """季节均值插补：用多年同期（同日±3天）均值填补缺测。"""
    filled = series.copy()
    frame = pd.DataFrame({"value": series})
    frame["month"] = frame.index.month
    frame["day"] = frame.index.day
    frame["dayofyear"] = frame.index.dayofyear
    # 用全部观测构造逐日基准（多年同日邻域均值）
    observed = frame[frame["value"].notna()]
    for idx in frame.index[frame["value"].isna()]:
        doy = idx.dayofyear
        # 同日 ±3 天窗口内的多年均值
        window = observed[
            (observed["dayofyear"] - doy).abs() <= 3
        ]
        if not window.empty and window["value"].notna().any():
            filled.loc[idx] = float(window["value"].mean())
        else:
            # 退化为全年均值
            filled.loc[idx] = float(observed["value"].mean())
    return filled


def impute_series(rows: list[dict], method: str = "linear",
                  max_gap: int = IMPUTATION_MAX_GAP) -> pd.Series:
    """对序列执行指定方法插补，返回完整日频序列。

    超过 max_gap 的连续缺测段保持 NaN（不可插补）。
    """
    if method not in METHODS:
        raise ValueError(f"未知插补方法：{method}")
    series = _build_series(rows)

    # 标记可插补的缺测位置
    missing = series.isna()
    if missing.any():
        groups = (missing != missing.shift()).cumsum()
        imputable_mask = pd.Series(False, index=series.index)
        for _, group_idx in series[missing].groupby(groups[missing]).groups.items():
            if len(group_idx) <= max_gap:
                imputable_mask.loc[group_idx] = True

        # 长缺口整体保持 NaN（不跨越长缺口插值）
        work = series.copy()
        work[missing & ~imputable_mask] = np.nan

        if method == "linear":
            filled = work.interpolate(method="linear", limit=max_gap)
        elif method == "time":
            filled = work.interpolate(method="time", limit=max_gap)
        elif method == "spline":
            filled = work.interpolate(method="spline", order=3, limit=max_gap)
        elif method == "seasonal":
            filled = _impute_seasonal(work)
        elif method == "ffill":
            filled = work.ffill(limit=max_gap).bfill(limit=max_gap)
        else:  # pragma: no cover
            filled = work

        # 只回填可插补位置
        series[imputable_mask] = filled[imputable_mask]

    return series


def preview_imputation(rows: list[dict], method: str = "linear",
                       max_gap: int = IMPUTATION_MAX_GAP) -> dict:
    """生成插补预览：缺测日期、插补值、插补后序列与质量统计。"""
    series = impute_series(rows, method, max_gap)
    filled_positions = series[series.notna()]
    observed_series = _build_series(rows)

    filled_items = []
    for idx in series.index:
        if pd.isna(observed_series.get(idx, np.nan)) and pd.notna(series.loc[idx]):
            filled_items.append({
                "date": idx.strftime("%Y-%m-%d"),
                "value": round(float(series.loc[idx]), 3),
            })

    full = [
        {"date": idx.strftime("%Y-%m-%d"),
         "value": round(float(series.loc[idx]), 3) if pd.notna(series.loc[idx]) else None,
         "is_filled": pd.isna(observed_series.get(idx, np.nan))}
        for idx in series.index
    ]
    remaining_nan = int(series.isna().sum())
    return {
        "method": method,
        "method_label": METHODS[method],
        "filled_count": len(filled_items),
        "remaining_missing": remaining_nan,
        "filled": filled_items,
        "series": full,
        "stats": {
            "mean": round(float(series.mean()), 3),
            "std": round(float(series.std(ddof=1)), 3),
            "min": round(float(series.min()), 3),
            "max": round(float(series.max()), 3),
        },
    }


def cross_validate(rows: list[dict], method: str = "linear",
                   holdout: int = 20, seed: int = 7) -> dict:
    """交叉验证：随机挖掉 holdout 个观测点，比较插补值与真实值。"""
    series = _build_series(rows)
    observed_idx = series[series.notna()].index
    if len(observed_idx) < holdout + 10:
        raise ValueError("观测数不足以进行交叉验证")

    rng = np.random.default_rng(seed)
    test_idx = rng.choice(observed_idx, size=holdout, replace=False)
    true_values = series.loc[test_idx].to_numpy(dtype=float)

    masked = series.copy()
    masked.loc[test_idx] = np.nan
    # 利用同方法插补
    imputed = _impute_single(masked, method)
    predicted = imputed.loc[test_idx].to_numpy(dtype=float)

    valid = np.isfinite(predicted) & np.isfinite(true_values)
    if valid.sum() == 0:
        raise ValueError("交叉验证无法生成有效插补值")
    pred_v, true_v = predicted[valid], true_values[valid]
    mae = float(np.mean(np.abs(pred_v - true_v)))
    rmse = float(np.sqrt(np.mean((pred_v - true_v) ** 2)))
    mape = float(np.mean(np.abs((pred_v - true_v) / np.where(np.abs(true_v) < 1e-9, 1, true_v)))) * 100
    return {
        "method": method,
        "method_label": METHODS[method],
        "holdout": int(valid.sum()),
        "mae": round(mae, 4),
        "rmse": round(rmse, 4),
        "mape": round(mape, 3),
        "samples": [
            {"date": pd.Timestamp(d).strftime("%Y-%m-%d"),
             "true_value": round(float(t), 3),
             "imputed": round(float(p), 3)}
            for d, t, p in zip(test_idx[valid], true_v, pred_v)
        ],
    }


def _impute_single(series: pd.Series, method: str) -> pd.Series:
    """对已有 NaN 的序列直接插补（内部使用）。"""
    if method == "linear":
        return series.interpolate(method="linear").bfill().ffill()
    if method == "time":
        return series.interpolate(method="time").bfill().ffill()
    if method == "spline":
        return series.interpolate(method="spline", order=3).bfill().ffill()
    if method == "seasonal":
        return _impute_seasonal(series)
    if method == "ffill":
        return series.ffill().bfill()
    raise ValueError(f"未知插补方法：{method}")


def compare_methods(rows: list[dict], holdout: int = 20) -> dict:
    """对比全部插补方法的交叉验证误差，推荐最优方法。"""
    results = []
    for method in METHODS:
        try:
            cv = cross_validate(rows, method, holdout)
            results.append({
                "method": method,
                "method_label": METHODS[method],
                "mae": cv["mae"],
                "rmse": cv["rmse"],
                "mape": cv["mape"],
                "samples": cv["samples"],
                "status": "success",
            })
        except Exception as exc:
            results.append({
                "method": method,
                "method_label": METHODS[method],
                "status": "failed",
                "message": str(exc),
            })
    successful = [r for r in results if r["status"] == "success"]
    best = None
    if successful:
        best = min(successful, key=lambda r: r["rmse"])
    return {
        "results": results,
        "best_method": best["method"] if best else None,
        "best_method_label": best["method_label"] if best else None,
        "holdout": holdout,
    }
