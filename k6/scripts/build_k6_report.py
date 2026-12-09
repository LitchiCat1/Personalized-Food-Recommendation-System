"""讀取 Grafana k6 壓測結果，產出 3 張中文圖表與大學畢業專題用的 Word 報告。"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
import json
import math
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Inches, Pt, RGBColor

ROOT = Path(__file__).resolve().parent.parent
RESULTS_DIR = ROOT / "results"
SUMMARY_PATH = RESULTS_DIR / "summary.json"
RAW_PATH = RESULTS_DIR / "raw.jsonl"
DOCX_PATH = RESULTS_DIR / "NutriLens_壓力測試報告.docx"

# 配色（與 NutriLens 主色一致）
GREEN = "#1F7A5A"
LIGHT_GREEN = "#E8F5EF"
BLUE = "#2B6CB0"
ORANGE = "#D97706"
RED = "#DC2626"
INK = "#1F2937"
MUTED = "#6B7280"
GRID = "#E5E7EB"

plt.rcParams["font.sans-serif"] = ["Microsoft JhengHei", "SimHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

ENDPOINT_LABELS = [
    ("dur_health", "健康檢查\n(GET /health)"),
    ("dur_metadata", "醫療與過敏原規則\n(GET /medical-metadata)"),
    ("dur_user_profile", "個人健康檔案\n(GET /user)"),
    ("dur_records_get", "歷史飲食紀錄\n(GET /records)"),
    ("dur_record_write", "新增飲食紀錄\n(POST /record)"),
    ("dur_record_delete", "刪除飲食紀錄\n(DELETE /records)"),
]


def percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = (len(ordered) - 1) * (p / 100.0)
    lo = math.floor(idx)
    hi = math.ceil(idx)
    if lo == hi:
        return ordered[lo]
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (idx - lo)


def parse_raw_timeseries(raw_path: Path, bucket_sec: int = 5):
    """從 k6 raw.jsonl 整理每 5 秒區間的 VUs、平均延遲、P95 延遲、RPS 與錯誤數。"""
    t0: float | None = None
    durations_by_bucket: dict[int, list[float]] = defaultdict(list)
    vus_by_bucket: dict[int, list[float]] = defaultdict(list)
    reqs_by_bucket: dict[int, int] = defaultdict(int)
    fails_by_bucket: dict[int, int] = defaultdict(int)

    with raw_path.open("r", encoding="utf-8") as fh:
        for line in fh:
            if not line.strip():
                continue
            item = json.loads(line)
            if item.get("type") != "Point":
                continue
            metric = item.get("metric")
            if metric not in ("http_req_duration", "http_req_failed", "vus"):
                continue
            data = item.get("data", {})
            time_str = data.get("time")
            if not time_str:
                continue
            # Python 3.11+ fromisoformat 支援 Z 與高精準小數秒
            ts = datetime.fromisoformat(time_str.replace("Z", "+00:00")).timestamp()
            if t0 is None:
                t0 = ts
            elapsed = max(0.0, ts - t0)
            bucket = int(elapsed // bucket_sec) * bucket_sec
            val = float(data.get("value", 0.0))

            if metric == "http_req_duration":
                durations_by_bucket[bucket].append(val)
                reqs_by_bucket[bucket] += 1
            elif metric == "http_req_failed":
                if val >= 1.0:
                    fails_by_bucket[bucket] += 1
            elif metric == "vus":
                vus_by_bucket[bucket].append(val)

    all_buckets = sorted(set(durations_by_bucket) | set(vus_by_bucket))
    all_durations: list[float] = []
    series = []
    for b in all_buckets:
        durs = durations_by_bucket.get(b, [])
        all_durations.extend(durs)
        vus_list = vus_by_bucket.get(b, [])
        req_count = reqs_by_bucket.get(b, 0)
        fail_count = fails_by_bucket.get(b, 0)
        series.append(
            {
                "sec": b,
                "vus": max(vus_list) if vus_list else 0.0,
                "avg_ms": sum(durs) / len(durs) if durs else 0.0,
                "p95_ms": percentile(durs, 95) if durs else 0.0,
                "rps": req_count / bucket_sec,
                "fail_rate_pct": (fail_count / req_count * 100.0) if req_count else 0.0,
            }
        )
    return series, percentile(all_durations, 99)


def plot_vus_and_latency(series: list[dict], out_path: Path) -> None:
    secs = [s["sec"] for s in series]
    vus = [s["vus"] for s in series]
    avg_ms = [s["avg_ms"] for s in series]
    p95_ms = [s["p95_ms"] for s in series]

    fig, ax1 = plt.subplots(figsize=(9.5, 4.8), dpi=200)
    ax2 = ax1.twinx()

    ax2.fill_between(secs, vus, color="#D1FAE5", alpha=0.55, label="同時上線人數（VUs）")
    ax2.plot(secs, vus, color=GREEN, linestyle="--", linewidth=1.6, alpha=0.8)

    l1 = ax1.plot(secs, avg_ms, color=BLUE, linewidth=2.2, marker="o", markersize=3.5, label="平均回應時間（ms）")
    l2 = ax1.plot(secs, p95_ms, color=ORANGE, linewidth=2.2, marker="s", markersize=3.5, label="P95 回應時間（ms）")

    ax1.set_title("加壓過程：同時上線人數與回應時間變化", fontsize=14, fontweight="bold", color=INK, pad=14)
    ax1.set_xlabel("測試經過時間（秒）", fontsize=11, color=INK)
    ax1.set_ylabel("回應時間（毫秒 ms）", fontsize=11, color=INK)
    ax2.set_ylabel("同時上線人數（VUs）", fontsize=11, color=GREEN)
    ax1.set_ylim(bottom=0)
    ax2.set_ylim(0, max(max(vus, default=100) * 1.15, 110))
    ax1.grid(axis="y", color=GRID, linestyle="-", linewidth=0.8)
    ax1.spines["top"].set_visible(False)
    ax2.spines["top"].set_visible(False)

    # 合併圖例
    handles1, labels1 = ax1.get_legend_handles_labels()
    handles2, labels2 = ax2.get_legend_handles_labels()
    ax1.legend(handles1 + handles2, labels1 + labels2, loc="upper left", frameon=True, facecolor="white", edgecolor=GRID)

    fig.tight_layout()
    fig.savefig(out_path, dpi=200)
    plt.close(fig)


def plot_endpoint_latency(summary: dict, out_path: Path) -> None:
    metrics = summary.get("metrics", {})
    labels = []
    avgs = []
    p95s = []

    for key, label in ENDPOINT_LABELS:
        vals = metrics.get(key, {}).get("values", {})
        labels.append(label)
        avgs.append(float(vals.get("avg", 0.0)))
        p95s.append(float(vals.get("p(95)", 0.0)))

    x = np.arange(len(labels))
    width = 0.36

    fig, ax = plt.subplots(figsize=(9.5, 4.8), dpi=200)
    b1 = ax.bar(x - width / 2, avgs, width, label="平均回應時間（ms）", color=GREEN)
    b2 = ax.bar(x + width / 2, p95s, width, label="P95 回應時間（ms）", color=BLUE)

    ax.set_title("各主要功能 API 回應時間比較（越低越快）", fontsize=14, fontweight="bold", color=INK, pad=14)
    ax.set_ylabel("回應時間（毫秒 ms）", fontsize=11, color=INK)
    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontsize=9.5, color=INK)
    ax.set_ylim(0, max(max(p95s, default=10) * 1.25, 20))
    ax.grid(axis="y", color=GRID, linestyle="-", linewidth=0.8)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(frameon=True, facecolor="white", edgecolor=GRID)

    for bars in (b1, b2):
        for bar in bars:
            h = bar.get_height()
            ax.text(
                bar.get_x() + bar.get_width() / 2,
                h + max(max(p95s, default=10) * 0.02, 0.5),
                f"{h:.1f}",
                ha="center",
                va="bottom",
                fontsize=8.5,
                color=INK,
            )

    fig.tight_layout()
    fig.savefig(out_path, dpi=200)
    plt.close(fig)


def plot_rps_and_errors(series: list[dict], overall_success_pct: float, out_path: Path) -> None:
    secs = [s["sec"] for s in series]
    rps = [s["rps"] for s in series]
    vus = [s["vus"] for s in series]

    fig, ax1 = plt.subplots(figsize=(9.5, 4.4), dpi=200)
    ax2 = ax1.twinx()

    ax1.bar(secs, rps, width=3.8, color=GREEN, alpha=0.82, label="每秒處理請求數（RPS）")
    ax2.plot(secs, vus, color=BLUE, linewidth=2.0, linestyle="--", label="同時上線人數（VUs）")

    ax1.set_title(
        f"系統吞吐量（RPS）隨負載變化（整體請求成功率：{overall_success_pct:.2f}%）",
        fontsize=13.5,
        fontweight="bold",
        color=INK,
        pad=14,
    )
    ax1.set_xlabel("測試經過時間（秒）", fontsize=11, color=INK)
    ax1.set_ylabel("每秒請求數（req/s）", fontsize=11, color=INK)
    ax2.set_ylabel("同時上線人數（VUs）", fontsize=11, color=BLUE)
    ax1.set_ylim(bottom=0)
    ax2.set_ylim(0, max(max(vus, default=100) * 1.15, 110))
    ax1.grid(axis="y", color=GRID, linestyle="-", linewidth=0.8)
    ax1.spines["top"].set_visible(False)
    ax2.spines["top"].set_visible(False)

    h1, l1 = ax1.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax1.legend(h1 + h2, l1 + l2, loc="upper left", frameon=True, facecolor="white", edgecolor=GRID)

    fig.tight_layout()
    fig.savefig(out_path, dpi=200)
    plt.close(fig)


def set_cell_shading(cell, fill_hex: str) -> None:
    shading = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>')
    cell._tc.get_or_add_tcPr().append(shading)


def set_table_borders(table, color: str = "D1D5DB") -> None:
    tbl_pr = table._tbl.tblPr
    borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        f'<w:top w:val="single" w:sz="4" w:space="0" w:color="{color}"/>'
        f'<w:bottom w:val="single" w:sz="6" w:space="0" w:color="{color}"/>'
        f'<w:insideH w:val="single" w:sz="4" w:space="0" w:color="{color}"/>'
        f'<w:left w:val="none"/><w:right w:val="none"/><w:insideV w:val="none"/>'
        f"</w:tblBorders>"
    )
    tbl_pr.append(borders)


def add_styled_table(doc: Document, headers: list[str], rows: list[list[str]]) -> None:
    table = doc.add_table(rows=1 + len(rows), cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    set_table_borders(table)

    hdr_cells = table.rows[0].cells
    for idx, text in enumerate(headers):
        hdr_cells[idx].text = text
        set_cell_shading(hdr_cells[idx], "E8F5EF")
        for p in hdr_cells[idx].paragraphs:
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT if idx == 0 else WD_ALIGN_PARAGRAPH.RIGHT
            for r in p.runs:
                r.bold = True
                r.font.size = Pt(10)
                r.font.color.rgb = RGBColor(0x1F, 0x29, 0x37)

    for r_idx, row in enumerate(rows):
        cells = table.rows[r_idx + 1].cells
        bg = "F9FAFB" if r_idx % 2 == 1 else "FFFFFF"
        for c_idx, val in enumerate(row):
            cells[c_idx].text = val
            set_cell_shading(cells[c_idx], bg)
            for p in cells[c_idx].paragraphs:
                p.alignment = WD_ALIGN_PARAGRAPH.LEFT if c_idx == 0 else WD_ALIGN_PARAGRAPH.RIGHT
                for r in p.runs:
                    r.font.size = Pt(10)
                    r.font.color.rgb = RGBColor(0x1F, 0x29, 0x37)


def add_heading(doc: Document, text: str) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(14)
    p.paragraph_format.space_after = Pt(6)
    run = p.add_run(text)
    run.bold = True
    run.font.size = Pt(14)
    run.font.color.rgb = RGBColor(0x1F, 0x7A, 0x5A)


def add_body(doc: Document, text: str) -> None:
    p = doc.add_paragraph(text)
    p.paragraph_format.space_after = Pt(6)
    p.paragraph_format.line_spacing = 1.35
    for run in p.runs:
        run.font.size = Pt(10.5)
        run.font.color.rgb = RGBColor(0x1F, 0x29, 0x37)


def build_docx(summary: dict, series: list[dict], chart_paths: list[Path], raw_p99_ms: float) -> None:
    metrics = summary.get("metrics", {})
    http_reqs = metrics.get("http_reqs", {}).get("values", {})
    http_dur = metrics.get("http_req_duration", {}).get("values", {})
    http_failed = metrics.get("http_req_failed", {}).get("values", {})
    checks = metrics.get("checks", {}).get("values", {})

    total_reqs = int(http_reqs.get("count", 0))
    avg_rps = float(http_reqs.get("rate", 0.0))
    peak_rps = max((s["rps"] for s in series), default=avg_rps)
    avg_ms = float(http_dur.get("avg", 0.0))
    med_ms = float(http_dur.get("med", 0.0))
    p95_ms = float(http_dur.get("p(95)", 0.0))
    p99_ms = float(http_dur.get("p(99)", 0.0)) or raw_p99_ms
    max_ms = float(http_dur.get("max", 0.0))
    fail_rate = float(http_failed.get("rate", 0.0)) * 100.0
    success_rate = 100.0 - fail_rate
    check_rate = float(checks.get("rate", 1.0)) * 100.0

    doc = Document()
    for section in doc.sections:
        section.top_margin = Cm(2.0)
        section.bottom_margin = Cm(2.0)
        section.left_margin = Cm(2.2)
        section.right_margin = Cm(2.2)

    normal = doc.styles["Normal"]
    normal.font.name = "Microsoft JhengHei"
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft JhengHei")

    # 標題
    title_p = doc.add_paragraph()
    title_p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    title_p.paragraph_format.space_after = Pt(4)
    t_run = title_p.add_run("NutriLens 個人化飲食推薦系統 — 壓力測試報告")
    t_run.bold = True
    t_run.font.size = Pt(20)
    t_run.font.color.rgb = RGBColor(0x11, 0x18, 0x27)

    meta_p = doc.add_paragraph(
        f"測試日期：{datetime.now().strftime('%Y-%m-%d %H:%M')}　｜　測試工具：Grafana k6 v2.4.0　｜　系統版本：v1.0.6"
    )
    meta_p.paragraph_format.space_after = Pt(12)
    for r in meta_p.runs:
        r.font.size = Pt(9.5)
        r.font.color.rgb = RGBColor(0x6B, 0x72, 0x80)

    # 一、測試目的與環境
    add_heading(doc, "一、測試目的與環境")
    add_body(
        doc,
        "這份測試的目的是確認 NutriLens 後端伺服器在多人同時使用時，畫面資料能不能正常載入、反應速度會不會變慢，以及本機 SQLite 資料庫在多人同時讀寫時會不會卡住或出錯。",
    )
    add_styled_table(
        doc,
        ["項目", "內容"],
        [
            ["處理器（CPU）", "AMD Ryzen 7 6800H"],
            ["顯示卡（GPU）", "NVIDIA GeForce RTX 3060 Laptop"],
            ["記憶體（RAM）", "DDR5-4800 24GB"],
            ["後端架構", "Python Flask + Waitress + SQLite（本機 127.0.0.1:5000）"],
            ["壓力測試工具", "Grafana k6 v2.4.0"],
        ],
    )

    # 二、怎麼測（測試流程）
    add_heading(doc, "二、測試方法與加壓流程")
    add_body(
        doc,
        "我們使用業界常用的開源壓測工具 Grafana k6，模擬真實使用者登入後操作系統的流程，並分成四個階段逐步增加同時在線人數：10 人（暖機）→ 30 人（一般尖峰）→ 60 人（高負載）→ 100 人（極限壓力），最後降回 0 人觀察恢復狀況，全程約 2 分鐘。",
    )
    add_body(
        doc,
        "每位虛擬使用者每輪都會依序呼叫：健康檢查、醫療與過敏原規則、讀取個人健康檔案、讀取歷史飲食紀錄，並每 5 輪執行一次「新增飲食紀錄後再刪除」，用來實測 SQLite 寫入鎖定表現，同時確保不殘留測試垃圾資料。為避免消耗外部 AI 模型與 Google Maps 付費額度，本次壓測專注在本系統自身的後端與資料庫效能。",
    )

    # 三、整體測試結果
    add_heading(doc, "三、整體測試結果總覽")
    status_text = "通過" if (p95_ms < 1500 and fail_rate < 2.0 and check_rate > 98.0) else "部分超標（需注意瓶頸）"
    add_body(
        doc,
        f"本次測試共送出 {total_reqs:,} 次請求，整體請求成功率為 {success_rate:.2f}%（功能檢查通過率 {check_rate:.2f}%），"
        f"平均每秒處理 {avg_rps:.1f} 次請求（最高達 {peak_rps:.1f} req/s）。"
        f"所有請求的平均回應時間為 {avg_ms:.1f} 毫秒，95% 的請求在 {p95_ms:.1f} 毫秒內完成，綜合判定：{status_text}。",
    )
    add_styled_table(
        doc,
        ["指標項目", "實測數值", "目標標準", "結果"],
        [
            ["總請求次數", f"{total_reqs:,} 次", "—", "完成"],
            ["平均每秒請求數（RPS）", f"{avg_rps:.1f} req/s（峰值 {peak_rps:.1f}）", "—", "正常"],
            ["請求成功率", f"{success_rate:.2f}%（失敗率 {fail_rate:.2f}%）", "> 98%", "通過" if fail_rate < 2.0 else "未通過"],
            ["功能內容檢查通過率", f"{check_rate:.2f}%", "> 98%", "通過" if check_rate > 98.0 else "未通過"],
            ["平均回應時間", f"{avg_ms:.1f} ms（中位數 {med_ms:.1f} ms）", "越低越好", "良好"],
            ["P95 回應時間（95% 請求）", f"{p95_ms:.1f} ms", "< 1500 ms", "通過" if p95_ms < 1500 else "未通過"],
            ["P99 回應時間（99% 請求）", f"{p99_ms:.1f} ms（最慢 {max_ms:.1f} ms）", "< 3000 ms", "通過" if p99_ms < 3000 else "未通過"],
        ],
    )

    # 四、加壓過程趨勢分析
    add_heading(doc, "四、加壓過程趨勢分析")
    add_body(
        doc,
        "下圖呈現隨著同時在線人數從 10 人一路拉高到 100 人時，系統回應時間與每秒處理量（RPS）的變化情形。",
    )
    doc.add_picture(str(chart_paths[0]), width=Inches(6.2))
    doc.add_picture(str(chart_paths[2]), width=Inches(6.2))

    # 五、各功能 API 表現比較
    add_heading(doc, "五、各功能 API 表現比較")
    add_body(
        doc,
        "以下比較 6 個主要 API 的平均與 P95 回應時間。可以看出純讀取資料（例如個人檔案、歷史紀錄、醫療規則）速度非常快；而牽涉到 SQLite 寫入與刪除的「新增／刪除飲食紀錄」因為同一時間只能有一個請求寫入檔案，耗時會略高一些，但整體仍在流暢範圍內。",
    )
    doc.add_picture(str(chart_paths[1]), width=Inches(6.2))

    ep_rows = []
    for key, label in ENDPOINT_LABELS:
        vals = metrics.get(key, {}).get("values", {})
        clean_name = label.replace("\n", " ")
        ep_rows.append(
            [
                clean_name,
                f"{float(vals.get('avg', 0.0)):.1f} ms",
                f"{float(vals.get('med', 0.0)):.1f} ms",
                f"{float(vals.get('p(95)', 0.0)):.1f} ms",
                f"{float(vals.get('max', 0.0)):.1f} ms",
            ]
        )
    add_styled_table(doc, ["功能 API", "平均", "中位數", "P95", "最慢"], ep_rows)

    # 六、結論與後續建議
    add_heading(doc, "六、結論與後續建議")
    add_body(
        doc,
        f"1. 專題展示與日常使用綽綽有餘：在這台配備 Ryzen 7 6800H 與 24GB 記憶體的筆電上，NutriLens 後端在最高 100 人同時在線的壓力下，仍維持 {success_rate:.2f}% 成功率與 {p95_ms:.1f} ms 的 P95 回應速度，對於畢業專題口試、現場 Demo 或小型班級／實驗室同時試用都完全足夠。",
    )
    add_body(
        doc,
        "2. 測試範圍說明：本次測試是在本機直連後端，且未包含外部 AI 辨識圖片與 Google Places 查詢。實際透過 Tailscale 對外連線時，會多出網路傳輸延遲；呼叫 AI 拍照辨識時，等待時間主要取決於外部 AI 模型的回應速度。",
    )
    add_body(
        doc,
        "3. 未來擴充方向：若日後要開放給數百人以上的公開用戶長期使用，建議將資料庫從單檔 SQLite 升級為 PostgreSQL，並搭配 Redis 快取與多台主機負載平衡，即可進一步提升大量寫入時的併發能力。",
    )

    doc.save(DOCX_PATH)
    print(f"Report generated: {DOCX_PATH}")


def main() -> None:
    if not SUMMARY_PATH.exists() or not RAW_PATH.exists():
        raise FileNotFoundError("找不到 k6/results/summary.json 或 raw.jsonl，請先執行 k6 壓測。")

    summary = json.loads(SUMMARY_PATH.read_text(encoding="utf-8"))
    series, raw_p99_ms = parse_raw_timeseries(RAW_PATH, bucket_sec=5)
    fail_rate = float(summary.get("metrics", {}).get("http_req_failed", {}).get("values", {}).get("rate", 0.0)) * 100.0
    overall_success_pct = 100.0 - fail_rate

    c1 = RESULTS_DIR / "01-vus-and-latency.png"
    c2 = RESULTS_DIR / "02-endpoint-latency.png"
    c3 = RESULTS_DIR / "03-rps-and-errors.png"

    plot_vus_and_latency(series, c1)
    plot_endpoint_latency(summary, c2)
    plot_rps_and_errors(series, overall_success_pct, c3)
    build_docx(summary, series, [c1, c2, c3], raw_p99_ms)


if __name__ == "__main__":
    main()
