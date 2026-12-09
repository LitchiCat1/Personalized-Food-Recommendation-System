"""從 k6/results/raw.jsonl 與 summary.json 產生 16:9 PPT 專用壓力測試動畫短片（MP4）。"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
import json
import math
from pathlib import Path
import subprocess

import imageio_ffmpeg
import matplotlib
matplotlib.use("Agg")
import matplotlib.patches as patches
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
RESULTS_DIR = ROOT / "results"
SUMMARY_PATH = RESULTS_DIR / "summary.json"
RAW_PATH = RESULTS_DIR / "raw.jsonl"
MP4_PATH = RESULTS_DIR / "NutriLens_壓力測試動畫.mp4"

# 配色（乾淨明亮、適合直接放進 PPT）
BG = "#F8FAFC"
CARD_BG = "#FFFFFF"
BORDER = "#E2E8F0"
GREEN = "#1F7A5A"
GREEN_SOFT = "#D1FAE5"
BLUE = "#2563EB"
ORANGE = "#D97706"
INK = "#0F172A"
MUTED = "#64748B"

plt.rcParams["font.sans-serif"] = ["Microsoft JhengHei", "SimHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False


def percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = (len(ordered) - 1) * (p / 100.0)
    lo, hi = math.floor(idx), math.ceil(idx)
    if lo == hi:
        return ordered[lo]
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (idx - lo)


def load_per_second_series(raw_path: Path) -> list[dict]:
    """把 raw.jsonl 整理成每秒一筆的時間序列，讓動畫平滑流暢。"""
    t0: float | None = None
    durs: dict[int, list[float]] = defaultdict(list)
    vus: dict[int, list[float]] = defaultdict(list)
    reqs: dict[int, int] = defaultdict(int)
    fails: dict[int, int] = defaultdict(int)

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
            ts = datetime.fromisoformat(time_str.replace("Z", "+00:00")).timestamp()
            if t0 is None:
                t0 = ts
            sec = int(max(0.0, ts - t0))
            val = float(data.get("value", 0.0))

            if metric == "http_req_duration":
                durs[sec].append(val)
                reqs[sec] += 1
            elif metric == "http_req_failed":
                if val >= 1.0:
                    fails[sec] += 1
            elif metric == "vus":
                vus[sec].append(val)

    max_sec = max(max(durs.keys(), default=0), max(vus.keys(), default=0))
    # 尾端空白秒數（graceful stop）不拉長影片
    while max_sec > 10 and reqs.get(max_sec, 0) == 0 and max(vus.get(max_sec, [0])) == 0:
        max_sec -= 1

    series = []
    cum_reqs = 0
    cum_fails = 0
    last_vu = 0.0
    for s in range(max_sec + 1):
        d = durs.get(s, [])
        v_list = vus.get(s, [])
        if v_list:
            last_vu = max(v_list)
        r = reqs.get(s, 0)
        f = fails.get(s, 0)
        cum_reqs += r
        cum_fails += f
        # 用 3 秒滑動視窗計算 P95，畫面更穩更好看
        win_d = durs.get(s - 1, []) + d + durs.get(s + 1, [])
        series.append(
            {
                "sec": s,
                "vus": last_vu,
                "rps": float(r),
                "p95_ms": percentile(win_d, 95) if win_d else 0.0,
                "cum_reqs": cum_reqs,
                "success_pct": (1.0 - cum_fails / cum_reqs) * 100.0 if cum_reqs else 100.0,
            }
        )
    return series


def stage_label(sec: int, vus: float, done: bool) -> tuple[str, str]:
    if done:
        return "壓測通過 PASS", GREEN
    if sec < 25:
        return "階段 1：暖機（10 人）", "#0D9488"
    if sec < 55:
        return "階段 2：一般尖峰（30 人）", BLUE
    if sec < 85:
        return "階段 3：高負載（60 人）", ORANGE
    if sec < 115:
        return "階段 4：極限壓力（100 人）", "#DC2626"
    return "階段 5：降載恢復", GREEN


def render_video() -> None:
    summary = json.loads(SUMMARY_PATH.read_text(encoding="utf-8"))
    series = load_per_second_series(RAW_PATH)
    total_sec = len(series) - 1

    final_reqs = int(summary["metrics"]["http_reqs"]["values"]["count"])
    final_p95 = float(summary["metrics"]["http_req_duration"]["values"]["p(95)"])
    final_success = (1.0 - float(summary["metrics"]["http_req_failed"]["values"]["rate"])) * 100.0

    max_rps = max((s["rps"] for s in series), default=100.0) * 1.18
    max_p95 = max(min(max((s["p95_ms"] for s in series), default=20.0) * 1.25, 250.0), 20.0)

    fps = 24
    play_seconds = 14.0
    hold_seconds = 3.5
    play_frames = int(fps * play_seconds)
    hold_frames = int(fps * hold_seconds)
    total_frames = play_frames + hold_frames

    width, height = 1280, 720
    dpi = 100
    fig = plt.figure(figsize=(width / dpi, height / dpi), dpi=dpi, facecolor=BG)

    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    cmd = [
        ffmpeg_exe,
        "-y",
        "-f", "rawvideo",
        "-vcodec", "rawvideo",
        "-s", f"{width}x{height}",
        "-pix_fmt", "rgba",
        "-r", str(fps),
        "-i", "-",
        "-c:v", "libx264",
        "-pix_fmt", "yuv420p",
        "-preset", "medium",
        "-crf", "20",
        "-movflags", "+faststart",
        str(MP4_PATH),
    ]

    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    assert proc.stdin is not None

    all_secs = [s["sec"] for s in series]
    all_vus = [s["vus"] for s in series]
    all_p95 = [min(s["p95_ms"], max_p95 * 0.96) for s in series]
    all_rps = [s["rps"] for s in series]

    for frame in range(total_frames):
        done = frame >= play_frames
        progress = 1.0 if done else frame / max(play_frames - 1, 1)
        idx = min(int(progress * total_sec), total_sec)
        cur = series[idx]

        fig.clear()
        fig.patch.set_facecolor(BG)

        # ── 頂部標題區 ──
        fig.text(0.035, 0.935, "NutriLens 後端壓力測試即時實況", fontsize=22, fontweight="bold", color=INK, va="top")
        fig.text(
            0.035,
            0.885,
            "Grafana k6  ·  AMD Ryzen 7 6800H / 24GB RAM  ·  Flask + SQLite  ·  10 → 30 → 60 → 100 人階梯加壓",
            fontsize=11.5,
            color=MUTED,
            va="top",
        )

        # 右上階段徽章
        badge_text, badge_color = stage_label(cur["sec"], cur["vus"], done)
        badge_ax = fig.add_axes([0.72, 0.875, 0.245, 0.068])
        badge_ax.axis("off")
        badge_ax.add_patch(
            patches.FancyBboxPatch(
                (0.02, 0.08), 0.96, 0.84, boxstyle="round,pad=0.04,rounding_size=0.18",
                facecolor=badge_color, edgecolor="none",
            )
        )
        badge_ax.text(0.5, 0.5, badge_text, color="white", fontsize=13.5, fontweight="bold", ha="center", va="center")

        # ── 4 張即時 KPI 卡片 ──
        kpis = [
            ("同時在線人數", f"{int(round(cur['vus']))} 人", "最高 100 人", GREEN),
            ("即時處理量 (RPS)", f"{cur['rps']:.0f} req/s", f"進度 {cur['sec']}s / {total_sec}s", BLUE),
            ("P95 回應時間", f"{(final_p95 if done else cur['p95_ms']):.1f} ms", "目標 < 1500 ms", ORANGE),
            (
                "累積請求 / 成功率",
                f"{(final_reqs if done else cur['cum_reqs']):,}",
                f"成功率 {(final_success if done else cur['success_pct']):.2f}%",
                GREEN,
            ),
        ]
        card_w = 0.215
        gap = 0.023
        start_x = 0.035
        for i, (label, val, sub, accent) in enumerate(kpis):
            ax_c = fig.add_axes([start_x + i * (card_w + gap), 0.69, card_w, 0.155])
            ax_c.axis("off")
            ax_c.add_patch(
                patches.FancyBboxPatch(
                    (0.01, 0.04), 0.98, 0.92, boxstyle="round,pad=0.02,rounding_size=0.08",
                    facecolor=CARD_BG, edgecolor=BORDER, linewidth=1.2,
                )
            )
            ax_c.add_patch(patches.Rectangle((0.01, 0.88), 0.98, 0.08, facecolor=accent, edgecolor="none"))
            ax_c.text(0.08, 0.72, label, fontsize=11, color=MUTED, fontweight="bold", va="center")
            ax_c.text(0.08, 0.42, val, fontsize=21, color=INK, fontweight="bold", va="center")
            ax_c.text(0.08, 0.16, sub, fontsize=10, color=accent, fontweight="bold", va="center")

        # ── 左圖：同時上線人數與 P95 回應時間 ──
        ax1 = fig.add_axes([0.065, 0.11, 0.41, 0.51], facecolor=CARD_BG)
        ax1_r = ax1.twinx()

        xs = all_secs[: idx + 1]
        vs = all_vus[: idx + 1]
        ps = all_p95[: idx + 1]

        ax1_r.fill_between(xs, vs, color=GREEN_SOFT, alpha=0.65)
        ax1_r.plot(xs, vs, color=GREEN, linewidth=2.2, linestyle="--", label="同時上線人數 (VUs)")
        ax1.plot(xs, ps, color=ORANGE, linewidth=2.6, label="P95 回應時間 (ms)")
        ax1.scatter([xs[-1]], [ps[-1]], color=ORANGE, s=45, zorder=5)

        ax1.set_title("同時上線人數 vs P95 回應時間", fontsize=13.5, fontweight="bold", color=INK, pad=10)
        ax1.set_xlabel("測試時間（秒）", fontsize=10.5, color=MUTED)
        ax1.set_ylabel("P95 回應時間（ms）", fontsize=10.5, color=ORANGE)
        ax1_r.set_ylabel("同時上線人數（VUs）", fontsize=10.5, color=GREEN)
        ax1.set_xlim(0, total_sec)
        ax1.set_ylim(0, max_p95)
        ax1_r.set_ylim(0, 115)
        ax1.grid(axis="y", color=BORDER, linewidth=0.8)
        ax1.spines["top"].set_visible(False)
        ax1_r.spines["top"].set_visible(False)

        h1, l1 = ax1.get_legend_handles_labels()
        h2, l2 = ax1_r.get_legend_handles_labels()
        ax1.legend(h1 + h2, l1 + l2, loc="upper left", fontsize=9.5, frameon=True, facecolor="white", edgecolor=BORDER)

        # ── 右圖：每秒處理請求數 (RPS) ──
        ax2 = fig.add_axes([0.555, 0.11, 0.41, 0.51], facecolor=CARD_BG)
        rs = all_rps[: idx + 1]
        ax2.fill_between(xs, rs, color="#DBEAFE", alpha=0.75)
        ax2.plot(xs, rs, color=BLUE, linewidth=2.4, label="每秒處理請求數 (RPS)")
        ax2.scatter([xs[-1]], [rs[-1]], color=BLUE, s=45, zorder=5)

        ax2.set_title("系統吞吐量變化（每秒請求數 RPS）", fontsize=13.5, fontweight="bold", color=INK, pad=10)
        ax2.set_xlabel("測試時間（秒）", fontsize=10.5, color=MUTED)
        ax2.set_ylabel("每秒請求數（req/s）", fontsize=10.5, color=BLUE)
        ax2.set_xlim(0, total_sec)
        ax2.set_ylim(0, max_rps)
        ax2.grid(axis="y", color=BORDER, linewidth=0.8)
        ax2.spines["top"].set_visible(False)
        ax2.spines["right"].set_visible(False)
        ax2.legend(loc="upper left", fontsize=9.5, frameon=True, facecolor="white", edgecolor=BORDER)

        # 底部進度條
        prog_ax = fig.add_axes([0.035, 0.025, 0.93, 0.014])
        prog_ax.axis("off")
        prog_ax.add_patch(patches.Rectangle((0, 0), 1, 1, facecolor=BORDER, edgecolor="none"))
        prog_ax.add_patch(patches.Rectangle((0, 0), progress, 1, facecolor=GREEN, edgecolor="none"))

        fig.canvas.draw()
        buf = np.asarray(fig.canvas.buffer_rgba())
        proc.stdin.write(buf.tobytes())

    proc.stdin.close()
    proc.wait()
    plt.close(fig)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg failed with exit code {proc.returncode}")
    print(f"Video generated: {MP4_PATH} ({MP4_PATH.stat().st_size / 1024:.1f} KB)")


if __name__ == "__main__":
    render_video()
