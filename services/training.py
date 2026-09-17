"""真实观测序列训练、时间回测和模型择优服务。"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Callable

import numpy as np
import pandas as pd

from models import (
    ForecastResult,
    forecast_holt_winters,
    forecast_naive,
    forecast_sarima,
)


MODEL_FUNCTIONS: dict[str, Callable[..., ForecastResult]] = {
    "sarima": forecast_sarima,
    "holt_winters": forecast_holt_winters,
    "naive": forecast_naive,
}

MODEL_LABELS = {
    "sarima": "SARIMA",
    "holt_winters": "Holt-Winters",
    "naive": "季节性基线",
}


@dataclass
class ModelMetrics:
    model_id: str
    model_name: str
    mae: float | None
    rmse: float | None
    mape: float | None
    nse: float | None
    sample_count: int
    status: str = "success"
    message: str = ""


@dataclass
class TrainingOutcome:
    selected_model: str
    selected_model_name: str
    metrics: list[dict]
    training_count: int
    validation_count: int
    train_start: str
    train_end: str
    validation_start: str
    validation_end: str


def prepare_observed_series(rows: list[dict]) -> pd.Series:
    """把数据库观测记录整理为规则日序列。

    训练时允许对短缺口做时间插值，但不把插值结果写回原始观测表。
    超过七天的连续缺测会拒绝训练，避免模型建立在大段推算值上。
    """
    if not rows:
        raise ValueError("没有可用于训练的观测数据")
    frame = pd.DataFrame(rows)
    frame["record_date"] = pd.to_datetime(frame["record_date"], errors="coerce")
    frame["value"] = pd.to_numeric(frame["value"], errors="coerce")
    frame = frame.dropna(subset=["record_date", "value"])
    frame = frame.sort_values("record_date").drop_duplicates("record_date", keep="last")
    if len(frame) < 30:
        raise ValueError("有效观测不足 30 条，无法进行可靠的时间回测")

    series = frame.set_index("record_date")["value"].astype(float).asfreq("D")
    missing = series.isna()
    if missing.any():
        groups = (missing != missing.shift()).cumsum()
        longest_gap = int(missing.groupby(groups).sum().max())
        if longest_gap > 7:
            raise ValueError(f"观测序列存在连续 {longest_gap} 天缺测，请补录或缩小训练范围")
        series = series.interpolate(method="time", limit=7, limit_direction="both")
    if series.isna().any():
        raise ValueError("观测序列仍有无法处理的缺测值")
    return series


def _metric_values(actual: np.ndarray, predicted: np.ndarray) -> tuple[float, float, float | None, float | None]:
    errors = actual - predicted
    mae = float(np.mean(np.abs(errors)))
    rmse = float(np.sqrt(np.mean(np.square(errors))))
    nonzero = np.abs(actual) > 1e-8
    mape = float(np.mean(np.abs(errors[nonzero] / actual[nonzero])) * 100) if nonzero.any() else None
    denominator = float(np.sum(np.square(actual - np.mean(actual))))
    nse = 1.0 - float(np.sum(np.square(errors))) / denominator if denominator > 1e-12 else None
    return mae, rmse, mape, nse


def determine_validation_size(length: int, requested: int | None = None) -> int:
    if requested is not None:
        return max(7, min(int(requested), max(7, length // 3)))
    return max(7, min(60, length // 5))


def evaluate_models(
    series: pd.Series,
    seasonal_periods: int,
    validation_days: int | None = None,
) -> TrainingOutcome:
    """按时间顺序留出末段数据，比较候选模型的真实预测误差。"""
    holdout = determine_validation_size(len(series), validation_days)
    train = series.iloc[:-holdout]
    validation = series.iloc[-holdout:]
    if len(train) < 20:
        raise ValueError("训练集过短，请增加历史观测数据")

    metrics: list[ModelMetrics] = []
    for model_id, forecast_function in MODEL_FUNCTIONS.items():
        try:
            result = forecast_function(
                train,
                periods=holdout,
                seasonal_periods=seasonal_periods,
                allow_fallback=False,
            )
            predicted = np.asarray(result.values, dtype=float)
            actual = validation.to_numpy(dtype=float)
            if len(predicted) != len(actual) or not np.isfinite(predicted).all():
                raise ValueError("模型返回的验证结果无效")
            mae, rmse, mape, nse = _metric_values(actual, predicted)
            metrics.append(ModelMetrics(
                model_id=model_id,
                model_name=MODEL_LABELS[model_id],
                mae=round(mae, 6),
                rmse=round(rmse, 6),
                mape=round(mape, 4) if mape is not None else None,
                nse=round(nse, 6) if nse is not None else None,
                sample_count=holdout,
            ))
        except Exception as exc:
            metrics.append(ModelMetrics(
                model_id=model_id,
                model_name=MODEL_LABELS[model_id],
                mae=None,
                rmse=None,
                mape=None,
                nse=None,
                sample_count=holdout,
                status="failed",
                message=str(exc),
            ))

    successful = [
        item for item in metrics
        if item.status == "success"
        and item.rmse is not None
        and np.isfinite(item.rmse)
    ]
    if not successful:
        messages = "；".join(item.message for item in metrics if item.message)
        raise ValueError(f"候选模型均未通过回测：{messages}")
    best = min(successful, key=lambda item: (item.rmse, item.mae))

    return TrainingOutcome(
        selected_model=best.model_id,
        selected_model_name=best.model_name,
        metrics=[asdict(item) for item in metrics],
        training_count=len(train),
        validation_count=len(validation),
        train_start=train.index[0].strftime("%Y-%m-%d"),
        train_end=train.index[-1].strftime("%Y-%m-%d"),
        validation_start=validation.index[0].strftime("%Y-%m-%d"),
        validation_end=validation.index[-1].strftime("%Y-%m-%d"),
    )


def train_and_forecast(
    series: pd.Series,
    model_id: str,
    periods: int,
    seasonal_periods: int,
) -> ForecastResult:
    if model_id not in MODEL_FUNCTIONS:
        raise ValueError("未知预测模型")
    return MODEL_FUNCTIONS[model_id](
        series,
        periods=periods,
        seasonal_periods=seasonal_periods,
        allow_fallback=False,
    )


def run_training_pipeline(
    rows: list[dict],
    requested_model: str,
    periods: int,
    seasonal_periods: int,
    validation_days: int | None = None,
) -> tuple[ForecastResult, TrainingOutcome]:
    series = prepare_observed_series(rows)
    evaluation = evaluate_models(series, seasonal_periods, validation_days)
    selected = evaluation.selected_model if requested_model == "auto" else requested_model

    matching = [
        item for item in evaluation.metrics
        if item["model_id"] == selected and item["status"] == "success"
    ]
    if not matching:
        raise ValueError(f"指定模型 {MODEL_LABELS.get(selected, selected)} 未通过留出集回测")

    result = train_and_forecast(series, selected, periods, seasonal_periods)
    return result, evaluation
