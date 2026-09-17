"""报告生成服务。

生成面向存档与上报的文本/CSV 报告：
1. 观测数据概览报告（描述统计、质量、缺测）
2. 趋势分析报告
3. 频率分析报告（重现期设计值表）
4. 预测结果报告
5. 序列导出（CSV）
"""
from __future__ import annotations

import csv
import io
from datetime import datetime

import config


def _line(char: str = "=", width: int = 72) -> str:
    return char * width


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _station_name(station_id: str, stations: list[dict]) -> str:
    for s in stations:
        if s["id"] == station_id:
            return s["name"]
    return station_id


def _type_label(data_type: str) -> str:
    for t in config.DATA_TYPES:
        if t["id"] == data_type:
            return t["label"]
    return data_type


def _type_unit(data_type: str) -> str:
    for t in config.DATA_TYPES:
        if t["id"] == data_type:
            return t["unit"]
    return ""


def series_report(rows: list[dict], station_id: str, data_type: str,
                  stations: list[dict], describe: dict, quality: dict) -> str:
    """观测序列概览报告（文本）。"""
    buf = io.StringIO()
    name = _station_name(station_id, stations)
    label = _type_label(data_type)
    unit = _type_unit(data_type)
    buf.write(_line())
    buf.write(f"\n{config.SYSTEM_NAME} — 观测数据概览报告\n")
    buf.write(f"生成时间：{_now()}\n")
    buf.write(_line("-"))
    buf.write(f"\n站点：{name}（{station_id}）\n")
    buf.write(f"数据类型：{label}（{unit}）\n")
    buf.write(f"记录条数：{describe['count']}\n")
    buf.write(f"时间范围：{describe['start_date']} ~ {describe['end_date']}\n")
    buf.write(_line("-"))
    buf.write("\n【描述统计】\n")
    buf.write(f"  均值：{describe['mean']} {unit}    标准差：{describe['std']} {unit}\n")
    buf.write(f"  变差系数 Cv：{describe['cv']}    偏度 Cs：{describe['skewness']}\n")
    buf.write(f"  峰度 Ck：{describe['kurtosis']}\n")
    buf.write(f"  最小值：{describe['minimum']} {unit}    最大值：{describe['maximum']} {unit}\n")
    buf.write(f"  中位数：{describe['median']} {unit}    P90：{describe['q95']} {unit}\n")
    buf.write(_line("-"))
    buf.write("\n【数据质量】\n")
    buf.write(f"  质量评分：{quality['quality_score']}（{quality['status']}）\n")
    buf.write(f"  覆盖率：{quality['coverage_rate']}%\n")
    buf.write(f"  缺测天数：{quality['missing_count']}    异常点数：{quality['outlier_count']}\n")
    buf.write(f"  重复记录：{quality['duplicate_count']}\n")
    if quality["issues"]:
        buf.write("  问题清单：\n")
        for issue in quality["issues"]:
            buf.write(f"    - {issue}\n")
    buf.write(_line())
    return buf.getvalue()


def trend_report(trend: dict, station_id: str, data_type: str,
                 stations: list[dict]) -> str:
    """趋势分析报告（文本）。"""
    buf = io.StringIO()
    name = _station_name(station_id, stations)
    label = _type_label(data_type)
    buf.write(_line())
    buf.write(f"\n{config.SYSTEM_NAME} — 趋势分析报告\n")
    buf.write(f"生成时间：{_now()}\n")
    buf.write(_line("-"))
    buf.write(f"\n站点：{name}    类型：{label}\n")
    mk = trend["mann_kendall"]
    buf.write(f"\n【Mann-Kendall 检验】（显著性水平 α={trend['significance_level']}）\n")
    buf.write(f"  样本量：{mk['n']}\n")
    buf.write(f"  Kendall tau：{mk['tau']}\n")
    buf.write(f"  检验统计量 Z：{mk['z']}\n")
    buf.write(f"  双侧 p 值：{mk['p_value']}\n")
    buf.write(f"  趋势判定：{mk['trend']}\n")
    ss = trend["sen_slope"]
    buf.write(f"\n【Sen's slope 估计】\n")
    buf.write(f"  每步斜率：{ss['slope_per_step']}\n")
    buf.write(f"  年化斜率：{ss['slope_per_year']} /年\n")
    yearly = trend["yearly"]
    if yearly["years"]:
        buf.write(f"\n【年度均值序列】\n")
        for y, v in zip(yearly["years"], yearly["values"]):
            buf.write(f"  {y}：{v}\n")
        if yearly["annual_change"] is not None:
            buf.write(f"  年均变化量：{yearly['annual_change']}\n")
    buf.write(_line())
    return buf.getvalue()


def frequency_report(freq: dict, station_id: str, data_type: str,
                     stations: list[dict]) -> str:
    """频率分析报告（重现期设计值表，文本）。"""
    buf = io.StringIO()
    name = _station_name(station_id, stations)
    label = _type_label(data_type)
    unit = _type_unit(data_type)
    extreme_label = "年最大" if freq["extreme"] == "max" else "年最小"
    buf.write(_line())
    buf.write(f"\n{config.SYSTEM_NAME} — 水文频率分析报告\n")
    buf.write(f"生成时间：{_now()}\n")
    buf.write(_line("-"))
    buf.write(f"\n站点：{name}    类型：{label}（{unit}）\n")
    buf.write(f"分析对象：{extreme_label}序列    样本年数：{freq['sample_size']}\n")
    buf.write(f"分布线型：皮尔逊III型\n")
    buf.write(f"统计参数：均值 {freq['mean']}，Cv={freq['cv']}，Cs={freq['cs']}\n")
    buf.write(_line("-"))
    buf.write("\n【重现期设计值】\n")
    buf.write("  重现期(年)    频率(%)     设计值\n")
    for d in freq["designs"]:
        buf.write(f"  {d['return_period']:>8}    {d['frequency'] * 100:>7.2f}   {d['design_value']:>10.3f} {unit}\n")
    buf.write(_line("-"))
    buf.write("\n【年极值序列（经验频率）】\n")
    buf.write("  年份    极值        累积频率\n")
    for e in freq["empirical"]:
        buf.write(f"  {e['year']:>4}  {e['value']:>10.3f}   {e['frequency']:>8.4f}\n")
    buf.write(_line())
    return buf.getvalue()


def forecast_report(station_id: str, data_type: str, model_name: str,
                    periods: int, dates: list[str], values: list[float],
                    lower: list[float], upper: list[float],
                    stations: list[dict], metrics: list[dict] | None = None,
                    quality_score: float | None = None) -> str:
    """预测结果报告（文本）。"""
    buf = io.StringIO()
    name = _station_name(station_id, stations)
    label = _type_label(data_type)
    unit = _type_unit(data_type)
    buf.write(_line())
    buf.write(f"\n{config.SYSTEM_NAME} — 预测结果报告\n")
    buf.write(f"生成时间：{_now()}\n")
    buf.write(_line("-"))
    buf.write(f"\n站点：{name}    类型：{label}（{unit}）\n")
    buf.write(f"预测模型：{model_name}    步长：{periods} 天\n")
    if quality_score is not None:
        buf.write(f"数据质量评分：{quality_score}\n")
    if metrics:
        buf.write("\n【回测指标】\n")
        for m in metrics:
            if m["status"] != "success":
                continue
            buf.write(f"  {m['model_name']}：MAE={m['mae']}，RMSE={m['rmse']}，"
                      f"MAPE={m['mape']}%，NSE={m['nse']}\n")
    buf.write(_line("-"))
    buf.write("\n【逐日预测值】\n")
    buf.write("  日期          预测值       下界        上界\n")
    for d, v, lo, hi in zip(dates, values, lower, upper):
        buf.write(f"  {d}  {v:>10.2f}  {lo:>10.2f}  {hi:>10.2f}\n")
    buf.write(_line())
    return buf.getvalue()


def series_csv(rows: list[dict], stations: list[dict]) -> str:
    """导出观测序列 CSV（utf-8-sig）。"""
    output = io.StringIO()
    writer = csv.writer(output)
    station_map = {s["id"]: s["name"] for s in stations}
    type_map = {t["id"]: t["label"] for t in config.DATA_TYPES}
    writer.writerow(["日期", "站点", "站点名称", "数据类型", "数值", "数据来源", "备注"])
    for r in rows:
        writer.writerow([
            r["record_date"],
            r["station_id"],
            station_map.get(r["station_id"], r["station_id"]),
            type_map.get(r["data_type"], r["data_type"]),
            r["value"],
            r.get("source_name", ""),
            r.get("remark", ""),
        ])
    return output.getvalue()


def forecast_csv(dates: list[str], values: list[float],
                 lower: list[float], upper: list[float]) -> str:
    """导出预测结果 CSV（utf-8-sig）。"""
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["预测日期", "预测值", "置信下界(95%)", "置信上界(95%)"])
    for d, v, lo, hi in zip(dates, values, lower, upper):
        writer.writerow([d, f"{v:.3f}", f"{lo:.3f}", f"{hi:.3f}"])
    return output.getvalue()


def imputation_csv(series: list[dict]) -> str:
    """导出插补结果 CSV（含是否插补标记）。"""
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["日期", "数值", "是否插补"])
    for item in series:
        writer.writerow([
            item["date"],
            "" if item["value"] is None else f"{item['value']:.3f}",
            "是" if item["is_filled"] else "否",
        ])
    return output.getvalue()
