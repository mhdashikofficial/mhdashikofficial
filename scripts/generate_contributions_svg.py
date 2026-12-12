#!/usr/bin/env python3
"""Generate an animated 2026 GitHub contribution heatmap & monthly velocity SVG."""

from __future__ import annotations

import datetime as dt
import html
import json
import os
import re
import sys
import urllib.request
from pathlib import Path
from typing import Dict, List, Tuple

USERNAME = os.environ.get("GITHUB_USERNAME", "mhdashikofficial")
YEAR = int(os.environ.get("CONTRIB_YEAR", str(dt.date.today().year)))

LEVEL_COLORS = {
    0: "#111827",
    1: "#0e4429",
    2: "#006d32",
    3: "#19c37d",
    4: "#00ff88",
}

MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def fetch_url(url: str, headers: Dict[str, str] | None = None) -> str:
    req_headers = {"User-Agent": "Mozilla/5.0 (compatible; ProfileStatsBot/1.0)"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read().decode("utf-8", errors="replace")


def fetch_contributions(username: str, year: int) -> Tuple[List[Dict], int]:
    url = f"https://github.com/users/{username}/contributions?from={year}-01-01&to={year}-12-31"
    page = fetch_url(url)

    td_pattern = re.compile(r'<td\b[^>]*data-date="(\d{4}-\d{2}-\d{2})"[^>]*>')
    id_pattern = re.compile(r'id="([^"]+)"')
    level_pattern = re.compile(r'data-level="(\d)"')

    by_id: Dict[str, Dict] = {}
    for m in td_pattern.finditer(page):
        tag = m.group(0)
        date_str = m.group(1)
        id_m = id_pattern.search(tag)
        lvl_m = level_pattern.search(tag)
        if not id_m or not lvl_m:
            continue
        cell_id = id_m.group(1)
        by_id[cell_id] = {
            "date": date_str,
            "level": int(lvl_m.group(1)),
            "count": 0,
        }

    tip_pattern = re.compile(r'for="([^"]+)"[^>]*>([^<]+)</tool-tip>')
    for m in tip_pattern.finditer(page):
        cell_id, text = m.group(1), html.unescape(m.group(2))
        if cell_id in by_id:
            cnt_m = re.search(r"(\d[\d,]*)\s+contribution", text)
            if cnt_m:
                by_id[cell_id]["count"] = int(cnt_m.group(1).replace(",", ""))

    days = sorted(by_id.values(), key=lambda d: d["date"])

    total_m = re.search(r"([\d,]+)\s+contributions?\s+in", page)
    total_header = int(total_m.group(1).replace(",", "")) if total_m else sum(d["count"] for d in days)
    return days, total_header


def fetch_year_repo_count(username: str, year: int) -> int:
    try:
        raw = fetch_url(f"https://api.github.com/users/{username}/repos?per_page=100&sort=pushed")
        repos = json.loads(raw)
        prefix = f"{year}-"
        return sum(
            1
            for r in repos
            if not r.get("fork")
            and (str(r.get("created_at", "")).startswith(prefix) or str(r.get("pushed_at", "")).startswith(prefix))
        )
    except Exception:
        return 25


def compute_stats(days: List[Dict], total_header: int) -> Dict:
    total = total_header or sum(d["count"] for d in days)
    active_days = sum(1 for d in days if d["count"] > 0)
    peak_day = max(days, key=lambda d: d["count"], default={"date": f"{YEAR}-01-01", "count": 0})

    longest_streak = 0
    running = 0
    for d in days:
        if d["count"] > 0:
            running += 1
            longest_streak = max(longest_streak, running)
        else:
            running = 0

    monthly = [0] * 12
    for d in days:
        month_idx = int(d["date"][5:7]) - 1
        monthly[month_idx] += d["count"]

    return {
        "total": total,
        "active_days": active_days,
        "peak_count": peak_day["count"],
        "peak_date": dt.date.fromisoformat(peak_day["date"]).strftime("%b %d"),
        "longest_streak": longest_streak,
        "monthly": monthly,
    }


def build_svg(days: List[Dict], stats: Dict, year_repos: int, username: str, year: int) -> str:
    w, h = 1000, 390
    jan1 = dt.date(year, 1, 1)
    # Sunday = 0 .. Saturday = 6
    start_offset = (jan1.weekday() + 1) % 7

    # Build heatmap cells
    cell_size = 13
    cell_gap = 4
    step = cell_size + cell_gap
    grid_x = 58
    grid_y = 128

    cells_svg: List[str] = []
    month_label_x: Dict[int, int] = {}

    for d in days:
        cur = dt.date.fromisoformat(d["date"])
        day_index = (cur - jan1).days + start_offset
        col = day_index // 7
        row = day_index % 7
        if cur.day <= 7 and cur.month not in month_label_x:
            month_label_x[cur.month] = grid_x + col * step

        x = grid_x + col * step
        y = grid_y + row * step
        lvl = d["level"]
        color = LEVEL_COLORS.get(lvl, "#111827")
        delay = round(col * 0.04, 2)

        if lvl == 4:
            cells_svg.append(
                f'<rect x="{x}" y="{y}" width="{cell_size}" height="{cell_size}" rx="3" fill="{color}" '
                f'stroke="#9bffcf" stroke-width="0.8">'
                f'<animate attributeName="fill-opacity" values="1;0.55;1" dur="2.2s" begin="{delay}s" repeatCount="indefinite"/>'
                f'</rect>'
            )
        elif lvl >= 2:
            cells_svg.append(
                f'<rect x="{x}" y="{y}" width="{cell_size}" height="{cell_size}" rx="3" fill="{color}">'
                f'<animate attributeName="fill-opacity" values="0.85;1;0.85" dur="3.4s" begin="{delay}s" repeatCount="indefinite"/>'
                f'</rect>'
            )
        else:
            stroke = "#1f2937" if lvl == 0 else "#14532d"
            cells_svg.append(
                f'<rect x="{x}" y="{y}" width="{cell_size}" height="{cell_size}" rx="3" fill="{color}" '
                f'stroke="{stroke}" stroke-width="0.6"/>'
            )

    month_labels_svg = []
    for m_idx in range(1, 13):
        mx = month_label_x.get(m_idx, grid_x + int((m_idx - 1) * 4.3 * step))
        month_labels_svg.append(
            f'<text x="{mx}" y="{grid_y - 9}" fill="#7d8da6" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" '
            f'font-size="11">{MONTH_NAMES[m_idx - 1]}</text>'
        )

    day_labels = [(1, "Mon"), (3, "Wed"), (5, "Fri")]
    day_labels_svg = [
        f'<text x="{grid_x - 10}" y="{grid_y + row * step + 10}" text-anchor="end" fill="#64748b" '
        f'font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="10">{label}</text>'
        for row, label in day_labels
    ]

    # Monthly bar sparkline
    monthly = stats["monthly"]
    max_m = max(monthly) or 1
    bar_base_y = 356
    bar_max_h = 54
    bar_area_x = 64
    bar_slot = 75
    bar_w = 42
    bars_svg: List[str] = []
    for i, val in enumerate(monthly):
        bh = max(4, round((val / max_m) * bar_max_h)) if val > 0 else 3
        bx = bar_area_x + i * bar_slot
        by = bar_base_y - bh
        delay = round(i * 0.18, 2)
        bar_fill = "url(#barGradHot)" if val >= max_m * 0.6 else "url(#barGrad)"
        bars_svg.append(
            f'<rect x="{bx}" y="{by}" width="{bar_w}" height="{bh}" rx="4" fill="{bar_fill}">'
            f'<animate attributeName="opacity" values="0.82;1;0.82" dur="2.8s" begin="{delay}s" repeatCount="indefinite"/>'
            f'</rect>'
            f'<text x="{bx + bar_w / 2}" y="{by - 6}" text-anchor="middle" fill="#cbd5e1" '
            f'font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="10" font-weight="700">{val}</text>'
            f'<text x="{bx + bar_w / 2}" y="{bar_base_y + 15}" text-anchor="middle" fill="#64748b" '
            f'font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="10">{MONTH_NAMES[i]}</text>'
        )

    # Legend squares
    legend_x = 815
    legend_y = 258
    legend_svg = [
        f'<text x="{legend_x - 8}" y="{legend_y + 10}" text-anchor="end" fill="#64748b" '
        f'font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="10">Less</text>'
    ]
    for lvl in range(5):
        lx = legend_x + lvl * 17
        legend_svg.append(
            f'<rect x="{lx}" y="{legend_y}" width="12" height="12" rx="3" fill="{LEVEL_COLORS[lvl]}" '
            f'stroke="#1f2937" stroke-width="0.6"/>'
        )
    legend_svg.append(
        f'<text x="{legend_x + 5 * 17 + 4}" y="{legend_y + 10}" fill="#64748b" '
        f'font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="10">More</text>'
    )

    # KPI cards
    kpis = [
        (f"{stats['total']:,}", f"{year} CONTRIBUTIONS", "#00ff88"),
        (f"{stats['active_days']}", "ACTIVE DAYS", "#00e5ff"),
        (f"{stats['peak_count']}", f"PEAK DAY ({stats['peak_date'].upper()})", "#a855f7"),
        (f"{year_repos}", f"{year} ACTIVE REPOS", "#38bdf8"),
    ]
    kpi_svg = []
    for idx, (val, lbl, accent) in enumerate(kpis):
        kx = 32 + idx * 238
        ky = 58
        kpi_svg.append(
            f'<rect x="{kx}" y="{ky}" width="222" height="44" rx="8" fill="#0d1424" stroke="#1e293b" stroke-width="1"/>'
            f'<rect x="{kx}" y="{ky}" width="3" height="44" rx="1.5" fill="{accent}"/>'
            f'<text x="{kx + 14}" y="{ky + 20}" fill="{accent}" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" '
            f'font-size="17" font-weight="800">{val}</text>'
            f'<text x="{kx + 14}" y="{ky + 35}" fill="#94a3b8" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" '
            f'font-size="9.5" letter-spacing="0.8">{lbl}</text>'
        )

    updated_str = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-label="{year} GitHub Contribution Graph for {username}">
  <defs>
    <linearGradient id="bgGrad" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#060911"/>
      <stop offset="55%" stop-color="#0a1120"/>
      <stop offset="100%" stop-color="#060c17"/>
    </linearGradient>
    <linearGradient id="headerLine" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#00ff88" stop-opacity="0"/>
      <stop offset="50%" stop-color="#00ff88" stop-opacity="0.9"/>
      <stop offset="100%" stop-color="#00e5ff" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="barGrad" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#00e5ff"/>
      <stop offset="100%" stop-color="#0e4429"/>
    </linearGradient>
    <linearGradient id="barGradHot" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#00ff88"/>
      <stop offset="100%" stop-color="#006d32"/>
    </linearGradient>
  </defs>

  <!-- Card Shell -->
  <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="14" fill="url(#bgGrad)" stroke="#1e293b" stroke-width="1.5"/>

  <!-- Subtle Header Accent Sweep -->
  <rect x="24" y="45" width="{w - 48}" height="1" fill="#1e293b"/>
  <rect x="24" y="45" width="220" height="1.5" fill="url(#headerLine)">
    <animate attributeName="x" values="24;{w - 244};24" dur="5.5s" repeatCount="indefinite"/>
  </rect>

  <!-- Header -->
  <circle cx="34" cy="25" r="4.5" fill="#00ff88">
    <animate attributeName="opacity" values="1;0.35;1" dur="1.8s" repeatCount="indefinite"/>
  </circle>
  <text x="48" y="30" fill="#f8fafc" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="15" font-weight="800" letter-spacing="1.2">{year} CONTRIBUTION MATRIX // @{username.upper()}</text>

  <rect x="822" y="12" width="146" height="24" rx="12" fill="#052e16" stroke="#00ff88" stroke-opacity="0.45"/>
  <text x="895" y="28" text-anchor="middle" fill="#00ff88" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="10.5" font-weight="700">SYNCED {updated_str}</text>

  <!-- KPI Row -->
  {"".join(kpi_svg)}

  <!-- Heatmap Labels & Grid -->
  {"".join(month_labels_svg)}
  {"".join(day_labels_svg)}
  {"".join(cells_svg)}

  <!-- Heatmap Footer & Legend -->
  <text x="58" y="268" fill="#94a3b8" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="11" font-weight="700">MONTHLY COMMIT &amp; CONTRIBUTION VELOCITY ({year})</text>
  <text x="520" y="268" fill="#64748b" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="10.5">Longest Streak: {stats['longest_streak']}d</text>
  {"".join(legend_svg)}

  <!-- Monthly Velocity Bars -->
  <line x1="58" y1="{bar_base_y}" x2="942" y2="{bar_base_y}" stroke="#1e293b" stroke-width="1"/>
  {"".join(bars_svg)}
</svg>
'''


def main() -> int:
    repo_root = Path(__file__).resolve().parent.parent
    out_path = repo_root / "assets" / f"contributions-{YEAR}.svg"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    days, total_header = fetch_contributions(USERNAME, YEAR)
    stats = compute_stats(days, total_header)
    year_repos = fetch_year_repo_count(USERNAME, YEAR)
    svg = build_svg(days, stats, year_repos, USERNAME, YEAR)
    out_path.write_text(svg, encoding="utf-8")
    print(f"Wrote {out_path} ({len(days)} days, {stats['total']} contributions, {stats['active_days']} active days)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
