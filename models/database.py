"""
水利预测系统 — SQLite 数据库模型
"""
from __future__ import annotations

import sqlite3
import os
from datetime import datetime, date
from typing import Optional


def get_db_path() -> str:
    """获取数据库路径，自动创建 data 目录"""
    from config import DATABASE_PATH
    os.makedirs(os.path.dirname(DATABASE_PATH), exist_ok=True)
    return DATABASE_PATH


def get_connection() -> sqlite3.Connection:
    """获取数据库连接"""
    conn = sqlite3.connect(get_db_path())
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db():
    """初始化数据库表结构"""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.executescript("""
        CREATE TABLE IF NOT EXISTS stations (
            id          TEXT PRIMARY KEY,
            name        TEXT    NOT NULL,
            location    TEXT    DEFAULT '',
            river_sys   TEXT    DEFAULT '',
            description TEXT    DEFAULT '',
            created_at  TEXT    DEFAULT (datetime('now','localtime'))
        );

        CREATE TABLE IF NOT EXISTS hydrological_data (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            station_id  TEXT    NOT NULL,
            data_type   TEXT    NOT NULL,
            record_date TEXT    NOT NULL,
            value       REAL    NOT NULL,
            remark      TEXT    DEFAULT '',
            source_name TEXT    DEFAULT '',
            data_status TEXT    DEFAULT 'observed',
            created_at  TEXT    DEFAULT (datetime('now','localtime')),
            updated_at  TEXT    DEFAULT (datetime('now','localtime')),
            UNIQUE(station_id, data_type, record_date)
        );

        CREATE INDEX IF NOT EXISTS idx_hydro_date
            ON hydrological_data(station_id, data_type, record_date);

        CREATE TABLE IF NOT EXISTS forecast_records (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            station_id      TEXT    NOT NULL,
            data_type       TEXT    NOT NULL,
            model_used      TEXT    NOT NULL,
            periods         INTEGER NOT NULL,
            parameters      TEXT    DEFAULT '',
            result_json     TEXT    NOT NULL,
            created_at      TEXT    DEFAULT (datetime('now','localtime'))
        );

        CREATE TABLE IF NOT EXISTS data_imports (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            file_name       TEXT    NOT NULL,
            source_name     TEXT    NOT NULL,
            source_org      TEXT    DEFAULT '',
            collected_by    TEXT    DEFAULT '',
            total_rows      INTEGER DEFAULT 0,
            accepted_rows   INTEGER DEFAULT 0,
            rejected_rows   INTEGER DEFAULT 0,
            issue_json      TEXT    DEFAULT '[]',
            imported_at     TEXT    DEFAULT (datetime('now','localtime'))
        );

        CREATE TABLE IF NOT EXISTS model_training_records (
            id                INTEGER PRIMARY KEY AUTOINCREMENT,
            station_id        TEXT    NOT NULL,
            data_type         TEXT    NOT NULL,
            requested_model   TEXT    NOT NULL,
            selected_model    TEXT    NOT NULL,
            train_start       TEXT    NOT NULL,
            train_end         TEXT    NOT NULL,
            validation_start  TEXT    NOT NULL,
            validation_end    TEXT    NOT NULL,
            training_count    INTEGER NOT NULL,
            validation_count  INTEGER NOT NULL,
            quality_score     REAL,
            metrics_json      TEXT    NOT NULL,
            status            TEXT    DEFAULT 'completed',
            created_at        TEXT    DEFAULT (datetime('now','localtime'))
        );

        INSERT OR IGNORE INTO stations (id, name, location, river_sys, description)
        VALUES
            ('station_a', '上游干流水文站', '待维护', '待维护', '请在站点管理中补充实际测站信息'),
            ('station_b', '支流汇入口水文站', '待维护', '待维护', '请在站点管理中补充实际测站信息'),
            ('station_c', '下游控制水文站', '待维护', '待维护', '请在站点管理中补充实际测站信息');

        CREATE TABLE IF NOT EXISTS alert_rules (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            station_id  TEXT    NOT NULL,
            data_type   TEXT    NOT NULL,
            rule_name   TEXT    DEFAULT '',
            rule_type   TEXT    NOT NULL,
            threshold   REAL    NOT NULL,
            severity    TEXT    DEFAULT 'warning',
            enabled     INTEGER DEFAULT 1,
            remark      TEXT    DEFAULT '',
            created_at  TEXT    DEFAULT (datetime('now','localtime'))
        );

        CREATE TABLE IF NOT EXISTS alert_records (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            rule_id       INTEGER,
            station_id    TEXT    NOT NULL,
            data_type     TEXT    NOT NULL,
            alert_type    TEXT    NOT NULL,
            severity      TEXT    NOT NULL,
            actual_value  REAL    NOT NULL,
            threshold     REAL    NOT NULL,
            message       TEXT    NOT NULL,
            triggered_at  TEXT    DEFAULT (datetime('now','localtime')),
            acknowledged  INTEGER DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS system_logs (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            module      TEXT    NOT NULL,
            action      TEXT    NOT NULL,
            detail      TEXT    DEFAULT '',
            ip_address  TEXT    DEFAULT '',
            created_at  TEXT    DEFAULT (datetime('now','localtime'))
        );
        CREATE INDEX IF NOT EXISTS idx_syslog_created
            ON system_logs(created_at);

        CREATE TABLE IF NOT EXISTS system_settings (
            key         TEXT PRIMARY KEY,
            value       TEXT    NOT NULL,
            updated_at  TEXT    DEFAULT (datetime('now','localtime'))
        );

        CREATE TABLE IF NOT EXISTS backup_records (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            file_name   TEXT    NOT NULL,
            file_size   INTEGER DEFAULT 0,
            note        TEXT    DEFAULT '',
            created_at  TEXT    DEFAULT (datetime('now','localtime'))
        );

        CREATE TABLE IF NOT EXISTS ensemble_records (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            station_id      TEXT    NOT NULL,
            data_type       TEXT    NOT NULL,
            weight_mode     TEXT    NOT NULL,
            periods         INTEGER NOT NULL,
            member_models   TEXT    NOT NULL,
            parameters      TEXT    DEFAULT '',
            result_json     TEXT    NOT NULL,
            created_at      TEXT    DEFAULT (datetime('now','localtime'))
        );

        CREATE TABLE IF NOT EXISTS imputation_records (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            station_id      TEXT    NOT NULL,
            data_type       TEXT    NOT NULL,
            method          TEXT    NOT NULL,
            start_date      TEXT    NOT NULL,
            end_date        TEXT    NOT NULL,
            missing_count   INTEGER DEFAULT 0,
            filled_count    INTEGER DEFAULT 0,
            note            TEXT    DEFAULT '',
            created_at      TEXT    DEFAULT (datetime('now','localtime'))
        );

    """)

    # 兼容旧数据库文件，重复执行初始化时只补充缺失字段。
    existing_columns = {
        row["name"] for row in cursor.execute("PRAGMA table_info(hydrological_data)").fetchall()
    }
    if "source_name" not in existing_columns:
        cursor.execute("ALTER TABLE hydrological_data ADD COLUMN source_name TEXT DEFAULT ''")
    if "data_status" not in existing_columns:
        cursor.execute("ALTER TABLE hydrological_data ADD COLUMN data_status TEXT DEFAULT 'observed'")

    conn.commit()
    conn.close()


# ---- 水文数据 CRUD ----

def insert_data(station_id: str, data_type: str, record_date: str,
                value: float, remark: str = "", source_name: str = "人工录入") -> int:
    """插入一条水文记录，若已存在则更新"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO hydrological_data
            (station_id, data_type, record_date, value, remark, source_name, data_status)
        VALUES (?, ?, ?, ?, ?, ?, 'observed')
        ON CONFLICT(station_id, data_type, record_date)
        DO UPDATE SET value=excluded.value, remark=excluded.remark,
                      source_name=excluded.source_name, data_status='observed',
                      updated_at=datetime('now','localtime')
    """, (station_id, data_type, record_date, value, remark, source_name))
    conn.commit()
    row_id = cursor.lastrowid
    conn.close()
    return row_id


def batch_insert(records: list[tuple]) -> int:
    """批量写入已完成质量校验的观测记录。"""
    conn = get_connection()
    cursor = conn.cursor()
    count = 0
    for r in records:
        try:
            cursor.execute("""
                INSERT INTO hydrological_data
                    (station_id, data_type, record_date, value, remark, source_name, data_status)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(station_id, data_type, record_date)
                DO UPDATE SET value=excluded.value, remark=excluded.remark,
                              source_name=excluded.source_name,
                              data_status=excluded.data_status,
                              updated_at=datetime('now','localtime')
            """, r)
            count += 1
        except Exception:
            pass
    conn.commit()
    conn.close()
    return count


def save_import_record(file_name: str, source_name: str, source_org: str,
                       collected_by: str, total_rows: int, accepted_rows: int,
                       rejected_rows: int, issue_json: str) -> int:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO data_imports
            (file_name, source_name, source_org, collected_by, total_rows,
             accepted_rows, rejected_rows, issue_json)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (file_name, source_name, source_org, collected_by, total_rows,
          accepted_rows, rejected_rows, issue_json))
    conn.commit()
    record_id = cursor.lastrowid
    conn.close()
    return record_id


def get_import_records(limit: int = 50) -> list[dict]:
    conn = get_connection()
    rows = conn.execute("""
        SELECT * FROM data_imports ORDER BY imported_at DESC, id DESC LIMIT ?
    """, (limit,)).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def save_training_record(station_id: str, data_type: str, requested_model: str,
                         selected_model: str, outcome: dict,
                         quality_score: float | None) -> int:
    import json
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO model_training_records
            (station_id, data_type, requested_model, selected_model,
             train_start, train_end, validation_start, validation_end,
             training_count, validation_count, quality_score, metrics_json)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        station_id, data_type, requested_model, selected_model,
        outcome["train_start"], outcome["train_end"],
        outcome["validation_start"], outcome["validation_end"],
        outcome["training_count"], outcome["validation_count"],
        quality_score, json.dumps(outcome["metrics"], ensure_ascii=False),
    ))
    conn.commit()
    record_id = cursor.lastrowid
    conn.close()
    return record_id


def get_training_records(limit: int = 100) -> list[dict]:
    conn = get_connection()
    rows = conn.execute("""
        SELECT * FROM model_training_records
        ORDER BY created_at DESC, id DESC LIMIT ?
    """, (limit,)).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def query_data(station_id: Optional[str] = None,
               data_type: Optional[str] = None,
               start_date: Optional[str] = None,
               end_date: Optional[str] = None,
               order: str = "ASC",
               limit: Optional[int] = None) -> list[dict]:
    """查询水文数据"""
    conn = get_connection()
    cursor = conn.cursor()

    sql = "SELECT * FROM hydrological_data WHERE 1=1"
    params = []

    if station_id:
        sql += " AND station_id=?"
        params.append(station_id)
    if data_type:
        sql += " AND data_type=?"
        params.append(data_type)
    if start_date:
        sql += " AND record_date>=?"
        params.append(start_date)
    if end_date:
        sql += " AND record_date<=?"
        params.append(end_date)

    sql += f" ORDER BY record_date {order}"
    if limit:
        sql += f" LIMIT {limit}"

    cursor.execute(sql, params)
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_data_series(station_id: str, data_type: str,
                    start_date: Optional[str] = None,
                    end_date: Optional[str] = None) -> list[dict]:
    """获取时间序列（用于预测）"""
    return query_data(station_id=station_id, data_type=data_type,
                      start_date=start_date, end_date=end_date,
                      order="ASC")


def get_data_stats() -> dict:
    """获取数据统计概览"""
    conn = get_connection()
    cursor = conn.cursor()

    stats = {}
    cursor.execute("SELECT COUNT(*) as total FROM hydrological_data")
    stats["total_records"] = cursor.fetchone()["total"]

    cursor.execute("SELECT COUNT(DISTINCT station_id) as n FROM hydrological_data")
    stats["stations"] = cursor.fetchone()["n"]

    cursor.execute("SELECT COUNT(DISTINCT record_date) as n FROM hydrological_data")
    stats["date_span"] = cursor.fetchone()["n"]

    cursor.execute("SELECT MIN(record_date) as d FROM hydrological_data")
    stats["min_date"] = cursor.fetchone()["d"]

    cursor.execute("SELECT MAX(record_date) as d FROM hydrological_data")
    stats["max_date"] = cursor.fetchone()["d"]

    cursor.execute("SELECT COUNT(*) as total FROM forecast_records")
    stats["forecast_count"] = cursor.fetchone()["total"]

    # 各类型数据量
    cursor.execute("""
        SELECT data_type, COUNT(*) as cnt
        FROM hydrological_data GROUP BY data_type ORDER BY cnt DESC
    """)
    stats["type_breakdown"] = [dict(r) for r in cursor.fetchall()]

    conn.close()
    return stats


def delete_data(data_id: int) -> bool:
    """删除一条记录"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM hydrological_data WHERE id=?", (data_id,))
    deleted = cursor.rowcount > 0
    conn.commit()
    conn.close()
    return deleted


# ---- 预测记录 ----

def save_forecast_record(station_id: str, data_type: str,
                          model_used: str, periods: int,
                          parameters: str, result_json: str) -> int:
    """保存预测记录"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO forecast_records (station_id, data_type, model_used, periods, parameters, result_json)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (station_id, data_type, model_used, periods, parameters, result_json))
    conn.commit()
    row_id = cursor.lastrowid
    conn.close()
    return row_id


def get_forecast_records(limit: int = 50) -> list[dict]:
    """获取预测记录列表"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT * FROM forecast_records
        ORDER BY created_at DESC LIMIT ?
    """, (limit,))
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_forecast_record(record_id: int) -> Optional[dict]:
    """获取单条预测记录"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM forecast_records WHERE id=?", (record_id,))
    row = cursor.fetchone()
    conn.close()
    return dict(row) if row else None


# ---- 站点管理 ----

def get_all_stations() -> list[dict]:
    """获取所有站点"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM stations ORDER BY id")
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_station(station_id: str) -> Optional[dict]:
    """获取单个站点"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM stations WHERE id=?", (station_id,))
    row = cursor.fetchone()
    conn.close()
    return dict(row) if row else None


def update_station(station_id: str, name: str, location: str,
                   river_sys: str, description: str) -> bool:
    """更新站点信息"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE stations SET name=?, location=?, river_sys=?, description=?
        WHERE id=?
    """, (name, location, river_sys, description, station_id))
    updated = cursor.rowcount > 0
    conn.commit()
    conn.close()
    return updated


# ---- 统计分析 ----

def get_yearly_stats(station_id: str, data_type: str, year: int) -> list[dict]:
    """获取某年逐月统计（当年只统计到当前日期）。"""
    conn = get_connection()
    cursor = conn.cursor()
    today = date.today().isoformat()
    sql = """
        SELECT
            substr(record_date, 6, 2) as month,
            ROUND(AVG(value), 2) as avg_val,
            ROUND(MAX(value), 2) as max_val,
            ROUND(MIN(value), 2) as min_val,
            COUNT(*) as days
        FROM hydrological_data
        WHERE station_id=? AND data_type=?
            AND record_date >= ? || '-01-01'
            AND record_date <= ? || '-12-31'
    """
    params: list = [station_id, data_type, str(year), str(year)]
    if year == int(today[:4]):
        sql += " AND record_date <= ?"
        params.append(today)
    sql += " GROUP BY month ORDER BY month"
    cursor.execute(sql, params)
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_monthly_stats(station_id: str, data_type: str,
                      year: int, month: int) -> list[dict]:
    """获取某月逐日数据（当前月只统计到当前日期）。"""
    conn = get_connection()
    cursor = conn.cursor()
    ym = f"{year:04d}-{month:02d}"
    sql = """
        SELECT record_date, value
        FROM hydrological_data
        WHERE station_id=? AND data_type=?
            AND record_date LIKE ? || '%'
    """
    params: list = [station_id, data_type, ym]
    today = date.today()
    if year == today.year and month == today.month:
        sql += " AND record_date <= ?"
        params.append(today.isoformat())
    sql += " ORDER BY record_date"
    cursor.execute(sql, params)
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_multi_series(station_ids: list[str], data_type: str,
                     start_date: str, end_date: str) -> dict[str, list[dict]]:
    """获取多站点同类型数据用于对比"""
    result = {}
    conn = get_connection()
    cursor = conn.cursor()
    for sid in station_ids:
        cursor.execute("""
            SELECT record_date, value
            FROM hydrological_data
            WHERE station_id=? AND data_type=?
                AND record_date>=? AND record_date<=?
            ORDER BY record_date
        """, (sid, data_type, start_date, end_date))
        result[sid] = [dict(r) for r in cursor.fetchall()]
    conn.close()
    return result


def get_annual_comparison(station_id: str, data_type: str,
                          years: list[int]) -> list[dict]:
    """多年同期对比（按月份）"""
    conn = get_connection()
    cursor = conn.cursor()
    result = []
    for year in years:
        cursor.execute("""
            SELECT
                substr(record_date, 6, 2) as month,
                ROUND(AVG(value), 2) as avg_val
            FROM hydrological_data
            WHERE station_id=? AND data_type=?
                AND record_date >= ? || '-01-01'
                AND record_date <= ? || '-12-31'
            GROUP BY month
            ORDER BY month
        """, (station_id, data_type, str(year), str(year)))
        rows = cursor.fetchall()
        result.append({"year": year, "months": [dict(r) for r in rows]})
    conn.close()
    return result


# ---- 预警管理 ----

def get_alert_rules(enabled_only: bool = False) -> list[dict]:
    conn = get_connection()
    cursor = conn.cursor()
    sql = "SELECT * FROM alert_rules"
    if enabled_only:
        sql += " WHERE enabled=1"
    sql += " ORDER BY station_id, data_type"
    cursor.execute(sql)
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_alert_rule(rule_id: int) -> Optional[dict]:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM alert_rules WHERE id=?", (rule_id,))
    row = cursor.fetchone()
    conn.close()
    return dict(row) if row else None


def save_alert_rule(station_id, data_type, rule_name, rule_type, threshold, severity, enabled, remark):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO alert_rules (station_id, data_type, rule_name, rule_type, threshold, severity, enabled, remark)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (station_id, data_type, rule_name, rule_type, threshold, severity, enabled, remark))
    conn.commit()
    row_id = cursor.lastrowid
    conn.close()
    return row_id


def update_alert_rule(rule_id, station_id, data_type, rule_name, rule_type, threshold, severity, enabled, remark):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE alert_rules SET station_id=?, data_type=?, rule_name=?, rule_type=?,
            threshold=?, severity=?, enabled=?, remark=?
        WHERE id=?
    """, (station_id, data_type, rule_name, rule_type, threshold, severity, enabled, remark, rule_id))
    updated = cursor.rowcount > 0
    conn.commit()
    conn.close()
    return updated


def delete_alert_rule(rule_id: int) -> bool:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM alert_rules WHERE id=?", (rule_id,))
    deleted = cursor.rowcount > 0
    conn.commit()
    conn.close()
    return deleted


def save_alert_record(rule_id, station_id, data_type, alert_type, severity, actual_value, threshold, message):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO alert_records (rule_id, station_id, data_type, alert_type, severity, actual_value, threshold, message)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (rule_id, station_id, data_type, alert_type, severity, actual_value, threshold, message))
    conn.commit()
    row_id = cursor.lastrowid
    conn.close()
    return row_id


def get_alert_records(limit: int = 100, unacknowledged_only: bool = False) -> list[dict]:
    conn = get_connection()
    cursor = conn.cursor()
    sql = "SELECT * FROM alert_records"
    if unacknowledged_only:
        sql += " WHERE acknowledged=0"
    sql += " ORDER BY triggered_at DESC LIMIT ?"
    cursor.execute(sql, (limit,))
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]


def acknowledge_alert(record_id: int) -> bool:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE alert_records SET acknowledged=1 WHERE id=?", (record_id,))
    updated = cursor.rowcount > 0
    conn.commit()
    conn.close()
    return updated


def get_alert_summary() -> dict:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) as total FROM alert_records")
    total = cursor.fetchone()["total"]
    cursor.execute("SELECT COUNT(*) as cnt FROM alert_records WHERE acknowledged=0")
    unack = cursor.fetchone()["cnt"]
    cursor.execute("SELECT COUNT(*) as cnt FROM alert_records WHERE severity='critical' AND acknowledged=0")
    critical = cursor.fetchone()["cnt"]
    cursor.execute("SELECT COUNT(*) as total FROM alert_rules WHERE enabled=1")
    rules = cursor.fetchone()["total"]
    conn.close()
    return {"total": total, "unacknowledged": unack, "critical": critical, "active_rules": rules}


# ---- 热力图数据 ----

def get_heatmap_data(station_id: str, data_type: str, year: int) -> list[dict]:
    conn = get_connection()
    cursor = conn.cursor()
    today = date.today().isoformat()
    sql = """
        SELECT record_date, value
        FROM hydrological_data
        WHERE station_id=? AND data_type=?
            AND record_date >= ? || '-01-01'
            AND record_date <= ? || '-12-31'
    """
    params: list = [station_id, data_type, str(year), str(year)]
    if year == int(today[:4]):
        sql += " AND record_date <= ?"
        params.append(today)
    sql += " ORDER BY record_date"
    cursor.execute(sql, params)
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]


# ======================================================================
# 系统日志
# ======================================================================

def add_log(module: str, action: str, detail: str = "",
            ip_address: str = "") -> int:
    """记录一条系统操作日志。"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO system_logs (module, action, detail, ip_address)
        VALUES (?, ?, ?, ?)
    """, (module, action, detail[:500], ip_address or ""))
    conn.commit()
    row_id = cursor.lastrowid
    conn.close()
    return row_id


def get_logs(limit: int = 500, module: str = "", keyword: str = "") -> list[dict]:
    """查询系统日志，可按模块与关键词过滤。"""
    conn = get_connection()
    sql = "SELECT * FROM system_logs WHERE 1=1"
    params: list = []
    if module:
        sql += " AND module=?"
        params.append(module)
    if keyword:
        sql += " AND (action LIKE ? OR detail LIKE ?)"
        kw = f"%{keyword}%"
        params.extend([kw, kw])
    sql += " ORDER BY created_at DESC, id DESC LIMIT ?"
    params.append(limit)
    rows = conn.execute(sql, params).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_log_modules() -> list[str]:
    """日志涉及的模块列表。"""
    conn = get_connection()
    rows = conn.execute(
        "SELECT DISTINCT module FROM system_logs ORDER BY module"
    ).fetchall()
    conn.close()
    return [r["module"] for r in rows]


def clear_logs(keep: int = 200) -> int:
    """清理旧日志，仅保留最近 keep 条。"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        DELETE FROM system_logs
        WHERE id NOT IN (SELECT id FROM system_logs ORDER BY id DESC LIMIT ?)
    """, (keep,))
    deleted = cursor.rowcount
    conn.commit()
    conn.close()
    return deleted


# ======================================================================
# 系统设置
# ======================================================================

DEFAULT_SETTINGS = {
    "system_name": "水情预测预警信息平台",
    "seasonal_period": "7",
    "min_quality_score": "60",
    "confidence_level": "0.95",
    "alert_auto_confirm": "0",
    "default_forecast_periods": "30",
}


def get_setting(key: str, default: str = "") -> str:
    conn = get_connection()
    row = conn.execute(
        "SELECT value FROM system_settings WHERE key=?", (key,)
    ).fetchone()
    conn.close()
    return row["value"] if row else default


def set_setting(key: str, value: str) -> None:
    conn = get_connection()
    conn.execute("""
        INSERT INTO system_settings (key, value, updated_at)
        VALUES (?, ?, datetime('now','localtime'))
        ON CONFLICT(key) DO UPDATE SET
            value=excluded.value,
            updated_at=datetime('now','localtime')
    """, (key, str(value)))
    conn.commit()
    conn.close()


def get_all_settings() -> dict:
    """返回全量设置（含默认值）。"""
    conn = get_connection()
    rows = conn.execute("SELECT key, value FROM system_settings").fetchall()
    conn.close()
    stored = {r["key"]: r["value"] for r in rows}
    merged = dict(DEFAULT_SETTINGS)
    merged.update(stored)
    return merged


# ======================================================================
# 数据库备份
# ======================================================================

def save_backup_record(file_name: str, file_size: int, note: str = "") -> int:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO backup_records (file_name, file_size, note)
        VALUES (?, ?, ?)
    """, (file_name, file_size, note))
    conn.commit()
    row_id = cursor.lastrowid
    conn.close()
    return row_id


def get_backup_records(limit: int = 100) -> list[dict]:
    conn = get_connection()
    rows = conn.execute("""
        SELECT * FROM backup_records
        ORDER BY created_at DESC, id DESC LIMIT ?
    """, (limit,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def delete_backup_record(record_id: int) -> bool:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM backup_records WHERE id=?", (record_id,))
    deleted = cursor.rowcount > 0
    conn.commit()
    conn.close()
    return deleted


def get_db_table_counts() -> dict:
    """各数据表的行数（用于系统概览）。"""
    tables = [
        "hydrological_data", "forecast_records", "ensemble_records",
        "model_training_records", "alert_rules", "alert_records",
        "data_imports", "imputation_records", "system_logs",
        "backup_records", "stations",
    ]
    conn = get_connection()
    counts = {}
    for table in tables:
        try:
            row = conn.execute(f"SELECT COUNT(*) as n FROM {table}").fetchone()
            counts[table] = row["n"]
        except Exception:
            counts[table] = 0
    conn.close()
    return counts


# ======================================================================
# 集成预测记录
# ======================================================================

def save_ensemble_record(station_id: str, data_type: str, weight_mode: str,
                         periods: int, member_models: str,
                         parameters: str, result_json: str) -> int:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO ensemble_records
            (station_id, data_type, weight_mode, periods, member_models,
             parameters, result_json)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (station_id, data_type, weight_mode, periods, member_models,
          parameters, result_json))
    conn.commit()
    row_id = cursor.lastrowid
    conn.close()
    return row_id


def get_ensemble_records(limit: int = 100) -> list[dict]:
    conn = get_connection()
    rows = conn.execute("""
        SELECT * FROM ensemble_records
        ORDER BY created_at DESC, id DESC LIMIT ?
    """, (limit,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def delete_ensemble_record(record_id: int) -> bool:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM ensemble_records WHERE id=?", (record_id,))
    deleted = cursor.rowcount > 0
    conn.commit()
    conn.close()
    return deleted


# ======================================================================
# 缺测插补记录
# ======================================================================

def save_imputation_record(station_id: str, data_type: str, method: str,
                           start_date: str, end_date: str,
                           missing_count: int, filled_count: int,
                           note: str = "") -> int:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO imputation_records
            (station_id, data_type, method, start_date, end_date,
             missing_count, filled_count, note)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (station_id, data_type, method, start_date, end_date,
          missing_count, filled_count, note))
    conn.commit()
    row_id = cursor.lastrowid
    conn.close()
    return row_id


def get_imputation_records(limit: int = 100) -> list[dict]:
    conn = get_connection()
    rows = conn.execute("""
        SELECT * FROM imputation_records
        ORDER BY created_at DESC, id DESC LIMIT ?
    """, (limit,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


# ======================================================================
# 站点与数据覆盖状态
# ======================================================================

def get_station_status() -> list[dict]:
    """每个站点的数据覆盖概况（用于仪表盘）。"""
    conn = get_connection()
    rows = conn.execute("""
        SELECT s.id, s.name,
               COALESCE(d.cnt, 0)        AS record_count,
               COALESCE(d.min_date, '')  AS min_date,
               COALESCE(d.max_date, '')  AS max_date,
               COALESCE(d.types, 0)      AS type_count,
               COALESCE(d.last_value, 0) AS last_value
        FROM stations s
        LEFT JOIN (
            SELECT station_id,
                   COUNT(*)                        AS cnt,
                   MIN(record_date)                AS min_date,
                   MAX(record_date)                AS max_date,
                   COUNT(DISTINCT data_type)       AS types,
                   (
                       SELECT h2.value FROM hydrological_data h2
                       WHERE h2.station_id = hydrological_data.station_id
                       ORDER BY h2.record_date DESC, h2.id DESC LIMIT 1
                   )                               AS last_value
            FROM hydrological_data
            GROUP BY station_id
        ) d ON d.station_id = s.id
        ORDER BY s.id
    """).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_type_stats() -> list[dict]:
    """各类型数据的量级与最新值概况。"""
    conn = get_connection()
    rows = conn.execute("""
        SELECT data_type,
               COUNT(*)                              AS record_count,
               ROUND(AVG(value), 3)                  AS avg_value,
               ROUND(MAX(value), 3)                  AS max_value,
               ROUND(MIN(value), 3)                  AS min_value,
               MIN(record_date)                      AS min_date,
               MAX(record_date)                      AS max_date
        FROM hydrological_data
        GROUP BY data_type
        ORDER BY data_type
    """).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_recent_alerts(limit: int = 10) -> list[dict]:
    """最近的预警记录（用于仪表盘）。"""
    conn = get_connection()
    rows = conn.execute("""
        SELECT * FROM alert_records
        ORDER BY triggered_at DESC, id DESC LIMIT ?
    """, (limit,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


# ======================================================================
# 预测记录补充操作
# ======================================================================

def delete_forecast_record(record_id: int) -> bool:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM forecast_records WHERE id=?", (record_id,))
    deleted = cursor.rowcount > 0
    conn.commit()
    conn.close()
    return deleted


def get_forecast_records_filtered(station_id: str = "", data_type: str = "",
                                  model_used: str = "",
                                  limit: int = 200) -> list[dict]:
    """带筛选条件的预测记录查询。"""
    conn = get_connection()
    sql = "SELECT * FROM forecast_records WHERE 1=1"
    params: list = []
    if station_id:
        sql += " AND station_id=?"
        params.append(station_id)
    if data_type:
        sql += " AND data_type=?"
        params.append(data_type)
    if model_used:
        sql += " AND model_used=?"
        params.append(model_used)
    sql += " ORDER BY created_at DESC, id DESC LIMIT ?"
    params.append(limit)
    rows = conn.execute(sql, params).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_available_years(station_id: str, data_type: str) -> list[int]:
    """该站点类型有观测数据的年份列表（升序）。"""
    conn = get_connection()
    rows = conn.execute("""
        SELECT DISTINCT substr(record_date, 1, 4) AS yr
        FROM hydrological_data
        WHERE station_id=? AND data_type=?
        ORDER BY yr
    """, (station_id, data_type)).fetchall()
    conn.close()
    return [int(r["yr"]) for r in rows]


def get_alert_stats(days: int = 30) -> dict:
    """预警记录多维统计：级别/类型/站点分布与近期趋势。"""
    conn = get_connection()
    cursor = conn.cursor()
    stats: dict = {}
    stats["total"] = cursor.execute("SELECT COUNT(*) FROM alert_records").fetchone()[0]
    stats["unacknowledged"] = cursor.execute(
        "SELECT COUNT(*) FROM alert_records WHERE acknowledged=0").fetchone()[0]
    stats["critical"] = cursor.execute(
        "SELECT COUNT(*) FROM alert_records WHERE severity='critical'").fetchone()[0]
    stats["by_severity"] = [dict(r) for r in cursor.execute(
        "SELECT severity, COUNT(*) cnt FROM alert_records GROUP BY severity ORDER BY cnt DESC")]
    stats["by_type"] = [dict(r) for r in cursor.execute(
        "SELECT data_type, COUNT(*) cnt FROM alert_records GROUP BY data_type ORDER BY cnt DESC")]
    stats["by_station"] = [dict(r) for r in cursor.execute(
        "SELECT station_id, COUNT(*) cnt FROM alert_records GROUP BY station_id ORDER BY cnt DESC")]
    # 近 days 天每日触发数
    rows = cursor.execute("""
        SELECT substr(triggered_at, 1, 10) AS d, COUNT(*) cnt
        FROM alert_records
        WHERE date(triggered_at) >= date('now', ?)
        GROUP BY d ORDER BY d
    """, (f"-{days} days",)).fetchall()
    stats["recent"] = [dict(r) for r in rows]
    stats["last_triggered_at"] = cursor.execute(
        "SELECT MAX(triggered_at) FROM alert_records").fetchone()[0]
    conn.close()
    return stats
