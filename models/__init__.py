"""
水利预测模型模块

提供多种预测方法：
1. SARIMA — 季节性差分自回归移动平均模型（强 seasonal 数据首选）
2. Holt-Winters — 指数平滑（快速基线）
3. Moving Average — 移动平均基线
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass
class ForecastResult:
    """预测结果封装"""
    values: list[float]           # 预测值列表
    lower_bound: list[float]      # 置信下限 (95%)
    upper_bound: list[float]      # 置信上限 (95%)
    model_name: str               # 使用的模型名称
    dates: list[str]              # 预测日期字符串列表


def _ensure_series(data: pd.Series) -> pd.Series:
    """确保输入的 Series 有 datetime index 且不含 NaN"""
    s = data.copy()
    if not isinstance(s.index, pd.DatetimeIndex):
        raise ValueError("训练序列必须使用日期索引")
    s = s.sort_index()
    s = s[~s.index.duplicated(keep="last")]
    if not np.isfinite(s.astype(float)).all():
        raise ValueError("训练序列包含无效数值")
    inferred = pd.infer_freq(s.index) if len(s) >= 3 else None
    if inferred:
        s = s.asfreq(inferred)
    s = s.astype(float).ffill().bfill().dropna()
    if s.empty:
        raise ValueError("训练序列为空")
    return s


def forecast_naive(
    data: pd.Series,
    periods: int = 30,
    seasonal_periods: int = 365,
    allow_fallback: bool = True,
) -> ForecastResult:
    """
    最简季节性基线：用上一周期的值作为预测。
    适合作为参照下限，或数据极短时的兜底。
    """
    s = _ensure_series(data)
    model_name = "Naive Seasonal"

    seasonal = max(2, min(int(seasonal_periods), len(s)))
    if len(s) < seasonal_periods:
        # 数据不足一个周期，退化为最后值重复
        last_val = float(s.iloc[-1])
        values = [last_val] * periods
        residuals = s.diff().dropna().values
        std_err = float(np.std(residuals)) if len(residuals) > 1 else last_val * 0.1
    else:
        # 取上一个季节周期的值循环填充
        cycle = s.iloc[-seasonal:].values
        values = [float(cycle[i % len(cycle)]) for i in range(periods)]
        residuals = s.diff(seasonal).dropna().values
        std_err = float(np.std(residuals)) if len(residuals) > 1 else float(np.std(s)) * 0.1

    z = 1.96  # 95% CI
    lower = [v - z * std_err for v in values]
    upper = [v + z * std_err for v in values]

    last_date = s.index[-1]
    dates = pd.date_range(start=last_date + pd.Timedelta(days=1), periods=periods).strftime("%Y-%m-%d").tolist()

    return ForecastResult(values=values, lower_bound=lower, upper_bound=upper,
                          model_name=model_name, dates=dates)


def forecast_holt_winters(
    data: pd.Series,
    periods: int = 30,
    seasonal_periods: int = 365,
    allow_fallback: bool = True,
) -> ForecastResult:
    """
    Holt-Winters 指数平滑（加法季节）。
    比 naive 好，适合无明显趋势/突变的数据。
    当 statsmodels 的 ExponentialSmoothing 可用时使用。
    """
    try:
        from statsmodels.tsa.holtwinters import ExponentialSmoothing
    except ImportError:
        if allow_fallback:
            return forecast_naive(data, periods, seasonal_periods)
        raise RuntimeError("未安装 statsmodels，无法训练 Holt-Winters")

    s = _ensure_series(data)
    model_name = "Holt-Winters"

    if len(s) < 2 * seasonal_periods:
        if allow_fallback:
            return forecast_naive(data, periods, seasonal_periods)
        raise ValueError(f"Holt-Winters 至少需要 {2 * seasonal_periods} 条观测")

    try:
        model = ExponentialSmoothing(
            s,
            trend="add",
            seasonal="add",
            seasonal_periods=min(seasonal_periods, len(s) // 2),
            initialization_method="estimated",
        )
        fitted = model.fit()
        forecast = fitted.forecast(periods)

        values = forecast.ffill().tolist()
        # 残差标准差
        residuals = fitted.resid
        std_err = float(np.std(residuals)) if len(residuals) > 1 else float(np.std(s)) * 0.05
        z = 1.96
        lower = [v - z * std_err for v in values]
        upper = [v + z * std_err for v in values]

        # 防止下界为负（水文数据非负）
        lower = [max(0, v) for v in lower]

        last_date = s.index[-1]
        dates = pd.date_range(start=last_date + pd.Timedelta(days=1), periods=periods).strftime("%Y-%m-%d").tolist()

        return ForecastResult(values=values, lower_bound=lower, upper_bound=upper,
                              model_name=model_name, dates=dates)
    except Exception:
        if allow_fallback:
            return forecast_naive(data, periods, seasonal_periods)
        raise


def forecast_sarima(
    data: pd.Series,
    periods: int = 30,
    seasonal_periods: int = 365,
    allow_fallback: bool = True,
) -> ForecastResult:
    """
    SARIMA 模型。
    水利数据（径流/水位/降水）通常具有年周期性，SARIMA 是经典方法。
    """
    try:
        from statsmodels.tsa.statespace.sarimax import SARIMAX
    except ImportError:
        if allow_fallback:
            return forecast_holt_winters(data, periods, seasonal_periods)
        raise RuntimeError("未安装 statsmodels，无法训练 SARIMA")

    s = _ensure_series(data)
    model_name = "SARIMA"

    if len(s) < 60:
        if allow_fallback:
            return forecast_holt_winters(data, periods, seasonal_periods)
        raise ValueError("SARIMA 至少需要 60 条连续观测")

    # 自适应阶数：根据数据长度决定季节差分周期
    sp = seasonal_periods
    if sp > len(s) // 3:
        sp = max(12, len(s) // 4)

    try:
        # 使用 auto-detected 或保守的 (1,1,1)(1,1,1,sp)
        model = SARIMAX(
            s,
            order=(1, 1, 1),
            seasonal_order=(1, 1, 1, sp),
            enforce_stationarity=False,
            enforce_invertibility=False,
            measurement_error=True,
        )
        fitted = model.fit(disp=False, maxiter=200)
        forecast_result = fitted.get_forecast(steps=periods)

        values = forecast_result.predicted_mean.tolist()
        ci = forecast_result.conf_int(alpha=0.05)

        lower = ci.iloc[:, 0].tolist() if isinstance(ci, pd.DataFrame) else [v - float(np.std(fitted.resid)) * 1.96 for v in values]
        upper = ci.iloc[:, 1].tolist() if isinstance(ci, pd.DataFrame) else [v + float(np.std(fitted.resid)) * 1.96 for v in values]

        lower = [max(0, v) for v in lower]

        last_date = s.index[-1]
        dates = pd.date_range(start=last_date + pd.Timedelta(days=1), periods=periods).strftime("%Y-%m-%d").tolist()

        return ForecastResult(values=values, lower_bound=lower, upper_bound=upper,
                              model_name=model_name, dates=dates)
    except Exception:
        if allow_fallback:
            return forecast_holt_winters(data, periods, seasonal_periods)
        raise


def forecast_auto(
    data: pd.Series,
    periods: int = 30,
    seasonal_periods: int = 365,
) -> ForecastResult:
    """
    自动选择最佳模型：SARIMA > Holt-Winters > Naive
    按模型复杂度降序尝试，捕获异常则降级。
    """
    result = forecast_sarima(data, periods, seasonal_periods)
    if result.model_name == "SARIMA":
        return result
    result = forecast_holt_winters(data, periods, seasonal_periods)
    if result.model_name == "Holt-Winters":
        return result
    return forecast_naive(data, periods, seasonal_periods)
