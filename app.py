"""
水利预测系统 — Flask 主应用
"""
import io
import json
import logging
import os
import shutil
import sqlite3
import uuid
from datetime import datetime, date

import pandas as pd
from flask import Flask, jsonify, render_template, request, redirect, url_for, flash, send_file

import config
from models.database import (
    init_db, insert_data, batch_insert, query_data,
    get_data_stats, delete_data,
    save_forecast_record, get_forecast_records, get_forecast_record,
    delete_forecast_record, get_forecast_records_filtered,
    get_all_stations, get_station, update_station,
    get_yearly_stats, get_monthly_stats, get_multi_series, get_annual_comparison,
    get_connection,
    get_alert_rules, get_alert_rule, save_alert_rule, update_alert_rule,
    delete_alert_rule, save_alert_record, get_alert_records,
    acknowledge_alert, get_alert_summary, get_heatmap_data,
    save_import_record, get_import_records,
    save_training_record, get_training_records,
    get_alert_stats,
    add_log, get_logs, get_log_modules, clear_logs,
    get_setting, set_setting, get_all_settings,
    save_backup_record, get_backup_records, delete_backup_record,
    get_db_table_counts,
    save_ensemble_record, get_ensemble_records, delete_ensemble_record,
    save_imputation_record, get_imputation_records,
    get_station_status, get_type_stats, get_recent_alerts,
)
from services.data_quality import inspect_series, issues_as_dicts, validate_import_rows
from services.training import (
    evaluate_models,
    prepare_observed_series,
    run_training_pipeline,
    train_and_forecast,
)
from services.analysis import (
    describe_series,
    trend_analysis,
    seasonal_profile,
    frequency_analysis,
    anomaly_detection,
    rating_curve,
    analyze_station_series,
)
from services.imputation import (
    detect_missing,
    preview_imputation,
    compare_methods,
    cross_validate,
)
from services.ensemble import ensemble_forecast, MODE_LABELS as ENSEMBLE_MODES
from services import reporting
from services.demo import generate_demo_data

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

app = Flask(__name__)
app.secret_key = config.SECRET_KEY
app.debug = config.DEBUG
app.config["MAX_CONTENT_LENGTH"] = config.MAX_CONTENT_LENGTH

with app.app_context():
    init_db()
    logger.info("数据库初始化完成")


def station_options() -> list[dict]:
    """统一从站点表读取选项，避免页面配置与数据库信息不一致。"""
    return get_all_stations()


def _std(values: list[float]) -> float:
    """样本标准差。"""
    n = len(values)
    if n < 2:
        return 0.0
    mean = sum(values) / n
    return (sum((v - mean) ** 2 for v in values) / (n - 1)) ** 0.5


def assess_forecast_risk(metrics: list[dict], forecast_alerts: list[dict],
                         quality_score: float) -> dict:
    """预测态势研判：综合越限预警、回测可靠性与数据质量给出风险等级。

    - 触发严重预警 → 高风险
    - 触发一般预警，或回测 NSE 偏低 / 数据质量待复核 → 中风险
    - 其余 → 低风险
    """
    alert_count = len(forecast_alerts)
    has_critical = any(a.get("severity") == "critical" for a in forecast_alerts)
    has_warning = any(a.get("severity") in ("warning",) for a in forecast_alerts)

    best_nse = None
    for m in metrics:
        if m.get("status") == "success" and m.get("nse") is not None:
            if best_nse is None or m["nse"] > best_nse:
                best_nse = m["nse"]

    if has_critical or (has_warning and best_nse is not None and best_nse < 0.3):
        level, cls = "高风险", "high"
        desc = "预测期内存在严重越限风险或模型可靠性不足，建议加密监测并及时复核"
    elif has_warning or (best_nse is not None and best_nse < 0.5) or quality_score < 75:
        level, cls = "中风险", "medium"
        desc = "预测期存在越限或不确定性，建议保持关注并跟踪实况"
    else:
        level, cls = "低风险", "low"
        desc = "预测期内无明显越限信号，模型回测可靠性与数据质量良好"

    return {
        "level": level,
        "class": cls,
        "desc": desc,
        "alert_count": alert_count,
        "best_nse": round(best_nse, 3) if best_nse is not None else None,
        "quality_score": quality_score,
    }


def client_ip() -> str:
    """获取请求方 IP。"""
    if request.headers.get("X-Forwarded-For"):
        return request.headers.get("X-Forwarded-For").split(",")[0].strip()
    return request.remote_addr or ""


def log_action(module: str, action: str, detail: str = ""):
    """记录操作日志（模块、动作、详情、来源 IP）。"""
    try:
        add_log(module, action, detail, client_ip())
    except Exception:
        logger.warning("操作日志写入失败：%s/%s", module, action)


def station_map() -> dict:
    return {s["id"]: s["name"] for s in station_options()}


def type_map() -> dict:
    return {t["id"]: t["label"] for t in config.DATA_TYPES}


def unit_map() -> dict:
    return {t["id"]: t["unit"] for t in config.DATA_TYPES}


@app.context_processor
def inject_globals():
    """向所有模板注入全局变量。"""
    return {
        "config": config,
        "now": datetime.now(),
        "settings": get_all_settings(),
        "is_partial": request.headers.get("X-Partial") == "1",
    }


@app.after_request
def no_store_cache(response):
    """禁用响应缓存，确保页面与数据切换时始终拿到最新内容。"""
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    return response


# ======================================================================
# 页面路由
# ======================================================================

@app.route("/")
def index():
    """首页 — 仪表盘"""
    stats = get_data_stats()
    return render_template("index.html", stats=stats,
                           stations=station_options(),
                           data_types=config.DATA_TYPES)


@app.route("/data")
def data_page():
    """数据管理"""
    station_id = request.args.get("station", "")
    data_type = request.args.get("type", "")
    start_date = request.args.get("start", "")
    end_date = request.args.get("end", "")
    limit = min(int(request.args.get("limit", 500)), 5000)
    rows = query_data(
        station_id=station_id or None,
        data_type=data_type or None,
        start_date=start_date or None,
        end_date=end_date or None,
        order="DESC", limit=limit,
    )
    return render_template("data.html", rows=rows,
                           stations=station_options(),
                           data_types=config.DATA_TYPES,
                           filters={"station": station_id, "type": data_type,
                                    "start": start_date, "end": end_date},
                           limit=limit)


@app.route("/data/add", methods=["GET", "POST"])
def data_add():
    """录入数据"""
    if request.method == "POST":
        station_id = request.form.get("station_id", "")
        data_type = request.form.get("data_type", "")
        record_date = request.form.get("record_date", "")
        value = request.form.get("value", "")
        remark = request.form.get("remark", "")
        source_name = request.form.get("source_name", "人工观测录入").strip()
        if not all([station_id, data_type, record_date, value]):
            flash("请填写完整信息（站点、类型、日期、数值）", "error")
            return redirect(url_for("data_add"))
        try:
            value_f = float(value)
        except ValueError:
            flash("数值格式错误", "error")
            return redirect(url_for("data_add"))
        try:
            if pd.to_datetime(record_date).date() > date.today():
                raise ValueError("future date")
        except (ValueError, TypeError):
            flash("监测日期格式错误或晚于当前日期", "error")
            return redirect(url_for("data_add"))
        if value_f < 0 and data_type in {"flow", "rainfall"}:
            flash("径流量和降水量不能为负数", "error")
            return redirect(url_for("data_add"))
        insert_data(station_id, data_type, record_date, value_f, remark,
                    source_name or "人工观测录入")
        log_action("data", "add", f"{station_id}/{data_type} {record_date} 值={value_f}")
        flash("数据添加成功", "success")
        return redirect(url_for("data_page"))
    today = date.today().isoformat()
    return render_template("data_add.html",
                           stations=station_options(),
                           data_types=config.DATA_TYPES,
                           today=today)


@app.route("/data/delete/<int:data_id>", methods=["POST"])
def data_delete(data_id: int):
    """删除数据"""
    if delete_data(data_id):
        log_action("data", "delete", f"删除数据记录 #{data_id}")
        flash("数据已删除", "success")
    else:
        flash("记录不存在", "error")
    return redirect(url_for("data_page"))


@app.route("/data/import", methods=["POST"])
def data_import():
    """导入来源明确的 CSV/XLSX 实测数据，并保存校验档案。"""
    file = request.files.get("file")
    if not file:
        flash("请选择文件", "error")
        return redirect(url_for("data_page"))
    original_name = os.path.basename(file.filename or "")
    filename = original_name.lower()
    if not any(filename.endswith(ext) for ext in config.ALLOWED_EXTENSIONS):
        flash("仅支持 CSV、XLSX 或 XLS 文件", "error")
        return redirect(url_for("data_page"))
    source_name = request.form.get("source_name", "").strip()
    source_org = request.form.get("source_org", "").strip()
    collected_by = request.form.get("collected_by", "").strip()
    if not source_name:
        flash("请填写数据来源名称，未标明来源的数据不允许入库", "error")
        return redirect(url_for("data_page"))
    try:
        if filename.endswith(".csv"):
            frame = pd.read_csv(file, encoding="utf-8-sig")
        else:
            frame = pd.read_excel(file)
    except Exception as exc:
        flash(f"文件解析失败：{exc}", "error")
        return redirect(url_for("data_page"))
    required = {"station_id", "data_type", "record_date", "value"}
    if not required.issubset(set(frame.columns)):
        flash(f"CSV 缺少必要列：{', '.join(required)}", "error")
        return redirect(url_for("data_page"))
    validation = validate_import_rows(
        frame.to_dict(orient="records"),
        {station["id"] for station in station_options()},
        source_name,
    )
    issues = issues_as_dicts(validation.issues)
    if not validation.accepted:
        save_import_record(original_name, source_name, source_org, collected_by,
                           validation.total_rows, 0, validation.rejected_rows,
                           json.dumps(issues[:200], ensure_ascii=False))
        flash("文件未通过数据校验，没有记录入库，请检查日期、站点编号和数值范围", "error")
        return redirect(url_for("data_page"))
    count = batch_insert(validation.accepted)
    save_import_record(original_name, source_name, source_org, collected_by,
                       validation.total_rows, count, validation.rejected_rows,
                       json.dumps(issues[:200], ensure_ascii=False))
    log_action("data", "import",
               f"{original_name} 入库 {count} 条，来源 {source_name}")
    msg = f"已导入 {count} 条实测记录，来源：{source_name}"
    if validation.rejected_rows:
        msg += f"；{validation.rejected_rows} 行未通过校验"
    flash(msg, "success")
    return redirect(url_for("data_page"))


@app.route("/data/export")
def data_export():
    """导出CSV"""
    station_id = request.args.get("station", "")
    data_type = request.args.get("type", "")
    rows = query_data(station_id=station_id or None,
                      data_type=data_type or None, order="ASC")
    output = io.StringIO()
    import csv
    writer = csv.writer(output)
    writer.writerow(["ID", "站点", "数据类型", "日期", "数值", "数据来源", "备注", "创建时间"])
    station_map = {s["id"]: s["name"] for s in station_options()}
    type_map = {t["id"]: t["label"] for t in config.DATA_TYPES}
    for r in rows:
        writer.writerow([r["id"],
            station_map.get(r["station_id"], r["station_id"]),
            type_map.get(r["data_type"], r["data_type"]),
            r["record_date"], r["value"], r.get("source_name", ""),
            r["remark"], r["created_at"]])
    mem = io.BytesIO(output.getvalue().encode("utf-8-sig"))
    return send_file(mem, mimetype="text/csv", as_attachment=True,
                     download_name=f"hydrological_data_{datetime.now().strftime('%Y%m%d')}.csv")


@app.route("/forecast")
def forecast_page():
    """预测分析"""
    return render_template("forecast.html", stations=station_options(),
                           data_types=config.DATA_TYPES, models=config.MODELS)


@app.route("/records")
def records_page():
    """预测记录"""
    records = get_forecast_records(limit=100)
    station_map = {s["id"]: s["name"] for s in station_options()}
    type_map = {t["id"]: t["label"] for t in config.DATA_TYPES}
    return render_template("records.html", records=records,
                           station_map=station_map, type_map=type_map)


@app.route("/records/<int:record_id>")
def record_detail(record_id: int):
    """预测详情"""
    record = get_forecast_record(record_id)
    if not record:
        return render_template("404.html"), 404
    station_map = {s["id"]: s["name"] for s in station_options()}
    type_map = {t["id"]: t["label"] for t in config.DATA_TYPES}
    return render_template("record_detail.html", record=record,
            station_name=station_map.get(record["station_id"], record["station_id"]),
            type_name=type_map.get(record["data_type"], record["data_type"]))


@app.route("/stations")
def stations_page():
    """站点管理"""
    stations = get_all_stations()
    return render_template("stations.html", stations=stations)


@app.route("/stations/edit/<station_id>", methods=["GET", "POST"])
def station_edit(station_id: str):
    """编辑站点"""
    if request.method == "POST":
        name = request.form.get("name", "")
        location = request.form.get("location", "")
        river_sys = request.form.get("river_sys", "")
        description = request.form.get("description", "")
        if not name:
            flash("站点名称不能为空", "error")
            return redirect(url_for("station_edit", station_id=station_id))
        update_station(station_id, name, location, river_sys, description)
        log_action("station", "update", f"更新站点 {station_id}")
        flash("站点信息已更新", "success")
        return redirect(url_for("stations_page"))
    station = get_station(station_id)
    if not station:
        return render_template("404.html"), 404
    return render_template("station_edit.html", station=station)


@app.route("/analysis")
def analysis_page():
    """统计分析"""
    return render_template("analysis.html", stations=station_options(),
                           data_types=config.DATA_TYPES)


@app.route("/compare")
def compare_page():
    """数据对比"""
    return render_template("compare.html", stations=station_options(),
                           data_types=config.DATA_TYPES)


@app.route("/about")
def about_page():
    """系统介绍"""
    return render_template("about.html")


@app.route("/trend")
def trend_page():
    """趋势分析"""
    return render_template("trend.html", stations=station_options(),
                           data_types=config.DATA_TYPES,
                           alpha=config.TREND_SIGNIFICANCE_LEVEL)


@app.route("/frequency")
def frequency_page():
    """水文频率分析"""
    return render_template("frequency.html", stations=station_options(),
                           data_types=config.DATA_TYPES,
                           return_periods=config.FREQUENCY_RETURN_PERIODS)


@app.route("/imputation")
def imputation_page():
    """缺测插补"""
    records = get_imputation_records()
    return render_template("imputation.html", stations=station_options(),
                           data_types=config.DATA_TYPES,
                           methods=config.IMPUTATION_METHODS,
                           max_gap=config.IMPUTATION_MAX_GAP,
                           records=records)


@app.route("/ensemble")
def ensemble_page():
    """集成预测"""
    records = get_ensemble_records()
    return render_template("ensemble.html", stations=station_options(),
                           data_types=config.DATA_TYPES,
                           modes=config.ENSEMBLE_WEIGHT_MODES,
                           records=records)


@app.route("/system")
def system_page():
    """系统管理：日志、备份、设置"""
    settings = get_all_settings()
    backups = get_backup_records()
    logs = get_logs(limit=300)
    counts = get_db_table_counts()
    modules = get_log_modules()
    return render_template("system.html", stations=station_options(),
                           settings=settings, backups=backups, logs=logs,
                           counts=counts, modules=modules,
                           version=config.SYSTEM_VERSION)


@app.route("/alerts")
def alerts_page():
    """预警管理"""
    rules = get_alert_rules()
    return render_template("alerts.html", rules=rules,
                           stations=station_options(), data_types=config.DATA_TYPES)


@app.route("/alerts/add", methods=["GET", "POST"])
def alert_add():
    """添加预警规则"""
    if request.method == "POST":
        save_alert_rule(
            request.form["station_id"], request.form["data_type"],
            request.form["rule_name"], request.form["rule_type"],
            float(request.form["threshold"]), request.form["severity"],
            int(request.form.get("enabled", 1)), request.form.get("remark", ""),
        )
        log_action("alert", "add_rule", f"新增预警规则：{request.form['rule_name']}")
        flash("预警规则添加成功", "success")
        return redirect(url_for("alerts_page"))
    return render_template("alert_add.html",
                           stations=station_options(), data_types=config.DATA_TYPES)


@app.route("/alerts/edit/<int:rule_id>", methods=["GET", "POST"])
def alert_edit(rule_id: int):
    """编辑预警规则"""
    if request.method == "POST":
        update_alert_rule(
            rule_id, request.form["station_id"], request.form["data_type"],
            request.form["rule_name"], request.form["rule_type"],
            float(request.form["threshold"]), request.form["severity"],
            int(request.form.get("enabled", 1)), request.form.get("remark", ""),
        )
        flash("预警规则已更新", "success")
        return redirect(url_for("alerts_page"))
    rule = get_alert_rule(rule_id)
    if not rule:
        return render_template("404.html"), 404
    return render_template("alert_add.html", rule=rule,
                           stations=station_options(), data_types=config.DATA_TYPES)


@app.route("/alerts/delete/<int:rule_id>", methods=["POST"])
def alert_delete(rule_id: int):
    delete_alert_rule(rule_id)
    log_action("alert", "delete_rule", f"删除预警规则 #{rule_id}")
    flash("预警规则已删除", "success")
    return redirect(url_for("alerts_page"))


@app.route("/alert-records")
def alert_records_page():
    """预警记录"""
    records = get_alert_records(limit=200)
    station_map = {s["id"]: s["name"] for s in station_options()}
    type_map = {t["id"]: t["label"] for t in config.DATA_TYPES}
    return render_template("alert_records.html", records=records,
                           station_map=station_map, type_map=type_map)


@app.route("/alert-records/acknowledge/<int:record_id>", methods=["POST"])
def alert_acknowledge(record_id: int):
    acknowledge_alert(record_id)
    log_action("alert", "acknowledge", f"确认预警记录 #{record_id}")
    flash("预警已确认", "success")
    return redirect(url_for("alert_records_page"))


@app.route("/quality")
def quality_page():
    """数据质量与来源档案。"""
    station_id = request.args.get("station", "")
    data_type = request.args.get("type", "")
    report = None
    if station_id and data_type:
        rows = query_data(station_id=station_id, data_type=data_type, order="ASC")
        report = inspect_series(rows)
    return render_template(
        "quality.html",
        stations=station_options(),
        data_types=config.DATA_TYPES,
        report=report,
        imports=get_import_records(),
        filters={"station": station_id, "type": data_type},
    )


@app.route("/training")
def training_page():
    """模型训练档案。"""
    records = get_training_records()
    for record in records:
        try:
            record["metrics"] = json.loads(record["metrics_json"])
        except (TypeError, json.JSONDecodeError):
            record["metrics"] = []
    return render_template(
        "training.html",
        records=records,
        stations={s["id"]: s["name"] for s in station_options()},
        data_types={t["id"]: t["label"] for t in config.DATA_TYPES},
    )


# ======================================================================
# API
# ======================================================================

@app.route("/api/data/<station_id>/<data_type>")
def api_get_series(station_id: str, data_type: str):
    """获取时间序列"""
    start = request.args.get("start")
    end = request.args.get("end")
    rows = query_data(station_id=station_id, data_type=data_type,
                      start_date=start, end_date=end, order="ASC")
    return jsonify({
        "dates": [r["record_date"] for r in rows],
        "values": [r["value"] for r in rows],
        "length": len(rows),
    })


@app.route("/api/forecast", methods=["POST"])
def api_forecast():
    """使用实测序列执行时间回测、训练和预测。"""
    body = request.get_json(force=True)
    available_stations = station_options()
    if not available_stations:
        return jsonify({"error": "尚未配置监测站点"}), 400
    station_id = body.get("station_id", available_stations[0]["id"])
    data_type = body.get("data_type", "flow")
    periods = int(body.get("periods", 90))
    model_name = body.get("model", "auto")
    if periods < 1:
        periods = 1
    if periods > config.FORECAST_MAX_PERIODS:
        periods = config.FORECAST_MAX_PERIODS
    rows = query_data(station_id=station_id, data_type=data_type, order="ASC")
    if len(rows) < 10:
        return jsonify({"error": "数据不足，至少需要 10 条记录才能进行预测"}), 400
    quality = inspect_series(rows)
    if quality["quality_score"] < config.MIN_TRAINING_QUALITY_SCORE:
        return jsonify({
            "error": f"数据质量评分为 {quality['quality_score']}，低于训练要求 "
                     f"{config.MIN_TRAINING_QUALITY_SCORE}，请先处理缺测或异常数据",
            "quality": quality,
        }), 400
    try:
        result, outcome = run_training_pipeline(
            rows=rows,
            requested_model=model_name,
            periods=periods,
            seasonal_periods=config.SEASONAL_PERIOD,
            validation_days=body.get("validation_days"),
        )
    except ValueError as e:
        return jsonify({"error": str(e), "quality": quality}), 400
    except Exception as e:
        logger.exception("预测失败")
        return jsonify({"error": f"预测失败: {str(e)}"}), 500
    outcome_dict = {
        "selected_model": outcome.selected_model,
        "selected_model_name": outcome.selected_model_name,
        "metrics": outcome.metrics,
        "training_count": outcome.training_count,
        "validation_count": outcome.validation_count,
        "train_start": outcome.train_start,
        "train_end": outcome.train_end,
        "validation_start": outcome.validation_start,
        "validation_end": outcome.validation_end,
    }
    training_id = save_training_record(
        station_id, data_type, model_name,
        outcome.selected_model if model_name == "auto" else model_name,
        outcome_dict, quality["quality_score"],
    )
    forecast_alerts = _create_forecast_alerts(
        station_id, data_type, result.dates, result.values
    )
    record_id = save_forecast_record(
        station_id=station_id, data_type=data_type,
        model_used=result.model_name, periods=periods,
        parameters=json.dumps({
            "requested_model": model_name,
            "training_record_id": training_id,
            "quality_score": quality["quality_score"],
            "validation_days": outcome.validation_count,
            "metrics": outcome.metrics,
        }, ensure_ascii=False),
        result_json=json.dumps({"dates": result.dates, "values": result.values,
                                "lower_bound": result.lower_bound,
                                "upper_bound": result.upper_bound}),
    )
    log_action("forecast", "run",
               f"{station_id}/{data_type} 模型={result.model_name} 步长={periods}天")

    # ---- 去年同期对比（预测时段往前推一整年） ----
    import datetime as _dt
    last_year_rows = []
    try:
        fc_start = _dt.date.fromisoformat(result.dates[0])
        fc_end = _dt.date.fromisoformat(result.dates[-1])
        ly_start = (fc_start - _dt.timedelta(days=365)).isoformat()
        ly_end = (fc_end - _dt.timedelta(days=365)).isoformat()
        last_year_rows = query_data(station_id=station_id, data_type=data_type,
                                    start_date=ly_start, end_date=ly_end,
                                    order="ASC")
    except (ValueError, IndexError):
        pass

    # ---- 态势研判 ----
    risk = assess_forecast_risk(
        outcome.metrics, forecast_alerts, quality["quality_score"]
    )
    fvalues = [round(v, 2) for v in result.values]
    mean_v = round(sum(fvalues) / len(fvalues), 2) if fvalues else 0
    summary = {
        "mean": mean_v,
        "peak": round(max(fvalues), 2) if fvalues else 0,
        "trough": round(min(fvalues), 2) if fvalues else 0,
        "volatility": round(_std(fvalues), 2) if len(fvalues) > 1 else 0,
        "alert_days": len(forecast_alerts),
    }

    return jsonify({
        "record_id": record_id, "model": result.model_name,
        "training_record_id": training_id,
        "selected_model": outcome.selected_model,
        "metrics": outcome.metrics,
        "quality": quality,
        "forecast_alerts": forecast_alerts,
        "risk": risk,
        "summary": summary,
        "dates": result.dates,
        "values": fvalues,
        "lower_bound": [round(v, 2) for v in result.lower_bound],
        "upper_bound": [round(v, 2) for v in result.upper_bound],
        "history_dates": [r["record_date"] for r in rows],
        "history_values": [round(r["value"], 2) for r in rows],
        "last_year_dates": [r["record_date"] for r in last_year_rows],
        "last_year_values": [round(r["value"], 2) for r in last_year_rows],
    })


def _create_forecast_alerts(station_id: str, data_type: str,
                            dates: list[str], values: list[float]) -> list[dict]:
    """将预测越限结果转为预警记录，每条规则只记录首次越限。"""
    triggered: list[dict] = []
    for rule in get_alert_rules(enabled_only=True):
        if rule["station_id"] != station_id or rule["data_type"] != data_type:
            continue
        for forecast_date, value in zip(dates, values):
            crossed = (
                rule["rule_type"] == "upper" and value > rule["threshold"]
            ) or (
                rule["rule_type"] == "lower" and value < rule["threshold"]
            )
            if not crossed:
                continue
            direction = "高于" if rule["rule_type"] == "upper" else "低于"
            message = (
                f"{rule['rule_name']}：{forecast_date} 预测值 {value:.2f} "
                f"{direction}阈值 {rule['threshold']:.2f}"
            )
            save_alert_record(
                rule["id"], station_id, data_type, "forecast_" + rule["rule_type"],
                rule["severity"], value, rule["threshold"], message,
            )
            triggered.append({
                "rule_id": rule["id"],
                "rule_name": rule["rule_name"],
                "severity": rule["severity"],
                "forecast_date": forecast_date,
                "value": round(float(value), 2),
                "message": message,
            })
            break
    return triggered


@app.route("/api/stats")
def api_stats():
    """统计数据"""
    return jsonify(get_data_stats())


@app.route("/api/yearly/<station_id>/<data_type>/<int:year>")
def api_yearly(station_id: str, data_type: str, year: int):
    """年度逐月统计"""
    stats = get_yearly_stats(station_id, data_type, year)
    return jsonify(stats)


@app.route("/api/monthly/<station_id>/<data_type>/<int:year>/<int:month>")
def api_monthly(station_id: str, data_type: str, year: int, month: int):
    """月度逐日数据"""
    data = get_monthly_stats(station_id, data_type, year, month)
    return jsonify(data)


@app.route("/api/compare", methods=["POST"])
def api_compare():
    """多站点对比"""
    body = request.get_json(force=True)
    station_ids = body.get("station_ids", [])
    data_type = body.get("data_type", "flow")
    start = body.get("start", "")
    end = body.get("end", "")
    result = get_multi_series(station_ids, data_type, start, end)
    return jsonify(result)


@app.route("/api/annual-compare/<station_id>/<data_type>")
def api_annual_compare(station_id: str, data_type: str):
    """多年同期对比"""
    years_str = request.args.get("years", "")
    years = [int(y) for y in years_str.split(",") if y.strip().isdigit()]
    if not years:
        years = [2022, 2023, 2024]
    result = get_annual_comparison(station_id, data_type, years)
    return jsonify(result)


@app.route("/api/heatmap/<station_id>/<data_type>/<int:year>")
def api_heatmap(station_id: str, data_type: str, year: int):
    """热力图数据"""
    data = get_heatmap_data(station_id, data_type, year)
    return jsonify(data)


@app.route("/api/alert-summary")
def api_alert_summary():
    """预警统计"""
    return jsonify(get_alert_summary())


@app.route("/api/alert-stats")
def api_alert_stats():
    """预警记录多维统计（级别/类型/站点分布与近期趋势）。"""
    days = min(int(request.args.get("days", 30)), 90)
    return jsonify(get_alert_stats(days))


@app.route("/api/alert-check", methods=["POST"])
def api_alert_check():
    """检查当前数据是否触发预警"""
    body = request.get_json(force=True)
    station_id = body.get("station_id", "station_a")
    data_type = body.get("data_type", "flow")
    value = float(body.get("value", 0))
    rules = get_alert_rules(enabled_only=True)
    triggered = []
    for rule in rules:
        if rule["station_id"] != station_id or rule["data_type"] != data_type:
            continue
        triggered_flag = False
        if rule["rule_type"] == "upper" and value > rule["threshold"]:
            triggered_flag = True
        elif rule["rule_type"] == "lower" and value < rule["threshold"]:
            triggered_flag = True
        if triggered_flag:
            msg = f"{rule['rule_name']}: 当前值 {value:.2f} 超过阈值 {rule['threshold']:.2f}"
            save_alert_record(rule["id"], station_id, data_type,
                              rule["rule_type"], rule["severity"],
                              value, rule["threshold"], msg)
            triggered.append({"rule_id": rule["id"], "rule_name": rule["rule_name"],
                              "severity": rule["severity"], "message": msg})
    return jsonify({"triggered": triggered, "count": len(triggered)})


@app.route("/api/multi-forecast", methods=["POST"])
def api_multi_forecast():
    """在同一实测训练集上输出通过回测的候选模型预测。"""
    body = request.get_json(force=True)
    available_stations = station_options()
    if not available_stations:
        return jsonify({"error": "尚未配置监测站点"}), 400
    station_id = body.get("station_id", available_stations[0]["id"])
    data_type = body.get("data_type", "flow")
    periods = int(body.get("periods", 90))
    if periods < 1:
        periods = 1
    if periods > config.FORECAST_MAX_PERIODS:
        periods = config.FORECAST_MAX_PERIODS
    rows = query_data(station_id=station_id, data_type=data_type, order="ASC")
    if len(rows) < 10:
        return jsonify({"error": "数据不足"}), 400
    try:
        series = prepare_observed_series(rows)
        evaluation = evaluate_models(series, config.SEASONAL_PERIOD)
    except Exception as exc:
        return jsonify({"error": f"模型回测失败：{exc}"}), 400
    results = {}
    for metric in evaluation.metrics:
        mname = metric["model_id"]
        if metric["status"] != "success":
            results[mname] = None
            continue
        try:
            r = train_and_forecast(
                series, mname, periods, config.SEASONAL_PERIOD
            )
            results[mname] = {
                "values": [round(v, 2) for v in r.values],
                "lower_bound": [round(v, 2) for v in r.lower_bound],
                "upper_bound": [round(v, 2) for v in r.upper_bound],
            }
        except Exception:
            results[mname] = None

    return jsonify({
        "dates": pd.date_range(
            start=series.index[-1] + pd.Timedelta(days=1),
            periods=periods
        ).strftime("%Y-%m-%d").tolist(),
        "results": results,
        "metrics": evaluation.metrics,
        "selected_model": evaluation.selected_model,
        "history_dates": [r["record_date"] for r in rows],
        "history_values": [round(r["value"], 2) for r in rows],
    })


@app.route("/api/correlation/<station_id>")
def api_correlation(station_id: str):
    """多类型相关性数据（同一日期不同类型）"""
    start = request.args.get("start", "")
    end = request.args.get("end", "")
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT a.record_date, a.value as flow, b.value as water_level, c.value as rainfall
        FROM (
            SELECT record_date, value FROM hydrological_data
            WHERE station_id=? AND data_type='flow' AND record_date>=? AND record_date<=?
        ) a
        LEFT JOIN (
            SELECT record_date, value FROM hydrological_data
            WHERE station_id=? AND data_type='water_level' AND record_date>=? AND record_date<=?
        ) b ON a.record_date = b.record_date
        LEFT JOIN (
            SELECT record_date, value FROM hydrological_data
            WHERE station_id=? AND data_type='rainfall' AND record_date>=? AND record_date<=?
        ) c ON a.record_date = c.record_date
        ORDER BY a.record_date
    """, (station_id, start, end, station_id, start, end, station_id, start, end))
    rows = cursor.fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])


@app.route("/api/station-summary/<station_id>")
def api_station_summary(station_id: str):
    """站点综合统计（用于雷达图，当年只统计到当前日期）"""
    year = request.args.get("year", str(date.today().year))
    conn = get_connection()
    cursor = conn.cursor()
    today = date.today().isoformat()
    sql = """
        SELECT data_type,
               ROUND(AVG(value), 2) as avg_val,
               ROUND(MAX(value), 2) as max_val,
               ROUND(MIN(value), 2) as min_val,
               ROUND(AVG(value) - MIN(value), 2) as range_val,
               COUNT(*) as cnt
        FROM hydrological_data
        WHERE station_id=? AND record_date>=? || '-01-01' AND record_date<=? || '-12-31'
    """
    params: list = [station_id, year, year]
    if year == today[:4]:
        sql += " AND record_date<=?"
        params.append(today)
    sql += " GROUP BY data_type"
    cursor.execute(sql, params)
    rows = cursor.fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])


# ======================================================================
# 新增 API（趋势、频率、插补、集成、系统管理、仪表盘）
# ======================================================================

@app.route("/api/dashboard")
def api_dashboard():
    """仪表盘综合数据。"""
    stats = get_data_stats()
    alerts = get_alert_summary()
    recent_alerts = get_recent_alerts(limit=8)
    station_status = get_station_status()
    type_stats = get_type_stats()
    counts = get_db_table_counts()
    station_ids = [s["id"] for s in station_status]
    type_ids = [t["data_type"] for t in type_stats]
    return jsonify({
        "stats": stats,
        "alerts": alerts,
        "recent_alerts": recent_alerts,
        "stations": station_status,
        "type_stats": type_stats,
        "table_counts": counts,
        "station_ids": station_ids,
        "type_ids": type_ids,
        "server_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    })


@app.route("/api/trend/<station_id>/<data_type>")
def api_trend(station_id: str, data_type: str):
    """趋势分析：Mann-Kendall + Sen's slope + 年度聚合。"""
    rows = query_data(station_id=station_id, data_type=data_type, order="ASC")
    if len(rows) < 5:
        return jsonify({"error": "数据不足，至少需要 5 条记录"}), 400
    try:
        result = trend_analysis(rows, config.TREND_SIGNIFICANCE_LEVEL)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify(result)


@app.route("/api/frequency/<station_id>/<data_type>")
def api_frequency(station_id: str, data_type: str):
    """水文频率分析（年极值 + P-III 曲线 + 重现期设计值）。"""
    extreme = request.args.get("extreme", "max")
    if extreme not in ("max", "min"):
        return jsonify({"error": "extreme 只能为 max 或 min"}), 400
    rows = query_data(station_id=station_id, data_type=data_type, order="ASC")
    if len(rows) < 10:
        return jsonify({"error": "数据不足，至少需要 10 条记录"}), 400
    try:
        result = frequency_analysis(
            rows, config.FREQUENCY_RETURN_PERIODS, extreme
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    result["station_id"] = station_id
    result["data_type"] = data_type
    result["station_name"] = station_map().get(station_id, station_id)
    result["type_label"] = type_map().get(data_type, data_type)
    result["unit"] = unit_map().get(data_type, "")
    return jsonify(result)


@app.route("/api/seasonal-profile/<station_id>/<data_type>")
def api_seasonal_profile(station_id: str, data_type: str):
    """多年逐月季节特征剖面。"""
    rows = query_data(station_id=station_id, data_type=data_type, order="ASC")
    if len(rows) < 10:
        return jsonify({"error": "数据不足"}), 400
    try:
        result = seasonal_profile(rows)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    result["station_id"] = station_id
    result["data_type"] = data_type
    return jsonify(result)


@app.route("/api/detailed-stats/<station_id>/<data_type>")
def api_detailed_stats(station_id: str, data_type: str):
    """水文特征值描述统计。"""
    rows = query_data(station_id=station_id, data_type=data_type, order="ASC")
    if not rows:
        return jsonify({"error": "该站点类型暂无数据"}), 400
    try:
        describe = describe_series(rows)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify(describe)


@app.route("/api/anomalies/<station_id>/<data_type>")
def api_anomalies(station_id: str, data_type: str):
    """异常点检测。"""
    method = request.args.get("method", "iqr")
    rows = query_data(station_id=station_id, data_type=data_type, order="ASC")
    if not rows:
        return jsonify({"error": "该站点类型暂无数据"}), 400
    try:
        result = anomaly_detection(rows, method)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    result["station_id"] = station_id
    result["data_type"] = data_type
    return jsonify(result)


@app.route("/api/rating-curve/<station_id>")
def api_rating_curve(station_id: str):
    """水位-流量关系曲线。"""
    start = request.args.get("start", "")
    end = request.args.get("end", "")
    flow_rows = query_data(station_id=station_id, data_type="flow",
                           start_date=start or None, end_date=end or None,
                           order="ASC")
    level_rows = query_data(station_id=station_id, data_type="water_level",
                            start_date=start or None, end_date=end or None,
                            order="ASC")
    try:
        result = rating_curve(flow_rows, level_rows)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    result["station_id"] = station_id
    result["station_name"] = station_map().get(station_id, station_id)
    return jsonify(result)


@app.route("/api/stations/status")
def api_stations_status():
    """各站点数据覆盖状态。"""
    return jsonify(get_station_status())


@app.route("/api/available-years/<station_id>/<data_type>")
def api_available_years(station_id: str, data_type: str):
    """该站点类型有观测数据的年份列表（用于图表年份选择）。"""
    from models.database import get_available_years
    return jsonify({"years": get_available_years(station_id, data_type)})


@app.route("/api/imputation/preview", methods=["POST"])
def api_imputation_preview():
    """缺测插补预览。"""
    body = request.get_json(force=True)
    station_id = body.get("station_id", "")
    data_type = body.get("data_type", "")
    method = body.get("method", "linear")
    rows = query_data(station_id=station_id, data_type=data_type, order="ASC")
    if not rows:
        return jsonify({"error": "该站点类型暂无数据"}), 400
    try:
        detect = detect_missing(rows, config.IMPUTATION_MAX_GAP)
        preview = preview_imputation(rows, method, config.IMPUTATION_MAX_GAP)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({
        "detect": detect,
        "preview": preview,
        "station_id": station_id,
        "data_type": data_type,
    })


@app.route("/api/imputation/compare", methods=["POST"])
def api_imputation_compare():
    """对比各插补方法误差，推荐最优方法。"""
    body = request.get_json(force=True)
    station_id = body.get("station_id", "")
    data_type = body.get("data_type", "")
    rows = query_data(station_id=station_id, data_type=data_type, order="ASC")
    if not rows:
        return jsonify({"error": "该站点类型暂无数据"}), 400
    try:
        result = compare_methods(rows, holdout=20)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    result["station_id"] = station_id
    result["data_type"] = data_type
    return jsonify(result)


@app.route("/api/imputation/export", methods=["POST"])
def api_imputation_export():
    """导出插补结果 CSV（不写回观测表）。"""
    body = request.get_json(force=True)
    station_id = body.get("station_id", "")
    data_type = body.get("data_type", "")
    method = body.get("method", "linear")
    rows = query_data(station_id=station_id, data_type=data_type, order="ASC")
    if not rows:
        return jsonify({"error": "该站点类型暂无数据"}), 400
    try:
        preview = preview_imputation(rows, method, config.IMPUTATION_MAX_GAP)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    filled = sum(1 for item in preview["series"] if item["is_filled"])
    save_imputation_record(
        station_id, data_type, method,
        preview["series"][0]["date"] if preview["series"] else "",
        preview["series"][-1]["date"] if preview["series"] else "",
        preview["filled_count"], filled,
        "插补结果导出",
    )
    log_action("imputation", "export",
               f"{station_id}/{data_type} 方法={method} 插补={preview['filled_count']}条")
    content = reporting.imputation_csv(preview["series"])
    mem = io.BytesIO(content.encode("utf-8-sig"))
    fname = f"imputation_{station_id}_{data_type}_{datetime.now().strftime('%Y%m%d%H%M')}.csv"
    return send_file(mem, mimetype="text/csv", as_attachment=True, download_name=fname)


@app.route("/api/ensemble-forecast", methods=["POST"])
def api_ensemble_forecast():
    """集成预测。"""
    body = request.get_json(force=True)
    available_stations = station_options()
    if not available_stations:
        return jsonify({"error": "尚未配置监测站点"}), 400
    station_id = body.get("station_id", available_stations[0]["id"])
    data_type = body.get("data_type", "flow")
    periods = int(body.get("periods", 90))
    weight_mode = body.get("weight_mode", "equal")
    if periods < 1:
        periods = 1
    if periods > config.FORECAST_MAX_PERIODS:
        periods = config.FORECAST_MAX_PERIODS
    rows = query_data(station_id=station_id, data_type=data_type, order="ASC")
    if len(rows) < 10:
        return jsonify({"error": "数据不足，至少需要 10 条记录"}), 400
    quality = inspect_series(rows)
    if quality["quality_score"] < config.MIN_TRAINING_QUALITY_SCORE:
        return jsonify({
            "error": f"数据质量评分为 {quality['quality_score']}，低于训练要求 "
                     f"{config.MIN_TRAINING_QUALITY_SCORE}",
            "quality": quality,
        }), 400
    try:
        result = ensemble_forecast(
            rows, periods, weight_mode,
            seasonal_periods=int(get_setting("seasonal_period", str(config.SEASONAL_PERIOD))),
        )
    except ValueError as exc:
        return jsonify({"error": str(exc), "quality": quality}), 400
    except Exception as exc:
        logger.exception("集成预测失败")
        return jsonify({"error": f"集成预测失败：{exc}"}), 500

    member_models = json.dumps({
        mid: {"label": m["label"], "weights": m["weights"]}
        for mid, m in result["members"].items()
    }, ensure_ascii=False)
    record_id = save_ensemble_record(
        station_id, data_type, weight_mode, periods, member_models,
        json.dumps({
            "quality_score": quality["quality_score"],
            "metrics": result["metrics"],
            "selected_model": result["selected_model"],
        }, ensure_ascii=False),
        json.dumps({
            "dates": result["dates"],
            "values": result["values"],
            "lower_bound": result["lower_bound"],
            "upper_bound": result["upper_bound"],
        }),
    )
    log_action("ensemble", "forecast",
               f"{station_id}/{data_type} 模式={weight_mode} 步长={periods}天")
    result["record_id"] = record_id
    result["quality"] = quality
    return jsonify(result)


@app.route("/api/ensemble-records")
def api_ensemble_records():
    """集成预测记录列表。"""
    records = get_ensemble_records(limit=100)
    for record in records:
        try:
            record["parameters"] = json.loads(record["parameters"])
            record["result"] = json.loads(record["result_json"])
        except (TypeError, json.JSONDecodeError):
            record["parameters"] = {}
            record["result"] = {}
    return jsonify(records)


@app.route("/api/ensemble-records/delete/<int:record_id>", methods=["POST"])
def api_ensemble_record_delete(record_id: int):
    """删除集成预测记录。"""
    ok = delete_ensemble_record(record_id)
    log_action("ensemble", "delete", f"删除集成预测记录 #{record_id}")
    return jsonify({"ok": ok})


@app.route("/api/system/logs")
def api_system_logs():
    """系统操作日志。"""
    module = request.args.get("module", "")
    keyword = request.args.get("keyword", "")
    limit = min(int(request.args.get("limit", 300)), 1000)
    return jsonify(get_logs(limit=limit, module=module, keyword=keyword))


@app.route("/api/system/logs/clear", methods=["POST"])
def api_system_logs_clear():
    """清理旧日志。"""
    keep = int(request.form.get("keep", 200))
    deleted = clear_logs(keep)
    log_action("system", "clear_logs", f"清理日志，保留 {keep} 条，删除 {deleted} 条")
    return jsonify({"ok": True, "deleted": deleted, "keep": keep})


@app.route("/api/system/backup", methods=["POST"])
def api_system_backup():
    """备份数据库（SQLite 在线备份）。"""
    os.makedirs(config.BACKUP_DIR, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    fname = f"water_forecast_{stamp}.db"
    dest = os.path.join(config.BACKUP_DIR, fname)
    try:
        src = sqlite3.connect(config.DATABASE_PATH)
        dst = sqlite3.connect(dest)
        src.backup(dst)
        dst.close()
        src.close()
    except Exception as exc:
        logger.exception("数据库备份失败")
        return jsonify({"error": f"备份失败：{exc}"}), 500
    size = os.path.getsize(dest)
    note = request.form.get("note", "")
    save_backup_record(fname, size, note)
    log_action("system", "backup", f"数据库备份 {fname}（{size} 字节）")
    return jsonify({"ok": True, "file_name": fname, "file_size": size})


@app.route("/api/system/backups")
def api_system_backups():
    """备份记录列表。"""
    return jsonify(get_backup_records())


@app.route("/api/system/backups/download/<int:record_id>")
def api_system_backup_download(record_id: int):
    """下载备份文件。"""
    records = get_backup_records(limit=1000)
    record = next((r for r in records if r["id"] == record_id), None)
    if not record:
        return jsonify({"error": "备份记录不存在"}), 404
    path = os.path.join(config.BACKUP_DIR, record["file_name"])
    if not os.path.exists(path):
        return jsonify({"error": "备份文件已丢失"}), 404
    log_action("system", "backup_download", f"下载备份 {record['file_name']}")
    return send_file(path, as_attachment=True,
                     download_name=record["file_name"])


@app.route("/api/system/backups/delete/<int:record_id>", methods=["POST"])
def api_system_backup_delete(record_id: int):
    """删除备份记录与文件。"""
    records = get_backup_records(limit=1000)
    record = next((r for r in records if r["id"] == record_id), None)
    if record:
        path = os.path.join(config.BACKUP_DIR, record["file_name"])
        if os.path.exists(path):
            os.remove(path)
        delete_backup_record(record_id)
    log_action("system", "backup_delete", f"删除备份 #{record_id}")
    return jsonify({"ok": True})


@app.route("/api/system/settings", methods=["GET", "POST"])
def api_system_settings():
    """读取/保存系统设置。"""
    if request.method == "POST":
        body = request.get_json(force=True)
        allowed = {
            "system_name", "seasonal_period", "min_quality_score",
            "confidence_level", "alert_auto_confirm", "default_forecast_periods",
        }
        for key, value in body.items():
            if key in allowed and isinstance(value, (str, int, float)):
                set_setting(key, str(value))
        log_action("system", "update_settings",
                   f"更新设置：{','.join(k for k in body if k in allowed)}")
        return jsonify({"ok": True, "settings": get_all_settings()})
    return jsonify(get_all_settings())


@app.route("/api/system/status")
def api_system_status():
    """系统运行状态。"""
    db_size = os.path.getsize(config.DATABASE_PATH) if os.path.exists(config.DATABASE_PATH) else 0
    backup_size = 0
    if os.path.isdir(config.BACKUP_DIR):
        for name in os.listdir(config.BACKUP_DIR):
            p = os.path.join(config.BACKUP_DIR, name)
            if os.path.isfile(p):
                backup_size += os.path.getsize(p)
    return jsonify({
        "version": config.SYSTEM_VERSION,
        "db_size": db_size,
        "backup_size": backup_size,
        "backup_count": len(get_backup_records(limit=1000)),
        "counts": get_db_table_counts(),
        "debug": config.DEBUG,
        "python": os.sys.version.split()[0],
    })


@app.route("/api/records", methods=["GET"])
def api_records():
    """预测记录查询（带筛选）。"""
    station_id = request.args.get("station", "")
    data_type = request.args.get("type", "")
    model_used = request.args.get("model", "")
    limit = min(int(request.args.get("limit", 100)), 500)
    records = get_forecast_records_filtered(
        station_id=station_id, data_type=data_type,
        model_used=model_used, limit=limit,
    )
    for record in records:
        try:
            record["parameters"] = json.loads(record["parameters"])
            record["result"] = json.loads(record["result_json"])
        except (TypeError, json.JSONDecodeError):
            record["parameters"] = {}
            record["result"] = {}
    return jsonify(records)


@app.route("/api/records/delete/<int:record_id>", methods=["POST"])
def api_record_delete(record_id: int):
    """删除预测记录。"""
    ok = delete_forecast_record(record_id)
    log_action("forecast", "delete", f"删除预测记录 #{record_id}")
    return jsonify({"ok": ok})


@app.route("/api/forecast/<int:record_id>/export")
def api_forecast_export(record_id: int):
    """导出预测记录报告（文本）。"""
    record = get_forecast_record(record_id)
    if not record:
        return jsonify({"error": "记录不存在"}), 404
    try:
        result = json.loads(record["result_json"])
        params = json.loads(record["parameters"])
    except (TypeError, json.JSONDecodeError):
        return jsonify({"error": "记录内容损坏"}), 500
    metrics = params.get("metrics")
    quality_score = params.get("quality_score")
    txt = reporting.forecast_report(
        record["station_id"], record["data_type"], record["model_used"],
        record["periods"], result["dates"], result["values"],
        result["lower_bound"], result["upper_bound"],
        station_options(), metrics, quality_score,
    )
    log_action("forecast", "export", f"导出预测记录 #{record_id}")
    mem = io.BytesIO(txt.encode("utf-8"))
    fname = f"forecast_report_{record_id}_{datetime.now().strftime('%Y%m%d')}.txt"
    return send_file(mem, mimetype="text/plain; charset=utf-8",
                     as_attachment=True, download_name=fname)


@app.route("/api/data/demo", methods=["POST"])
def api_data_demo():
    """生成少量示例观测数据（用户主动触发，默认近两年）。"""
    start = request.form.get("start") or None
    end = request.form.get("end") or None
    try:
        result = generate_demo_data(start=start, end=end)
    except Exception as exc:
        logger.exception("示例数据生成失败")
        return jsonify({"error": f"生成失败：{exc}"}), 500
    log_action("data", "generate_demo",
               f"生成示例数据 {start}~{end}，插入 {result['inserted']} 条")
    return jsonify(result)


@app.route("/api/analysis/full/<station_id>/<data_type>")
def api_analysis_full(station_id: str, data_type: str):
    """站点序列全维度分析（趋势+季节+频率+异常+自相关）。"""
    rows = query_data(station_id=station_id, data_type=data_type, order="ASC")
    if not rows:
        return jsonify({"error": "该站点类型暂无数据"}), 400
    try:
        result = analyze_station_series(rows)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    result["station_id"] = station_id
    result["data_type"] = data_type
    result["station_name"] = station_map().get(station_id, station_id)
    result["type_label"] = type_map().get(data_type, data_type)
    result["unit"] = unit_map().get(data_type, "")
    return jsonify(result)


# ======================================================================

if __name__ == "__main__":
    logger.info("水利预测系统启动 - http://127.0.0.1:%d", 5000)
    app.run(host="0.0.0.0", port=5000)
