import os
import json
import urllib.request
from pathlib import Path
from datetime import datetime, timezone, timedelta
from html import escape
from collections import Counter

USERNAME = "sandunanjana"
TOKEN = os.environ["PROFILE_STATS_TOKEN"]

OUTPUT_DIR = Path("assets")
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

API_URL = "https://api.github.com/graphql"


def graphql(query, variables=None):
    payload = json.dumps({
        "query": query,
        "variables": variables or {}
    }).encode("utf-8")

    request = urllib.request.Request(
        API_URL,
        data=payload,
        headers={
            "Authorization": f"Bearer {TOKEN}",
            "Content-Type": "application/json",
            "User-Agent": "GitHub-Profile-Statistics"
        },
        method="POST"
    )

    with urllib.request.urlopen(request, timeout=60) as response:
        result = json.load(response)

    if result.get("errors"):
        raise RuntimeError(result["errors"])

    return result["data"]


QUERY = """
query($username: String!, $cursor: String) {
  user(login: $username) {
    login
    pullRequests {
      totalCount
    }
    issues {
      totalCount
    }
    contributionsCollection {
      totalCommitContributions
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
    repositories(
      first: 100
      after: $cursor
      ownerAffiliations: OWNER
      privacy: PUBLIC
      isFork: false
    ) {
      totalCount
      pageInfo {
        hasNextPage
        endCursor
      }
      nodes {
        stargazerCount
        languages(first: 100) {
          edges {
            size
            node {
              name
              color
            }
          }
        }
      }
    }
  }
}
"""


def calculate_streaks(weeks):
    days = sorted(
        (
            datetime.strptime(day["date"], "%Y-%m-%d").date(),
            day["contributionCount"]
        )
        for week in weeks
        for day in week["contributionDays"]
    )

    today = datetime.now(timezone.utc).date()
    days = [(date, count) for date, count in days if date <= today]

    longest = 0
    streak = 0
    previous = None

    for date, count in days:
        if count > 0:
            if previous and date == previous + timedelta(days=1):
                streak += 1
            else:
                streak = 1
            longest = max(longest, streak)
        else:
            streak = 0

        previous = date

    current = 0
    expected = today

    counts = dict(days)

    if counts.get(today, 0) == 0:
        expected -= timedelta(days=1)

    while counts.get(expected, 0) > 0:
        current += 1
        expected -= timedelta(days=1)

    return current, longest


def collect_statistics():
    cursor = None
    stars = 0
    languages = Counter()
    colors = {}

    while True:
        data = graphql(
            QUERY,
            {"username": USERNAME, "cursor": cursor}
        )["user"]

        repositories = data["repositories"]

        for repository in repositories["nodes"]:
            stars += repository["stargazerCount"]

            for language in repository["languages"]["edges"]:
                name = language["node"]["name"]
                languages[name] += language["size"]
                colors[name] = (
                    language["node"]["color"] or "#8b949e"
                )

        if not repositories["pageInfo"]["hasNextPage"]:
            break

        cursor = repositories["pageInfo"]["endCursor"]

    contributions = data["contributionsCollection"]
    calendar = contributions["contributionCalendar"]

    current, longest = calculate_streaks(calendar["weeks"])

    return {
        "contributions": calendar["totalContributions"],
        "commits": contributions["totalCommitContributions"],
        "pull_requests": data["pullRequests"]["totalCount"],
        "issues": data["issues"]["totalCount"],
        "repositories": repositories["totalCount"],
        "stars": stars,
        "current_streak": current,
        "longest_streak": longest,
        "languages": languages,
        "colors": colors
    }


def generate_svg(stats):
    metrics = [
        ("Contributions (1 year)", stats["contributions"]),
        ("Commits (1 year)", stats["commits"]),
        ("Pull Requests", stats["pull_requests"]),
        ("Issues", stats["issues"]),
        ("Public Repositories", stats["repositories"]),
        ("Total Stars", stats["stars"]),
        ("Current Streak", f'{stats["current_streak"]} days'),
        ("Longest Streak (1 year)", f'{stats["longest_streak"]} days')
    ]

    updated = datetime.now(timezone.utc).strftime(
        "%Y-%m-%d %H:%M UTC"
    )

    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" '
        'width="800" height="590" viewBox="0 0 800 590">',
        '<rect width="800" height="590" rx="14" fill="#0d1117"/>',
        '<g font-family="Arial, sans-serif">',
        '<text x="28" y="38" fill="#58a6ff" '
        'font-size="23" font-weight="bold">GitHub Statistics</text>'
    ]

    for index, (label, value) in enumerate(metrics):
        x = 28 + (index % 2) * 378
        y = 58 + (index // 2) * 76

        svg.append(
            f'<rect x="{x}" y="{y}" width="366" height="66" '
            'rx="8" fill="#161b22" stroke="#30363d"/>'
        )

        svg.append(
            f'<text x="{x + 14}" y="{y + 22}" '
            f'fill="#8b949e" font-size="13">{escape(label)}</text>'
        )

        svg.append(
            f'<text x="{x + 14}" y="{y + 49}" '
            'fill="#f0f6fc" font-size="22" font-weight="bold">'
            f'{escape(str(value))}</text>'
        )

    svg.append(
        '<text x="28" y="395" fill="#58a6ff" '
        'font-size="20" font-weight="bold">Most Used Languages</text>'
    )

    languages = stats["languages"]
    total = sum(languages.values())
    top_languages = languages.most_common(6)

    if total > 0:
        x = 28
        bar_width = 744

        svg.append(
            '<rect x="28" y="410" width="744" height="12" '
            'rx="4" fill="#30363d"/>'
        )

        for name, size in top_languages:
            width = (size / total) * bar_width
            color = stats["colors"][name]

            svg.append(
                f'<rect x="{x:.2f}" y="410" width="{width:.2f}" '
                f'height="12" fill="{escape(color)}"/>'
            )

            x += width

        for index, (name, size) in enumerate(top_languages):
            percentage = size / total * 100
            color = stats["colors"][name]

            x = 28 + (index % 2) * 378
            y = 450 + (index // 2) * 30

            svg.append(
                f'<circle cx="{x + 6}" cy="{y - 5}" '
                f'r="5" fill="{escape(color)}"/>'
            )

            svg.append(
                f'<text x="{x + 18}" y="{y}" '
                'fill="#c9d1d9" font-size="14">'
                f'{escape(name)} — {percentage:.1f}%</text>'
            )

    else:
        svg.append(
            '<text x="28" y="450" fill="#8b949e" '
            'font-size="14">No public language data available</text>'
        )

    svg.append(
        f'<text x="28" y="565" fill="#8b949e" '
        f'font-size="12">Last updated: {updated}</text>'
    )

    svg.extend(["</g>", "</svg>"])

    output_file = OUTPUT_DIR / "github-stats.svg"
    output_file.write_text("\n".join(svg), encoding="utf-8")

    print(f"Statistics generated: {output_file}")


if __name__ == "__main__":
    statistics = collect_statistics()
    generate_svg(statistics)
