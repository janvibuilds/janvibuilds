"""Generate a GitHub activity line graph SVG for the profile README.

Fetches the last 30 days of contribution counts via the GitHub GraphQL API
using the workflow's GITHUB_TOKEN, then renders an SVG styled to match the
profile's tokyo-night palette (same colors the old vercel graph service used).

Set ACTIVITY_GRAPH_MOCK=1 to render with synthetic data (local testing).
"""

import json
import math
import os
import sys
import urllib.request
from datetime import datetime, timedelta, timezone

WIDTH = 940
HEIGHT = 300
PAD_LEFT = 46
PAD_RIGHT = 14
PAD_TOP = 16
PAD_BOTTOM = 34

BG = "#1a1b26"
LINE = "#bb9af7"
POINT = "#7aa2f7"
AREA = "#bb9af7"
TEXT = "#c0caf5"
GRID = "#2a2b36"

DAYS = 30
FONT = "Segoe UI, Ubuntu, Helvetica, Arial, sans-serif"


def fetch_contributions(username, token):
    """Return list of (date_str, count) for the last DAYS days, oldest first."""
    to_date = datetime.now(timezone.utc).date()
    from_date = to_date - timedelta(days=DAYS - 1)
    query = """
    query($login: String!, $from: DateTime!, $to: DateTime!) {
      user(login: $login) {
        contributionsCollection(from: $from, to: $to) {
          contributionCalendar {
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
    payload = json.dumps({
        "query": query,
        "variables": {
            "login": username,
            "from": from_date.isoformat() + "T00:00:00Z",
            "to": to_date.isoformat() + "T23:59:59Z",
        },
    }).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "activity-graph-generator",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        body = json.load(resp)
    if body.get("errors"):
        raise RuntimeError(f"GraphQL error: {body['errors']}")
    user = (body.get("data") or {}).get("user")
    if not user:
        raise RuntimeError(f"GitHub user not found: {username}")
    days = []
    for week in user["contributionsCollection"]["contributionCalendar"]["weeks"]:
        for day in week["contributionDays"]:
            days.append((day["date"], day["contributionCount"]))
    days.sort(key=lambda d: d[0])
    # Pad the front in case the range starts mid-week
    while days and (to_date - datetime.fromisoformat(days[0][0]).date()).days >= DAYS:
        days.pop(0)
    return days


def mock_contributions():
    """Deterministic synthetic data for local testing."""
    today = datetime.now(timezone.utc).date()
    days = []
    for i in range(DAYS):
        date = today - timedelta(days=DAYS - 1 - i)
        count = (i * 7 + (i % 5) * 3) % 11
        if i % 6 == 0:
            count = 0
        days.append((date.isoformat(), count))
    return days


def nice_labels(max_count):
    """Return gridline values (ascending) with unique, human-friendly labels."""
    if max_count <= 0:
        return [0]
    mid = max_count / 2
    candidates = [0, mid, max_count]
    labels = []
    seen = set()
    for value in candidates:
        rounded = int(round(value))
        if rounded in seen:
            continue
        seen.add(rounded)
        labels.append((value, str(rounded)))
    return labels


def render_svg(days):
    counts = [c for _, c in days]
    max_count = max(counts) if counts else 0
    y_max = max(max_count, 1)

    plot_w = WIDTH - PAD_LEFT - PAD_RIGHT
    plot_h = HEIGHT - PAD_TOP - PAD_BOTTOM
    n = len(days)
    step_x = plot_w / max(n - 1, 1)

    def x_at(i):
        return PAD_LEFT + i * step_x

    def y_at(count):
        return PAD_TOP + plot_h - (count / y_max) * plot_h

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" '
        f'viewBox="0 0 {WIDTH} {HEIGHT}" role="img" '
        f'aria-label="GitHub activity graph for the last {DAYS} days">',
        f'<rect width="{WIDTH}" height="{HEIGHT}" fill="{BG}"/>',
    ]

    # Horizontal gridlines + y labels
    for value, label in nice_labels(max_count):
        y = y_at(value)
        parts.append(
            f'<line x1="{PAD_LEFT}" y1="{y:.1f}" x2="{WIDTH - PAD_RIGHT}" y2="{y:.1f}" '
            f'stroke="{GRID}" stroke-width="1"/>'
        )
        parts.append(
            f'<text x="{PAD_LEFT - 8}" y="{y + 4:.1f}" fill="{TEXT}" font-size="11" '
            f'font-family="{FONT}" text-anchor="end">{label}</text>'
        )

    if n == 0:
        parts.append("</svg>")
        return "\n".join(parts)

    # X labels: start, 1/4, 1/2, 3/4, end
    indices = sorted({0, n // 4, n // 2, (3 * n) // 4, n - 1})
    for i in indices:
        date = datetime.fromisoformat(days[i][0])
        text = f"{date.strftime('%b')} {date.day}"
        anchor = "start" if i == 0 else ("end" if i == n - 1 else "middle")
        parts.append(
            f'<text x="{x_at(i):.1f}" y="{HEIGHT - PAD_BOTTOM + 20}" fill="{TEXT}" '
            f'font-size="11" font-family="{FONT}" text-anchor="{anchor}">{text}</text>'
        )

    # Area fill
    points = " ".join(f"{x_at(i):.1f},{y_at(c):.1f}" for i, (_, c) in enumerate(days))
    baseline = y_at(0)
    area_path = f"M {x_at(0):.1f},{baseline:.1f} L " + points.replace(" ", " L ") + f" L {x_at(n - 1):.1f},{baseline:.1f} Z"
    parts.append(f'<path d="{area_path}" fill="{AREA}" fill-opacity="0.22"/>')

    # Line
    line_path = "M " + points.replace(" ", " L ")
    parts.append(
        f'<path d="{line_path}" fill="none" stroke="{LINE}" stroke-width="2.5" '
        f'stroke-linejoin="round" stroke-linecap="round"/>'
    )

    # Points
    for i, (_, c) in enumerate(days):
        parts.append(
            f'<circle cx="{x_at(i):.1f}" cy="{y_at(c):.1f}" r="3.2" fill="{POINT}"/>'
        )

    parts.append("</svg>")
    return "\n".join(parts)


def main():
    if os.environ.get("ACTIVITY_GRAPH_MOCK") == "1":
        days = mock_contributions()
    else:
        token = os.environ.get("GITHUB_TOKEN")
        if not token:
            print("GITHUB_TOKEN is not set", file=sys.stderr)
            return 1
        username = os.environ.get("GITHUB_REPOSITORY", "janvibuilds/janvibuilds").split("/")[0]
        try:
            days = fetch_contributions(username, token)
        except Exception as exc:  # surface the real error in the workflow log
            print(f"Failed to fetch contributions: {exc}", file=sys.stderr)
            return 1

    svg = render_svg(days)
    out_path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "activity-graph.svg")
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(svg)
    print(f"Wrote {out_path} ({len(days)} days)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
