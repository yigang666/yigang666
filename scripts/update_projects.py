#!/usr/bin/env python3
"""Regenerate the Projects table in README.md from public GitHub repos.

Lists repositories with GET /users/yigang666/repos?type=owner&per_page=100.
Row data is limited to name, html_url, description, and language. Private,
forked, and archived repositories are omitted. The profile repository is
omitted unless the current Projects table already lists it.

The description cell uses the API description. When that is empty, it uses
the primary language. Nothing else is invented, and text is not translated.
"""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

USER = "yigang666"
PROFILE_REPO = "yigang666"
API_URL = (
    f"https://api.github.com/users/{USER}/repos"
    "?type=owner&per_page=100&sort=pushed&direction=desc"
)
PRIORITY = (
    "thought-engine",
    "yigang666.github.io",
    "Shift-Roster-Planner",
)
START = "<!-- PROJECTS:START -->"
END = "<!-- PROJECTS:END -->"
README_PATH = Path(__file__).resolve().parent.parent / "README.md"
MAX_PAGES = 20
TABLE_HEADER = "| Project | What it is |"
TABLE_DIVIDER = "|---|---|"
REPO_URL = re.compile(rf"https://github\.com/{re.escape(USER)}/([^)\s/]+)")


def next_page(link_header: str | None) -> str | None:
    if not link_header:
        return None
    for part in link_header.split(","):
        url_part, _, rel = part.partition(";")
        if 'rel="next"' in rel:
            url = url_part.strip()
            if url.startswith("<") and url.endswith(">"):
                return url[1:-1]
    return None


def fetch_repos() -> list[dict]:
    repos: list[dict] = []
    url: str | None = API_URL
    token = (os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or "").strip()
    pages = 0
    while url:
        pages += 1
        if pages > MAX_PAGES:
            raise SystemExit(f"Stopped after {MAX_PAGES} pages of repository results")
        request = urllib.request.Request(
            url,
            headers={
                "Accept": "application/vnd.github+json",
                "User-Agent": "yigang666-update-projects",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )
        if token:
            request.add_header("Authorization", f"Bearer {token}")
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                payload = json.load(response)
                link_header = response.headers.get("Link")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise SystemExit(f"GitHub API HTTP {exc.code}: {detail}") from exc
        if not isinstance(payload, list):
            message = payload.get("message") if isinstance(payload, dict) else payload
            raise SystemExit(f"GitHub API error: {message}")
        repos.extend(payload)
        url = next_page(link_header)
    return repos


def projects_region(readme: str) -> str:
    if START in readme and END in readme:
        return readme.split(START, 1)[1].split(END, 1)[0]
    match = re.search(
        r"\| Project \|.*?(?=\n\n|\Z)",
        readme,
        re.DOTALL,
    )
    return match.group(0) if match else ""


def listed_repo_names(readme: str) -> set[str]:
    return set(REPO_URL.findall(projects_region(readme)))


def is_public_project(repo: dict, listed: set[str]) -> bool:
    if repo.get("private") is True:
        return False
    if repo.get("visibility") not in (None, "public"):
        return False
    if repo.get("fork"):
        return False
    if repo.get("archived"):
        return False
    if repo.get("name") == PROFILE_REPO and PROFILE_REPO not in listed:
        return False
    return True


def project_description(repo: dict) -> str:
    description = (repo.get("description") or "").strip()
    if description:
        return description
    return (repo.get("language") or "").strip()


def markdown_cell(value: str) -> str:
    flattened = value.replace("\r\n", "\n").replace("\r", "\n")
    flattened = re.sub(r"\s+", " ", flattened).strip()
    flattened = flattened.replace(START, "").replace(END, "")
    return flattened.replace("|", r"\|")


def sort_projects(repos: list[dict]) -> list[dict]:
    by_name = {repo["name"]: repo for repo in repos}
    ordered = [by_name[name] for name in PRIORITY if name in by_name]
    rest = [repo for repo in repos if repo["name"] not in PRIORITY]
    rest.sort(key=lambda repo: repo["name"].lower())
    rest.sort(key=lambda repo: repo.get("pushed_at") or "", reverse=True)
    return ordered + rest


def render_table(repos: list[dict]) -> str:
    lines = [TABLE_HEADER, TABLE_DIVIDER]
    for repo in sort_projects(repos):
        name = markdown_cell(repo["name"])
        url = repo.get("html_url") or f"https://github.com/{USER}/{repo['name']}"
        description = markdown_cell(project_description(repo))
        lines.append(f"| [**{name}**]({url}) | {description} |")
    return "\n".join(lines)


def update_readme(table: str) -> bool:
    if not README_PATH.is_file():
        raise SystemExit(f"README not found: {README_PATH}")
    original = README_PATH.read_text(encoding="utf-8")
    block = f"{START}\n\n{table}\n\n{END}"
    if START in original and END in original:
        pattern = re.compile(re.escape(START) + r".*?" + re.escape(END), re.DOTALL)
        updated, count = pattern.subn(lambda _: block, original, count=1)
    else:
        pattern = re.compile(
            r"\| Project \|[^\n]*\|\n\|[-| :]+\|\n(?:\|[^\n]*\|\n)+",
        )
        updated, count = pattern.subn(lambda _: block + "\n", original, count=1)
    if count != 1:
        raise SystemExit(
            "Could not find the Projects table or PROJECTS markers in README.md"
        )
    if updated == original:
        print("README unchanged")
        return False
    README_PATH.write_text(updated, encoding="utf-8")
    print(f"Updated {README_PATH}")
    return True


def main() -> int:
    readme = README_PATH.read_text(encoding="utf-8") if README_PATH.is_file() else ""
    listed = listed_repo_names(readme)
    repos = fetch_repos()
    projects = [repo for repo in repos if is_public_project(repo, listed)]
    skipped_private = sum(
        1
        for repo in repos
        if repo.get("private") is True or repo.get("visibility") not in (None, "public")
    )
    table = render_table(projects)
    print(table)
    print(
        f"Listed {len(projects)} public project(s); "
        f"skipped {skipped_private} private repo(s) without logging their names."
    )
    update_readme(table)
    return 0


if __name__ == "__main__":
    sys.exit(main())
