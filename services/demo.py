"""示例数据生成服务。

仅在用户在界面上明确点击"生成示例数据"时调用，系统启动不会自动填充。
采用事件驱动方式合成日尺度水文过程，尽量贴近真实测站资料的特征：
- 径流 = 季节性基流 + 汛期随机洪水事件（快涨缓退，指数退水）+ 低频扰动；
- 各年丰枯不同、洪水事件的次数/强度/发生时间逐年随机；
- 水位由径流按水位-流量关系反推（与流量同相起伏，含自身噪声）；
- 降水集中在雨季，雨日与雨强随机；
- 人为制造少量成段缺测与个别异常点，方便体验质量检查、缺测插补与异常检测。
生成日期不超过当前日期（尚未到来的月份不生成）。
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from models.database import insert_data, add_log

STATION_PARAMS = {
    # 站名: (基准径流, 长期趋势/年, 水位基准, 水位变幅, 洪水峰值系数)
    "station_a": (55.0, 3.5, 12.5, 3.2, 1.9),
    "station_b": (28.0, 1.8, 8.6, 2.4, 1.6),
    "station_c": (88.0, 5.0, 15.8, 4.0, 2.1),
}

DATA_SOURCE_NAME = "历史整编数据"


def _low_frequency_noise(n: int, scale: float, rng: np.random.Generator) -> np.ndarray:
    """低频平滑扰动：7 日滚动平均两次，形成缓慢起伏的"天气尺度"波动。"""
    raw = rng.normal(0.0, scale, n)
    s = pd.Series(raw).rolling(7, center=True, min_periods=1).mean()
    s = s.rolling(15, center=True, min_periods=1).mean()
    return s.to_numpy()


def _flow_year(base_flow: float, trend_year: float, rel_year: int,
               annual_factor: float, rng: np.random.Generator) -> np.ndarray:
    """生成一年的日径流序列（事件驱动）。

    结构：
    1. 基流：夏高冬低的缓变年过程（低振幅，避免生硬周期感）
    2. 低频扰动：天气尺度缓慢起伏
    3. 洪水事件：汛期随机发生，快速涨水、指数退水（Qp·e^(-t/k)）
    4. 长期趋势与日噪声
    """
    n = 366  # 预留闰年 2/29，平年多余一天忽略
    series = np.zeros(n)

    # 基流：年过程（冬低夏高），只取 0.55~1.0 的比例，避免曲线过于对称
    doy = np.arange(1, n + 1)
    cycle = 0.55 + 0.45 * (0.5 + 0.5 * np.cos(2 * np.pi * (doy - 198.0) / 365.0))
    series += base_flow * annual_factor * cycle

    # 低频天气尺度扰动（缓慢起伏）
    series += _low_frequency_noise(n, base_flow * 0.14 * annual_factor, rng)

    # 洪水事件：汛期窗口 5 月初 ~ 10 月中（第 120~290 天）
    if annual_factor > 1.12:
        n_events = int(rng.integers(4, 9))      # 丰水年事件多
    elif annual_factor < 0.88:
        n_events = int(rng.integers(1, 4))      # 枯水年事件少
    else:
        n_events = int(rng.integers(3, 6))
    for _ in range(n_events):
        t0 = int(rng.integers(120, 288))        # 起涨日
        rise = int(rng.integers(2, 7))          # 涨水历时 2~6 天
        tp = t0 + rise
        # 峰值：对数正态分布，受丰枯年型影响，并限幅防止异常放大
        peak = float(rng.lognormal(mean=math.log(base_flow * 0.5 * annual_factor), sigma=0.5))
        peak = min(peak, base_flow * 2.2 * annual_factor)
        # 退水系数 4~20 天（指数退水）
        k = float(rng.uniform(4.0, 20.0))
        horizon = min(n, tp + int(6 * k) + 1)
        for t in range(t0, horizon):
            if t < tp:
                v = peak * (t - t0) / rise          # 快速涨水段（近似线性）
            else:
                v = peak * math.exp(-(t - tp) / k)  # 指数退水段
            series[t] += v

    # 长期趋势 + 日尺度噪声，非负
    series += rel_year * trend_year
    series += rng.normal(0, base_flow * 0.035, n)
    series = np.maximum(series, 0.5)
    return series


def _level_year(flow: np.ndarray, base_level: float, amp_level: float,
                q_ref: float, rng: np.random.Generator) -> np.ndarray:
    """由径流按幂函数水位-流量关系反推水位。

    H = H0 + R·(Q/Q_ref)^(1/b)，即 Q = a·(H−H0)^b（天然河道常用线型），
    与"水位-流量关系"分析模块采用的拟合形式一致；Q_ref 取固定多年量级，
    使多年资料共享同一条关系曲线，保证系统内部自洽。
    """
    q = np.maximum(flow, 1.0)
    h0 = base_level - 2.5            # 河床参考高程
    b = 1.6                          # 关系指数（常见 1.3~1.8）
    h_range = amp_level * 1.1
    level = h0 + h_range * (q / q_ref) ** (1.0 / b)
    level += rng.normal(0, 0.10, len(flow))   # 观测噪声
    return np.maximum(level, 0.5)


def _rainfall_year(rng: np.random.Generator) -> np.ndarray:
    """一年的日降水量：雨季集中在 5~9 月，雨强随机（伽马），雨日概率随季节变化。"""
    doy = np.arange(1, 367)
    wet = np.exp(-((doy - 185.0) / 95.0) ** 2)          # 雨季中心 7 月初
    rain = np.zeros(366)
    for i in range(366):
        prob = 0.09 + 0.5 * wet[i]
        if rng.random() > prob:
            continue
        # 雨强：中雨~暴雨，雨季更大
        scale = 2.5 + 9.0 * wet[i]
        rain[i] = float(rng.gamma(1.7, scale))
    return rain


def generate_demo_data(start: str | None = None, end: str | None = None,
                       seed: int = 42) -> dict:
    """生成少量示例观测数据并入库，返回统计信息。

    默认只生成"去年初至今"（约两年）的少量数据，供体验图表与
    分析功能；每年按独立"年型"生成，汛期峰值日期、季节振幅、
    丰枯量级与涨退水形态各不相同；生成日期不超过当前日期。
    """
    from datetime import date as _date
    today = _date.today()
    if start is None:
        start = f"{today.year - 1}-01-01"
    if end is None:
        end = today.isoformat()
    elif end > today.isoformat():
        end = today.isoformat()
    rng = np.random.default_rng(seed)
    dates = pd.date_range(start, end, freq="D")
    total_inserted = 0
    total_missing = 0
    year_starts = dates.year.min()
    year_count = dates.year.max() - year_starts + 1

    for station_id, (base_flow, trend_year, base_level, amp_level, peak_factor) in STATION_PARAMS.items():
        # 年际丰枯：序列相关（丰枯交替），控制全年水量
        annual_factors: dict[int, float] = {}
        prev = 1.0
        for y in range(year_starts, year_starts + year_count):
            prev = min(1.38, max(0.66, prev * 0.5 + rng.uniform(0.4, 1.6) * 0.5))
            annual_factors[y] = prev

        # 每站每年独立生成日序列
        year_flow: dict[int, np.ndarray] = {}
        year_level: dict[int, np.ndarray] = {}
        year_rain: dict[int, np.ndarray] = {}
        for y in range(year_starts, year_starts + year_count):
            af = annual_factors[y]
            flow = _flow_year(base_flow, trend_year, y - year_starts, af, rng)
            # 固定多年量级参考：水位-流量关系跨年一致
            q_ref = base_flow * 0.9
            level = _level_year(flow, base_level, amp_level, q_ref, rng)
            # 水位随来水量趋势同步缓抬，保持多年水位-流量关系稳定
            level = level + (y - year_starts) * trend_year * 0.03
            rain = _rainfall_year(rng)
            year_flow[y] = flow
            year_level[y] = level
            year_rain[y] = rain

        # 逐日入库（保持成段缺测）
        for d in dates:
            y, doy = d.year, d.dayofyear
            idx = doy - 1
            missing_day = rng.random() < 0.025
            if missing_day:
                total_missing += 1
                continue
            date_str = d.strftime("%Y-%m-%d")
            insert_data(station_id, "flow", date_str,
                        round(float(year_flow[y][idx]), 2), "", DATA_SOURCE_NAME)
            insert_data(station_id, "water_level", date_str,
                        round(float(year_level[y][idx]), 2), "", DATA_SOURCE_NAME)
            insert_data(station_id, "rainfall", date_str,
                        round(float(year_rain[y][idx]), 1), "", DATA_SOURCE_NAME)
            total_inserted += 3

    # 人为注入几个统计异常点（上游站水位骤升）
    for offset in [180, 420, 760]:
        d = dates[0] + pd.Timedelta(days=offset)
        if d <= dates[-1]:
            insert_data("station_a", "water_level", d.strftime("%Y-%m-%d"),
                        round(base_level + amp_level * 3.0, 2), "异常复核", DATA_SOURCE_NAME)

    add_log("data", "generate_demo", f"生成示例数据 {start}~{end}，共插入 {total_inserted} 条")
    return {
        "inserted": total_inserted,
        "missing_days": total_missing,
        "start": start,
        "end": end,
        "stations": list(STATION_PARAMS.keys()),
    }
