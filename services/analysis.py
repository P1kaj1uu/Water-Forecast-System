"""水文统计分析服务。

提供面向水文业务的专业分析方法：
1. 描述性统计（含变差系数 Cv、偏度 Cs、峰度 Ck 等水文特征值）
2. Mann-Kendall 趋势检验与 Sen's slope 斜率估计
3. 季节特征剖面（多年逐月均值与变率）
4. 年极值序列与皮尔逊III型频率曲线（重现期设计值）
5. 异常点检测（Z-score / IQR / 3σ）
6. 水位-流量关系曲线拟合（幂函数）
7. Hurst 指数（R/S 重标极差）与自相关分析
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional

import numpy as np
import pandas as pd
from scipy import stats


def _prepare_frame(rows: list[dict]) -> pd.DataFrame:
    """把观测记录整理为干净的 DataFrame。"""
    if not rows:
        raise ValueError("没有可用于分析的观测数据")
    frame = pd.DataFrame(rows)
    frame["record_date"] = pd.to_datetime(frame["record_date"], errors="coerce")
    frame["value"] = pd.to_numeric(frame["value"], errors="coerce")
    frame = frame.dropna(subset=["record_date", "value"])
    frame = frame.sort_values("record_date").drop_duplicates("record_date", keep="last")
    if frame.empty:
        raise ValueError("有效观测为空")
    return frame


# ======================================================================
# 1. 描述性统计
# ======================================================================

def describe_series(rows: list[dict]) -> dict:
    """水文序列描述统计与特征值。"""
    frame = _prepare_frame(rows)
    values = frame["value"].astype(float)
    n = len(values)
    if n == 0:
        raise ValueError("无有效观测")
    mean = float(values.mean())
    std = float(values.std(ddof=1)) if n > 1 else 0.0
    cv = std / mean if mean > 1e-12 else None          # 变差系数
    # 偏度（样本无偏估计）
    if n > 2:
        cs = float(stats.skew(values, bias=False))
    else:
        cs = None
    # 峰度（超额峰度，无偏）
    if n > 3:
        ck = float(stats.kurtosis(values, bias=False))
    else:
        ck = None
    q = values.quantile([0.05, 0.25, 0.5, 0.75, 0.95])
    return {
        "count": n,
        "start_date": frame["record_date"].min().strftime("%Y-%m-%d"),
        "end_date": frame["record_date"].max().strftime("%Y-%m-%d"),
        "mean": round(mean, 3),
        "std": round(std, 3),
        "cv": round(cv, 4) if cv is not None else None,
        "skewness": round(cs, 4) if cs is not None else None,
        "kurtosis": round(ck, 4) if ck is not None else None,
        "median": round(float(q[0.5]), 3),
        "q05": round(float(q[0.05]), 3),
        "q25": round(float(q[0.25]), 3),
        "q75": round(float(q[0.75]), 3),
        "q95": round(float(q[0.95]), 3),
        "minimum": round(float(values.min()), 3),
        "maximum": round(float(values.max()), 3),
        "range": round(float(values.max() - values.min()), 3),
        "sum": round(float(values.sum()), 3),
    }


# ======================================================================
# 2. Mann-Kendall 趋势检验
# ======================================================================

def mann_kendall(values: np.ndarray, significance: float = 0.05) -> dict:
    """Mann-Kendall 趋势检验（含结修正）。

    返回 tau、检验统计量 Z、双侧 p 值以及趋势判定结果。
    """
    values = np.asarray(values, dtype=float)
    values = values[np.isfinite(values)]
    n = len(values)
    if n < 4:
        raise ValueError("趋势检验至少需要 4 个观测值")

    s = 0
    for i in range(n - 1):
        s += int(np.sum(np.sign(values[i + 1:] - values[i])))

    # 结修正
    unique, counts = np.unique(values, return_counts=True)
    ties = counts[counts > 1]
    tie_correction = sum(t * (t - 1) * (2 * t + 5) for t in ties)

    var_s = (n * (n - 1) * (2 * n + 5) - tie_correction) / 18.0
    if var_s <= 0:
        raise ValueError("方差计算异常，无法检验")

    if s > 0:
        z = (s - 1) / math.sqrt(var_s)
    elif s < 0:
        z = (s + 1) / math.sqrt(var_s)
    else:
        z = 0.0

    p_value = 2.0 * (1.0 - stats.norm.cdf(abs(z)))
    if p_value < significance:
        if z > 0:
            trend = "上升趋势显著"
        elif z < 0:
            trend = "下降趋势显著"
        else:
            trend = "无明显趋势"
    else:
        trend = "上升" if z > 0 else "下降" if z < 0 else "无明显趋势"
        trend += "（不显著）"

    return {
        "n": n,
        "s": int(s),
        "tau": round(float(stats.kendalltau(values, np.arange(n)).statistic), 4),
        "z": round(float(z), 4),
        "p_value": round(float(p_value), 6),
        "significant": bool(p_value < significance),
        "direction": "上升" if z > 0 else "下降" if z < 0 else "平稳",
        "trend": trend,
    }


def sen_slope(values: np.ndarray) -> dict:
    """Sen's slope 稳健斜率估计（单位/时间步，并折算为年）。"""
    values = np.asarray(values, dtype=float)
    values = values[np.isfinite(values)]
    n = len(values)
    if n < 2:
        raise ValueError("至少需要 2 个观测")
    slopes = []
    for i in range(n - 1):
        for j in range(i + 1, n):
            denom = j - i
            if denom > 0:
                slopes.append((values[j] - values[i]) / denom)
    median_slope = float(np.median(slopes)) if slopes else 0.0
    return {
        "slope_per_step": round(median_slope, 6),
        "slope_per_year": round(median_slope * 365.0, 6),
        "pair_count": len(slopes),
    }


def trend_analysis(rows: list[dict], significance: float = 0.05) -> dict:
    """对观测序列执行完整的趋势分析。"""
    frame = _prepare_frame(rows)
    values = frame["value"].astype(float).to_numpy()
    mk = mann_kendall(values, significance)
    slope = sen_slope(values)
    # 年尺度聚合（若跨多年）
    yearly = frame.set_index("record_date")["value"].resample("YE").mean().dropna()
    years = [idx.year for idx in yearly.index]
    yearly_values = yearly.to_numpy()
    yearly_slope = None
    if len(yearly_values) >= 2:
        ly = [float(v) for v in yearly_values]
        yearly_slope = round((ly[-1] - ly[0]) / max(1, years[-1] - years[0]), 4)
    return {
        "significance_level": significance,
        "mann_kendall": mk,
        "sen_slope": slope,
        "yearly": {
            "years": years,
            "values": [round(float(v), 3) for v in yearly_values],
            "annual_change": yearly_slope,
        },
        "message": _trend_message(mk, slope, yearly_slope),
    }


def _trend_message(mk: dict, slope: dict, yearly_slope: Optional[float]) -> str:
    parts = [
        f"Mann-Kendall 检验 Z={mk['z']:.2f}，p={mk['p_value']:.4f}，"
        f"判定为「{mk['trend']}」"
    ]
    if slope["slope_per_year"] != 0:
        parts.append(f"Sen 斜率 {slope['slope_per_year']:.4f}/年")
    if yearly_slope is not None:
        parts.append(f"年均变化 {yearly_slope:+.4f}")
    return "；".join(parts)


# ======================================================================
# 3. 季节特征剖面
# ======================================================================

def seasonal_profile(rows: list[dict]) -> dict:
    """多年逐月气候特征：月均值、月变率、月极值。"""
    frame = _prepare_frame(rows)
    frame["month"] = frame["record_date"].dt.month
    grouped = frame.groupby("month")["value"]
    result = []
    for month in range(1, 13):
        values = grouped.get_group(month) if month in grouped.groups else pd.Series(dtype=float)
        if values.empty:
            result.append({"month": month, "count": 0})
            continue
        mean = float(values.mean())
        std = float(values.std(ddof=1)) if len(values) > 1 else 0.0
        result.append({
            "month": month,
            "count": int(len(values)),
            "mean": round(mean, 3),
            "std": round(std, 3),
            "cv": round(std / mean, 4) if mean > 1e-12 else None,
            "min": round(float(values.min()), 3),
            "max": round(float(values.max()), 3),
        })
    yearly_mean = float(frame["value"].mean())
    return {
        "months": result,
        "yearly_mean": round(yearly_mean, 3),
        "peak_month": max(
            (m for m in result if m.get("count")),
            key=lambda m: m["mean"], default=None,
        ),
        "trough_month": min(
            (m for m in result if m.get("count")),
            key=lambda m: m["mean"], default=None,
        ),
    }


# ======================================================================
# 4. 年极值与皮尔逊III型频率分析
# ======================================================================

def annual_extremes(rows: list[dict], extreme: str = "max") -> list[dict]:
    """提取年最大/最小序列。"""
    frame = _prepare_frame(rows)
    frame["year"] = frame["record_date"].dt.year
    result = []
    for year, group in frame.groupby("year"):
        series = group["value"].dropna()
        if series.empty:
            continue
        if extreme == "max":
            row = group.loc[series.idxmax()]
            value = float(series.max())
        else:
            row = group.loc[series.idxmin()]
            value = float(series.min())
        result.append({
            "year": int(year),
            "value": round(value, 3),
            "date": str(row["record_date"].date()),
        })
    result.sort(key=lambda r: r["year"])
    return result


def _wilson_hilferty_phi(cs: float, freq: np.ndarray) -> np.ndarray:
    """用 Wilson-Hilferty 变换近似 P-III 离均系数 Φ。

    频率 P 对应的标准正态分位 z 代入：
        Φ ≈ (2/Cs)·[(1 + Cs·z/6 − Cs²/36)³ − 1]
    Cs=0 时退化为正态（Φ=z）。
    """
    z = stats.norm.ppf(freq)
    if abs(cs) < 1e-8:
        return z
    inner = 1.0 + cs * z / 6.0 - cs * cs / 36.0
    return (2.0 / cs) * (np.power(inner, 3.0) - 1.0)


def frequency_analysis(rows: list[dict], return_periods: list[int],
                       extreme: str = "max") -> dict:
    """皮尔逊III型频率分析。

    步骤：
    1. 提取年极值序列，按 Weibull 公式计算经验频率 P = m/(n+1)
    2. 由样本均值、Cv、Cs 估计 P-III 分布参数
    3. 用 Wilson-Hilferty 近似计算理论频率曲线与重现期设计值
    """
    extremes = annual_extremes(rows, extreme)
    if len(extremes) < 5:
        raise ValueError("频率分析至少需要 5 年的年极值序列")

    values = np.array([r["value"] for r in extremes], dtype=float)
    n = len(values)
    mean = float(values.mean())
    std = float(values.std(ddof=1)) if n > 1 else 0.0
    cv = std / mean if mean > 1e-12 else 0.0
    # 偏度估计：样本偏度与水文规范 Cs≈2Cv 的经验结合
    sample_cs = float(stats.skew(values, bias=True)) if n > 2 else 0.0
    if extreme == "max":
        # 洪水频率分析：年最大序列应呈正偏，Cs 至少取 2·Cv
        cs = max(sample_cs, 2.0 * cv)
    else:
        # 枯水频率分析：允许负偏（左尾长，越稀遇的枯水越低）
        cs = sample_cs if abs(sample_cs) > 1e-8 else -2.0 * cv

    # 经验频率（Weibull 公式）
    # max：按值从大到小排频，F_emp = 1 − m/(n+1)（最大值对应最高累积频率）
    # min：按值从小到大排频，F_emp = m/(n+1)（最小值对应最低累积频率）
    sorted_vals = np.sort(values)
    ranks = np.arange(1, n + 1)
    if extreme == "max":
        emp_freq = 1.0 - ranks / (n + 1)      # 累积频率 F
        exceed_freq = ranks / (n + 1)         # 超过概率
    else:
        emp_freq = ranks / (n + 1)
        exceed_freq = 1.0 - ranks / (n + 1)

    # 理论频率曲线：横轴为累积频率 F（0.001~0.999）
    theory_f = np.concatenate([
        np.linspace(0.999, 0.05, 60),
        np.linspace(0.049, 0.001, 40),
    ])
    phi = _wilson_hilferty_phi(cs, theory_f)
    theory_values = mean * (1.0 + cv * phi)
    theory_values = np.maximum(theory_values, 0.0)
    theory_exceed = 1.0 - theory_f

    # 重现期设计值
    designs = []
    for t in return_periods:
        if extreme == "max":
            f = 1.0 - 1.0 / t
        else:
            f = 1.0 / t
        phi_t = _wilson_hilferty_phi(cs, np.array([f]))[0]
        design = mean * (1.0 + cv * phi_t)
        designs.append({
            "return_period": t,
            "frequency": round(float(1.0 - f), 6),   # 超过概率
            "design_value": round(float(max(design, 0.0)), 3),
        })

    return {
        "extreme": extreme,
        "sample_size": n,
        "mean": round(mean, 3),
        "std": round(std, 3),
        "cv": round(cv, 4),
        "cs": round(cs, 4),
        "empirical": [
            {"year": r["year"], "value": r["value"],
             "frequency": round(float(f), 4),
             "exceed_frequency": round(float(e), 4)}
            for r, f, e in zip(extremes, emp_freq, exceed_freq)
        ],
        "theory": {
            "frequencies": [round(float(p), 6) for p in theory_exceed],
            "values": [round(float(v), 3) for v in theory_values],
        },
        "designs": designs,
        "years": [r["year"] for r in extremes],
    }


# ======================================================================
# 5. 异常检测
# ======================================================================

def anomaly_detection(rows: list[dict], method: str = "iqr") -> dict:
    """基于统计方法的异常点检测。

    method:
      - iqr   : 四分位距法（阈值 1.5·IQR）
      - zscore: Z-score 法（阈值 3）
      - sigma3: 3σ 法
    """
    frame = _prepare_frame(rows)
    values = frame["value"].astype(float)
    n = len(values)
    mean = float(values.mean())
    std = float(values.std(ddof=1)) if n > 1 else 0.0

    if method == "iqr":
        q1, q3 = values.quantile([0.25, 0.75])
        iqr = q3 - q1
        lower, upper = q1 - 1.5 * iqr, q3 + 1.5 * iqr
        label_low, label_high = "低于下须", "高于上须"
        threshold_desc = f"下界 {lower:.3f}，上界 {upper:.3f}（1.5·IQR）"
    elif method == "zscore":
        zs = (values - mean) / std if std > 1e-12 else pd.Series(0.0, index=values.index)
        lower, upper = mean - 3 * std, mean + 3 * std
        label_low, label_high = "显著偏低", "显著偏高"
        threshold_desc = f"|Z| > 3（均值 ± 3σ）"
    else:  # sigma3
        lower, upper = mean - 3 * std, mean + 3 * std
        label_low, label_high = "低于 3σ 下界", "高于 3σ 上界"
        threshold_desc = f"均值 ± 3σ = [{lower:.3f}, {upper:.3f}]"

    anomalies = []
    for idx, row in frame.iterrows():
        val = float(row["value"])
        if val < lower:
            anomalies.append({
                "date": str(row["record_date"].date()),
                "value": round(val, 3),
                "kind": "low",
                "label": label_low,
            })
        elif val > upper:
            anomalies.append({
                "date": str(row["record_date"].date()),
                "value": round(val, 3),
                "kind": "high",
                "label": label_high,
            })

    return {
        "method": method,
        "threshold_desc": threshold_desc,
        "mean": round(mean, 3),
        "std": round(std, 3),
        "count": len(anomalies),
        "rate": round(len(anomalies) / n * 100, 2) if n else 0.0,
        "anomalies": anomalies,
    }


# ======================================================================
# 6. 水位-流量关系曲线
# ======================================================================

def rating_curve(flow_rows: list[dict], level_rows: list[dict]) -> dict:
    """水位-流量关系（幂函数 Q = a·(H−H0)^b）拟合。

    对实测水位与流量同日配对，取对数做线性回归估计 a、b。
    """
    if not flow_rows or not level_rows:
        raise ValueError("水位与流量观测均不能为空")
    flow = _prepare_frame(flow_rows)[["record_date", "value"]]
    level = _prepare_frame(level_rows)[["record_date", "value"]]
    merged = pd.merge(
        level.rename(columns={"value": "level"}),
        flow.rename(columns={"value": "flow"}),
        on="record_date", how="inner",
    ).dropna()
    if len(merged) < 5:
        raise ValueError("水位与流量同日配对样本不足 5 个，无法拟合")

    h = merged["level"].astype(float).to_numpy()
    q = merged["flow"].astype(float).to_numpy()
    if (q <= 0).any():
        raise ValueError("流量序列包含非正值，无法取对数拟合")

    # 用最小二乘网格搜索基准水位 H0，使 log Q 对 log(H−H0) 拟合最优
    h0_candidates = np.linspace(float(h.min()) - 1.0, float(h.min()) - 0.01, 40)
    best = None
    for h0 in h0_candidates:
        x = np.log(h - h0)
        y = np.log(q)
        if not np.isfinite(x).all():
            continue
        slope, intercept, r_value, _, _ = stats.linregress(x, y)
        if best is None or r_value ** 2 > best[0]:
            best = (r_value ** 2, slope, intercept, h0)
    if best is None:
        raise ValueError("水位-流量关系拟合失败")
    _, b, log_a, h0 = best
    a = math.exp(log_a)

    fitted_q = a * np.maximum(h - h0, 1e-6) ** b
    residual = np.log(q) - np.log(fitted_q)
    rmse = float(np.sqrt(np.mean(residual ** 2)))
    nash = 1.0 - float(np.sum((q - fitted_q) ** 2) / np.sum((q - q.mean()) ** 2))

    # 按流量分级的查算表
    levels_out = np.linspace(float(h.min()), float(h.max()), 30)
    table = [
        {"level": round(float(lv), 2),
         "flow": round(float(a * max(lv - h0, 1e-6) ** b), 3)}
        for lv in levels_out
    ]

    return {
        "a": round(a, 6),
        "b": round(float(b), 4),
        "h0": round(float(h0), 3),
        "r2": round(float(best[0]), 4),
        "rmse_log": round(rmse, 4),
        "nse": round(nash, 4),
        "pair_count": int(len(merged)),
        "pairs": [
            {"date": str(r["record_date"].date()),
             "level": round(float(r["level"]), 2),
             "flow": round(float(r["flow"]), 2)}
            for r in merged.head(200).to_dict("records")
        ],
        "table": table,
        "formula": f"Q = {a:.4f} × (H − {h0:.3f})^{b:.3f}",
    }


# ======================================================================
# 7. Hurst 指数与自相关
# ======================================================================

def hurst_exponent(values: np.ndarray) -> float:
    """R/S 重标极差法估计 Hurst 指数（0.5=随机，>0.5=长记忆）。"""
    values = np.asarray(values, dtype=float)
    values = values[np.isfinite(values)]
    n = len(values)
    if n < 100:
        raise ValueError("Hurst 指数至少需要 100 个观测")
    lags = np.unique(np.logspace(1, math.log10(n // 2), 12).astype(int))
    lags = lags[lags >= 2]
    rs_values = []
    for lag in lags:
        rs = []
        for start in range(0, n - lag, lag):
            chunk = values[start:start + lag]
            mean = chunk.mean()
            deviations = np.cumsum(chunk - mean)
            r = deviations.max() - deviations.min()
            s = chunk.std(ddof=1)
            if s > 1e-12:
                rs.append(r / s)
        if rs:
            rs_values.append((math.log(lag), math.log(float(np.mean(rs)))))
    if len(rs_values) < 3:
        raise ValueError("有效尺度不足，无法估计 Hurst 指数")
    x = np.array([p[0] for p in rs_values])
    y = np.array([p[1] for p in rs_values])
    slope, _, _, _, _ = stats.linregress(x, y)
    return round(float(slope), 4)


def autocorrelation(values: np.ndarray, max_lag: int = 12) -> list[dict]:
    """序列自相关系数（滞后 1..max_lag）。"""
    values = np.asarray(values, dtype=float)
    values = values[np.isfinite(values)]
    n = len(values)
    max_lag = min(int(max_lag), n - 2)
    result = []
    mean = values.mean()
    var = np.var(values, ddof=1)
    if var <= 1e-12:
        return [{"lag": lag, "acf": None} for lag in range(1, max_lag + 1)]
    for lag in range(1, max_lag + 1):
        acf = float(np.sum((values[:-lag] - mean) * (values[lag:] - mean)) / ((n - lag) * var))
        result.append({"lag": lag, "acf": round(acf, 4)})
    return result


# ======================================================================
# 汇总：站点全维度分析
# ======================================================================

@dataclass
class StationAnalysis:
    """站点某一类型数据的全维度分析结果。"""
    describe: dict
    trend: dict
    seasonal: dict
    frequency_max: dict
    frequency_min: dict
    anomalies: dict
    autocorr: list[dict]

    def to_dict(self) -> dict:
        return {
            "describe": self.describe,
            "trend": self.trend,
            "seasonal": self.seasonal,
            "frequency_max": self.frequency_max,
            "frequency_min": self.frequency_min,
            "anomalies": self.anomalies,
            "autocorr": self.autocorr,
        }


def analyze_station_series(rows: list[dict]) -> dict:
    """对站点序列做全维度分析（趋势、季节、频率、异常）。"""
    if not rows:
        raise ValueError("该站点类型暂无观测数据")
    frame = _prepare_frame(rows)
    rows_clean = frame.to_dict("records")
    describe = describe_series(rows_clean)
    trend = trend_analysis(rows_clean)
    seasonal = seasonal_profile(rows_clean)
    anomalies = anomaly_detection(rows_clean, method="iqr")

    frequency_max = frequency_min = None
    try:
        frequency_max = frequency_analysis(rows_clean, [2, 5, 10, 20, 50, 100], "max")
    except ValueError:
        pass
    try:
        frequency_min = frequency_analysis(rows_clean, [2, 5, 10, 20, 50, 100], "min")
    except ValueError:
        pass

    autocorr = []
    if describe["count"] >= 10:
        try:
            autocorr = autocorrelation(frame["value"].to_numpy(), max_lag=12)
        except ValueError:
            pass

    return StationAnalysis(
        describe=describe,
        trend=trend,
        seasonal=seasonal,
        frequency_max=frequency_max,
        frequency_min=frequency_min,
        anomalies=anomalies,
        autocorr=autocorr,
    ).to_dict()
