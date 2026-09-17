"""多模型集成预测服务。

把 SARIMA / Holt-Winters / 季节性基线 的预测按不同策略组合：
- 等权平均：简单稳健
- 中位数：抗离群
- 按回测 MAE/RMSE 反比加权：误差小的模型权重更大
- 回测最优：只取单一最优模型

集成区间由成员预测的离散程度估计（均值 ± 1.96·成员标准差）。
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from models import (
    ForecastResult,
    forecast_holt_winters,
    forecast_naive,
    forecast_sarima,
)
from services.training import evaluate_models, prepare_observed_series

MEMBER_MODELS = {
    "sarima": "SARIMA",
    "holt_winters": "Holt-Winters",
    "naive": "季节性基线",
}

MODE_LABELS = {
    "equal": "等权平均",
    "median": "中位数",
    "inverse_mae": "按 MAE 反比加权",
    "inverse_rmse": "按 RMSE 反比加权",
    "best": "回测最优",
}


def build_member_forecasts(series: pd.Series, periods: int,
                           seasonal_periods: int) -> dict[str, ForecastResult | None]:
    """让每个候选模型都生成预测（失败则置 None）。"""
    members: dict[str, ForecastResult | None] = {}
    funcs = {
        "sarima": forecast_sarima,
        "holt_winters": forecast_holt_winters,
        "naive": forecast_naive,
    }
    for model_id, func in funcs.items():
        try:
            members[model_id] = func(
                series, periods=periods,
                seasonal_periods=seasonal_periods,
                allow_fallback=False,
            )
        except Exception:
            members[model_id] = None
    return members


def _weights_from_metrics(metrics: list[dict], metric_key: str) -> dict[str, float]:
    """按回测指标反比加权。"""
    err = {}
    for m in metrics:
        if m["status"] == "success" and m.get(metric_key) is not None:
            err[m["model_id"]] = float(m[metric_key])
    if not err:
        return {}
    # 反比 + 归一化
    inv = {k: 1.0 / max(v, 1e-9) for k, v in err.items()}
    total = sum(inv.values())
    return {k: v / total for k, v in inv.items()}


def combine_ensemble(members: dict[str, ForecastResult],
                     mode: str,
                     metrics: list[dict] | None = None) -> tuple[list[float], dict[str, float]]:
    """按模式组合成员预测，返回（组合值序列，权重表）。"""
    if not members:
        raise ValueError("没有可用的成员模型预测")
    arrays = {mid: np.asarray(r.values, dtype=float) for mid, r in members.items()}
    length = len(next(iter(arrays.values())))
    for arr in arrays.values():
        if len(arr) != length:
            raise ValueError("成员模型预测长度不一致")

    weights: dict[str, float] = {}
    if mode == "equal":
        weights = {mid: 1.0 / len(arrays) for mid in arrays}
        combined = np.mean(list(arrays.values()), axis=0)
    elif mode == "median":
        weights = {mid: 1.0 / len(arrays) for mid in arrays}
        combined = np.median(list(arrays.values()), axis=0)
    elif mode in ("inverse_mae", "inverse_rmse"):
        metric_key = "mae" if mode == "inverse_mae" else "rmse"
        weights = _weights_from_metrics(metrics or [], metric_key)
        # 未纳入权重的模型按等权补充
        missing = set(arrays) - set(weights)
        if missing:
            remainder = 1.0 - sum(weights.values())
            if remainder > 0:
                for mid in missing:
                    weights[mid] = remainder / len(missing)
        if not weights:
            weights = {mid: 1.0 / len(arrays) for mid in arrays}
        combined = sum(weights[mid] * arrays[mid] for mid in arrays)
    elif mode == "best":
        if not metrics:
            raise ValueError("best 模式需要回测指标")
        success = [m for m in metrics if m["status"] == "success" and m.get("rmse") is not None]
        if not success:
            raise ValueError("没有通过回测的模型")
        best_id = min(success, key=lambda m: m["rmse"])["model_id"]
        if best_id not in arrays:
            raise ValueError(f"回测最优模型 {best_id} 没有可用预测")
        weights = {best_id: 1.0}
        combined = arrays[best_id]
    else:
        raise ValueError(f"未知集成模式：{mode}")

    return combined.tolist(), weights


def ensemble_forecast(rows: list[dict], periods: int, weight_mode: str,
                      seasonal_periods: int = 7) -> dict:
    """完整集成预测流程：回测 → 成员预测 → 组合 → 区间。"""
    if weight_mode not in MODE_LABELS:
        raise ValueError(f"未知集成模式：{weight_mode}")
    series = prepare_observed_series(rows)
    evaluation = evaluate_models(series, seasonal_periods)

    members = build_member_forecasts(series, periods, seasonal_periods)
    available = {mid: r for mid, r in members.items() if r is not None}
    if not available:
        raise ValueError("所有候选模型均预测失败")

    combined, weights = combine_ensemble(available, weight_mode, evaluation.metrics)

    # 成员离散度 → 集成区间
    member_arrays = [np.asarray(r.values, dtype=float) for r in available.values()]
    member_std = np.std(member_arrays, axis=0)
    base_error = np.std(series.diff().dropna()) if len(series) > 1 else 0.0
    spread = np.sqrt(member_std ** 2 + (0.15 * base_error) ** 2)
    z = 1.96
    lower = [max(0.0, v - z * s) for v, s in zip(combined, spread)]
    upper = [v + z * s for v, s in zip(combined, spread)]

    dates = pd.date_range(
        start=series.index[-1] + pd.Timedelta(days=1),
        periods=periods,
    ).strftime("%Y-%m-%d").tolist()

    # 成员预测详情（用于前端叠加展示）
    member_details = {
        mid: {
            "label": MEMBER_MODELS[mid],
            "values": [round(float(v), 2) for v in r.values],
            "weights": round(weights.get(mid, 0.0), 4),
        }
        for mid, r in available.items()
    }

    metrics = [
        {"model_id": m["model_id"], "model_name": m["model_name"],
         "mae": m["mae"], "rmse": m["rmse"], "mape": m["mape"],
         "nse": m["nse"], "status": m["status"]}
        for m in evaluation.metrics
    ]

    return {
        "weight_mode": weight_mode,
        "weight_mode_label": MODE_LABELS[weight_mode],
        "selected_model": evaluation.selected_model,
        "selected_model_name": evaluation.selected_model_name,
        "weights": {k: round(v, 4) for k, v in weights.items()},
        "dates": dates,
        "values": [round(float(v), 2) for v in combined],
        "lower_bound": [round(float(v), 2) for v in lower],
        "upper_bound": [round(float(v), 2) for v in upper],
        "members": member_details,
        "metrics": metrics,
        "training_count": evaluation.training_count,
        "validation_count": evaluation.validation_count,
        "train_start": evaluation.train_start,
        "train_end": evaluation.train_end,
        "validation_start": evaluation.validation_start,
        "validation_end": evaluation.validation_end,
        "history_dates": [r["record_date"] for r in rows],
        "history_values": [round(float(r["value"]), 2) for r in rows],
    }
