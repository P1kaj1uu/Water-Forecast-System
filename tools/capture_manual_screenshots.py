#!/usr/bin/env python3
"""Capture verified UI screenshots for the software copyright operation manual."""

from __future__ import annotations

import argparse
import json
import uuid
from pathlib import Path
from urllib import parse, request

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright


def post_json(url: str, payload: dict) -> dict:
    req = request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with request.urlopen(req, timeout=180) as resp:
        return json.loads(resp.read().decode("utf-8"))


def post_form(url: str, payload: dict) -> None:
    req = request.Request(
        url,
        data=parse.urlencode(payload).encode("utf-8"),
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    with request.urlopen(req, timeout=30):
        return


def post_csv(url: str, filename: str, content: str, fields: dict) -> None:
    boundary = f"----WaterManual{uuid.uuid4().hex}"
    parts: list[bytes] = []
    for key, value in fields.items():
        parts.append(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{key}\"\r\n\r\n{value}\r\n".encode("utf-8")
        )
    parts.append(
        (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; "
            f"filename=\"{filename}\"\r\nContent-Type: text/csv\r\n\r\n"
        ).encode("utf-8") + content.encode("utf-8") + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode("utf-8"))
    req = request.Request(
        url,
        data=b"".join(parts),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    with request.urlopen(req, timeout=30):
        return


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:5010")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)

    # Populate only the disposable documentation instance.
    post_form(
        f"{args.base}/api/data/demo",
        {"start": "2021-01-01", "end": "2026-08-30"},
    )
    post_csv(
        f"{args.base}/data/import",
        "2026年8月水文日报.csv",
        "station_id,data_type,record_date,value,remark\n"
        "station_a,flow,2026-08-28,62.40,人工复核\n"
        "station_b,water_level,2026-08-28,13.85,设备自动采集\n"
        "station_c,rainfall,2026-08-28,8.20,雨量站日报\n",
        {"source_name": "水文自动监测日报", "source_org": "流域水文水资源中心", "collected_by": "数据管理员"},
    )
    post_form(
        f"{args.base}/alerts/add",
        {
            "station_id": "station_a",
            "data_type": "flow",
            "rule_name": "上游干流径流量上限预警",
            "rule_type": "upper",
            "threshold": "100",
            "severity": "critical",
            "enabled": "1",
            "remark": "汛期日常监测规则",
        },
    )
    post_json(
        f"{args.base}/api/alert-check",
        {"station_id": "station_a", "data_type": "flow", "value": 126.8},
    )
    try:
        post_json(
            f"{args.base}/api/forecast",
            {
                "station_id": "station_a",
                "data_type": "flow",
                "model": "naive",
                "periods": 30,
                "validation_days": 30,
            },
        )
    except Exception as exc:
        print(f"forecast preparation skipped: {exc}")
    post_form(f"{args.base}/api/system/backup", {"note": "操作手册截图演示备份"})

    chrome = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=chrome)
        page = browser.new_page(viewport={"width": 1440, "height": 960}, device_scale_factor=1)
        page.on("console", lambda msg: print(f"console {msg.type}: {msg.text}") if msg.type == "error" else None)

        def open_page(path: str, name: str, wait_ms: int = 1200, scroll: int = 0) -> None:
            page.goto(f"{args.base}{path}", wait_until="networkidle", timeout=60000)
            page.wait_for_timeout(wait_ms)
            if scroll:
                page.evaluate(f"window.scrollTo(0, {scroll})")
                page.wait_for_timeout(350)
            page.screenshot(path=str(out / f"{name}.png"), full_page=False)

        open_page("/", "01_dashboard", 2500)
        open_page("/data", "02_data")
        open_page("/data/add", "03_data_add")
        open_page("/quality?station=station_a&type=flow", "04_quality")

        open_page("/imputation", "05_imputation")
        page.locator("#im-run").click()
        page.wait_for_timeout(1800)
        page.screenshot(path=str(out / "06_imputation_result.png"), full_page=False)

        open_page("/analysis", "07_analysis")
        page.locator("button[type=submit]").click()
        page.wait_for_timeout(2200)
        page.screenshot(path=str(out / "08_analysis_result.png"), full_page=False)

        open_page("/trend", "09_trend")
        page.locator("#tr-run").click()
        page.wait_for_timeout(1800)
        page.screenshot(path=str(out / "10_trend_result.png"), full_page=False)

        open_page("/frequency", "11_frequency")
        page.locator("#fq-run").click()
        page.wait_for_timeout(1800)
        page.screenshot(path=str(out / "12_frequency_result.png"), full_page=False)

        open_page("/compare", "13_compare")
        page.locator(".cf-station").nth(1).check()
        page.locator(".cf-station").nth(2).check()
        page.locator("#cf-form button[type=submit]").click()
        page.wait_for_timeout(1600)
        page.screenshot(path=str(out / "14_compare_result.png"), full_page=False)

        open_page("/forecast", "15_forecast")
        page.locator("#fw-type").select_option("flow")
        page.locator("#fw-model").select_option("naive")
        page.locator("#fw-periods").fill("30")
        page.locator("form").first.locator("button[type=submit]").click()
        try:
            page.wait_for_selector("#fw-result", state="visible", timeout=120000)
            page.wait_for_timeout(1500)
            page.screenshot(path=str(out / "16_forecast_result.png"), full_page=False)
        except PlaywrightTimeoutError:
            print("forecast result screenshot timed out")

        open_page("/ensemble", "17_ensemble")
        page.locator("#en-run").click()
        try:
            page.wait_for_selector("#en-result", state="visible", timeout=120000)
            page.wait_for_timeout(1500)
            page.screenshot(path=str(out / "18_ensemble_result.png"), full_page=False)
        except PlaywrightTimeoutError:
            print("ensemble result screenshot timed out")

        open_page("/records", "19_records")
        open_page("/records/1", "28_record_detail", 1800)
        open_page("/alerts", "20_alert_rules")
        open_page("/alerts/add", "21_alert_add")
        open_page("/alert-records", "22_alert_records")
        open_page("/stations", "23_stations")
        open_page("/stations/edit/station_a", "24_station_edit")
        open_page("/training", "25_training")
        open_page("/system", "26_system")
        open_page("/about", "27_about")
        browser.close()

    print(f"captured {len(list(out.glob('*.png')))} screenshots in {out}")


if __name__ == "__main__":
    main()
