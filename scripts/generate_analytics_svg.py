#!/usr/bin/env python3
"""Generate static Midnight Obsidian & Cobalt GitHub Analytics SVG via GraphQL API."""

import html
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timezone

USERNAME = os.environ.get("GITHUB_USERNAME", "sohanahamed14")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
OUT_PATH = sys.argv[1] if len(sys.argv) > 1 else "dist/github-analytics.svg"

SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
QUERY = """
query($login: String!) {
  user(login: $login) {
    repositories(first: 100, ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC) {
      totalCount
      nodes {
        stargazerCount
        languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
          edges {
            size
            node { name color }
          }
        }
      }
    }
    contributionsCollection {
      totalCommitContributions
      totalPullRequestContributions
      totalIssueContributions
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            date
            contributionCount
          }
        }
      }
    }
  }
}
"""


def fetch_metrics() -> dict:
    if not TOKEN:
        raise RuntimeError("GITHUB_TOKEN is required")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": QUERY, "variables": {"login": USERNAME}}).encode("utf-8"),
        headers={
            "Authorization": f"bearer {TOKEN}",
            "Content-Type": "application/json",
            "User-Agent": "sohanahamed14-analytics-generator",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    if payload.get("errors"):
        raise RuntimeError(f"GraphQL errors: {payload['errors']}")
    return payload["data"]["user"]


def compute_streaks(weeks: list) -> tuple[int, int]:
    days = [d for w in weeks for d in w["contributionDays"]]
    days.sort(key=lambda d: d["date"])

    longest = 0
    run = 0
    for d in days:
        if d["contributionCount"] > 0:
            run += 1
            if run > longest:
                longest = run
        else:
            run = 0

    # Current streak: walk backwards from most recent day (allow today == 0 if yesterday > 0)
    today_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    current = 0
    idx = len(days) - 1
    if idx >= 0 and days[idx]["date"] == today_iso and days[idx]["contributionCount"] == 0:
        idx -= 1
    while idx >= 0 and days[idx]["contributionCount"] > 0:
        current += 1
        idx -= 1
    return current, longest


def compute_languages(repo_nodes: list) -> list[tuple[str, float, str]]:
    totals: dict[str, int] = {}
    colors: dict[str, str] = {}
    for repo in repo_nodes:
        for edge in repo.get("languages", {}).get("edges", []):
            name = edge["node"]["name"]
            size = int(edge["size"])
            totals[name] = totals.get(name, 0) + size
            if edge["node"].get("color"):
                colors[name] = edge["node"]["color"]
    grand_total = sum(totals.values()) or 1
    ranked = sorted(totals.items(), key=lambda kv: kv[1], reverse=True)[:6]
    return [(name, size * 100.0 / grand_total, colors.get(name, "#38bdf8")) for name, size in ranked]


def minify_svg(content: str) -> str:
    content = re.sub(r"<!--.*?-->", "", content, flags=re.DOTALL)
    content = re.sub(r">\s+<", "><", content)
    return content.strip()


def esc(text: str) -> str:
    return html.escape(str(text), quote=True)


def render_svg(data: dict) -> str:
    repos = data["repositories"]
    cc = data["contributionsCollection"]
    cal = cc["contributionCalendar"]

    public_repos = repos["totalCount"]
    total_stars = sum(n["stargazerCount"] for n in repos["nodes"])
    commits = cc["totalCommitContributions"]
    prs = cc["totalPullRequestContributions"]
    issues = cc["totalIssueContributions"]
    total_contribs = cal["totalContributions"]
    curr_streak, longest_streak = compute_streaks(cal["weeks"])
    langs = compute_languages(repos["nodes"])

    w, h, gap, rx = 880, 198, 14, 16
    pw = (w - gap * 2) // 3  # 284px each panel
    p1x, p2x, p3x = 0, pw + gap, (pw + gap) * 2

    # Panel 1: GitHub Stats
    stat_rows = [
        ("Public Repos", str(public_repos), "#7dd3fc"),
        ("Total Stars", str(total_stars), "#facc15"),
        ("Commits (1y)", str(commits), "#38bdf8"),
        ("PRs / Issues", f"{prs} / {issues}", "#a5b4fc"),
    ]
    stats_svg = []
    for i, (label, val, dot) in enumerate(stat_rows):
        y = 74 + i * 28
        stats_svg.append(
            f'<circle cx="24" cy="{y - 4}" r="3.5" fill="{dot}"/>'
            f'<text x="35" y="{y}" font-family="{SANS}" font-size="12.5" fill="#cbd5e1">{esc(label)}</text>'
            f'<text x="{pw - 20}" y="{y}" text-anchor="end" font-family="{SANS}" font-size="13.5" font-weight="700" fill="#f8fafc">{esc(val)}</text>'
        )

    # Panel 2: Top Languages stacked bar + 2-col legend
    bar_x, bar_y, bar_w, bar_h = 20, 62, pw - 40, 10
    cur_x = bar_x
    bar_segs = []
    pct_sum = sum(p for _, p, _ in langs) or 1.0
    for idx, (name, pct, color) in enumerate(langs):
        seg_w = (bar_w - (cur_x - bar_x)) if idx == len(langs) - 1 else max(3.0, round(bar_w * (pct / pct_sum), 2))
        bar_segs.append(f'<rect x="{cur_x:.2f}" y="{bar_y}" width="{seg_w:.2f}" height="{bar_h}" fill="{color}"/>')
        cur_x += seg_w

    legend_svg = []
    for idx, (name, pct, color) in enumerate(langs):
        col = idx % 2
        row = idx // 2
        lx = 20 + col * 124
        ly = 98 + row * 28
        legend_svg.append(
            f'<circle cx="{lx + 4}" cy="{ly - 4}" r="3.8" fill="{color}"/>'
            f'<text x="{lx + 13}" y="{ly}" font-family="{SANS}" font-size="11.5" font-weight="600" fill="#e2e8f0">{esc(name[:10])}</text>'
            f'<text x="{lx + 13}" y="{ly + 13}" font-family="{SANS}" font-size="10.5" fill="#94a3b8">{pct:.1f}%</text>'
        )

    # Panel 3: Contribution Streak
    cx = pw / 2
    streak_svg = (
        f'<circle cx="{cx}" cy="96" r="34" fill="#0d172c" stroke="#1e293b" stroke-width="5"/>'
        f'<circle cx="{cx}" cy="96" r="34" fill="none" stroke="url(#an-ring)" stroke-width="5" stroke-linecap="round"/>'
        f'<text x="{cx}" y="102" text-anchor="middle" font-family="{SANS}" font-size="24" font-weight="800" fill="#ffffff">{curr_streak}</text>'
        f'<text x="{cx}" y="146" text-anchor="middle" font-family="{SANS}" font-size="11.5" font-weight="700" fill="#7dd3fc">Current Streak</text>'
        f'<text x="52" y="176" text-anchor="middle" font-family="{SANS}" font-size="15" font-weight="800" fill="#f8fafc">{total_contribs}</text>'
        f'<text x="52" y="189" text-anchor="middle" font-family="{SANS}" font-size="10" fill="#94a3b8">Total (1y)</text>'
        f'<line x1="{cx}" y1="160" x2="{cx}" y2="188" stroke="#3b4d8a" stroke-opacity="0.45" stroke-width="1"/>'
        f'<text x="{pw - 52}" y="176" text-anchor="middle" font-family="{SANS}" font-size="15" font-weight="800" fill="#f8fafc">{longest_streak}</text>'
        f'<text x="{pw - 52}" y="189" text-anchor="middle" font-family="{SANS}" font-size="10" fill="#94a3b8">Longest</text>'
    )

    def panel_shell(x: int, title: str, body: str) -> str:
        return (
            f'<g transform="translate({x},0)">'
            f'<g clip-path="url(#an-clip)">'
            f'<rect width="{pw}" height="{h}" fill="url(#an-bg)"/>'
            f'<rect width="{pw}" height="{h}" fill="url(#an-sky)"/>'
            f'<rect width="{pw}" height="{h}" fill="url(#an-indigo)"/>'
            f'<rect x="0" y="0" width="{pw}" height="3.5" fill="url(#an-bar)"/>'
            f'<text x="20" y="34" font-family="{SANS}" font-size="12" font-weight="700" letter-spacing="1.1" fill="#818cf8">{esc(title)}</text>'
            f'<line x1="20" y1="45" x2="{pw - 20}" y2="45" stroke="#3b4d8a" stroke-opacity="0.4" stroke-width="1"/>'
            f'{body}'
            f'</g>'
            f'<rect x="0.6" y="0.6" width="{pw - 1.2:.1f}" height="{h - 1.2:.1f}" rx="{rx}" fill="none" stroke="#3b4d8a" stroke-opacity="0.78" stroke-width="1.2"/>'
            f'</g>'
        )

    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="GitHub Analytics for {esc(USERNAME)}">
  <defs>
    <linearGradient id="an-bg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#070d19"/>
      <stop offset="52%" stop-color="#0b1326"/>
      <stop offset="100%" stop-color="#0e172a"/>
    </linearGradient>
    <radialGradient id="an-sky" cx="14%" cy="22%" r="65%">
      <stop offset="0%" stop-color="#38bdf8" stop-opacity="0.22"/>
      <stop offset="100%" stop-color="#38bdf8" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="an-indigo" cx="88%" cy="18%" r="62%">
      <stop offset="0%" stop-color="#6366f1" stop-opacity="0.26"/>
      <stop offset="100%" stop-color="#6366f1" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="an-bar" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#38bdf8"/>
      <stop offset="100%" stop-color="#6366f1"/>
    </linearGradient>
    <linearGradient id="an-ring" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#38bdf8"/>
      <stop offset="100%" stop-color="#6366f1"/>
    </linearGradient>
    <clipPath id="an-clip">
      <rect x="0.6" y="0.6" width="{pw - 1.2:.1f}" height="{h - 1.2:.1f}" rx="{rx}"/>
    </clipPath>
    <clipPath id="an-langbar">
      <rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="5"/>
    </clipPath>
  </defs>
  {panel_shell(p1x, "GITHUB STATS", "".join(stats_svg))}
  {panel_shell(p2x, "TOP LANGUAGES", f'<g clip-path="url(#an-langbar)">{"".join(bar_segs)}</g>{"".join(legend_svg)}')}
  {panel_shell(p3x, "CONTRIBUTION STREAK", streak_svg)}
</svg>"""
    return minify_svg(svg)


def main() -> None:
    data = fetch_metrics()
    svg = render_svg(data)
    out_dir = os.path.dirname(OUT_PATH)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        f.write(svg)
    print(f"wrote {OUT_PATH} ({len(svg)} bytes)")


if __name__ == "__main__":
    main()
