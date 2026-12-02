#!/usr/bin/env python3
"""
Fetch merge request or pull request data for review: metadata, file diffs,
discussion threads, and draft notes.

Usage: fetch_review.py <url>
  GitLab: fetch_review.py https://gitlab.com/mygroup/myproject/-/merge_requests/42
  GitHub: fetch_review.py https://github.com/myorg/myrepo/pull/42

The forge is chosen from the URL pattern, so GitHub Enterprise and
self-hosted GitLab work without extra configuration.

Auth:
  GitHub: GITHUB_TOKEN, then GH_TOKEN, then `gh auth token`
  GitLab: GITLAB_TOKEN, then whatever token `glab` has stored for that host
  The host comes from the URL. GITLAB_HOST is used only if the URL has none.

Output: JSON to stdout with keys:
  forge          "gitlab" or "github"
  mr             title, description, source_branch, target_branch, draft
  changes        list of {old_path, new_path, new_file, deleted_file,
                 renamed_file, diff}
  discussions    list of comment threads: {id, file, line, resolved, notes}
  draft_notes    GitLab only. Empty on GitHub, with draft_notes_note saying why
  skipped_files  files with no usable patch (binary or oversized)
  truncated_files  present when the forge capped the file list
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

HTTP_TIMEOUT = 60
PER_PAGE = 100
USER_AGENT = "mr-review"
GITHUB_FILE_CAP = 300


# ---------------------------------------------------------------------------
# Target parsing
# ---------------------------------------------------------------------------

def parse_url(url: str) -> tuple[str, str, str, int]:
    """Return (forge, host, project_path, number) from an MR or PR web URL."""
    m = re.match(r"https?://([^/]+)/(.+?)/pull/(\d+)", url)
    if m:
        return "github", m.group(1), m.group(2), int(m.group(3))
    m = re.match(r"https?://([^/]+)/(.+?)/-/merge_requests/(\d+)", url)
    if m:
        return "gitlab", m.group(1), m.group(2), int(m.group(3))
    print(
        f"ERROR: Cannot parse URL: {url}\n"
        "Expected <host>/<project>/pull/<n> for GitHub or "
        "<host>/<project>/-/merge_requests/<n> for GitLab.",
        file=sys.stderr,
    )
    sys.exit(1)


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------

def github_headers() -> dict[str, str]:
    """Return auth headers for the GitHub API, or exit with instructions."""
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if not token:
        try:
            proc = subprocess.run(
                ["gh", "auth", "token"], capture_output=True, text=True, timeout=10
            )
            token = proc.stdout.strip()
        except FileNotFoundError:
            token = ""
    if not token:
        print(
            "ERROR: No GitHub token found. Set GITHUB_TOKEN, or run `gh auth login`.",
            file=sys.stderr,
        )
        sys.exit(2)
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "User-Agent": USER_AGENT,
    }


def gitlab_headers(host: str) -> dict[str, str]:
    """Return auth headers for the GitLab API, or exit with instructions."""
    token = os.environ.get("GITLAB_TOKEN") or _glab_token(host)
    if not token:
        print(
            f"ERROR: No GitLab token found for {host}. "
            "Set GITLAB_TOKEN, or run `glab auth login`.",
            file=sys.stderr,
        )
        sys.exit(2)
    return {"PRIVATE-TOKEN": token, "User-Agent": USER_AGENT}


def _glab_token(host: str) -> str:
    """Return the token glab has stored for `host` (config file or keyring)."""
    try:
        proc = subprocess.run(
            ["glab", "auth", "status", "--hostname", host, "--show-token"],
            capture_output=True,
            text=True,
            timeout=20,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return ""
    m = re.search(
        r"Token(?: found in environment variable \w+)?:\s+(\S+)",
        proc.stdout + proc.stderr,
    )
    return m.group(1) if m else ""


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------

def _api(url: str, headers: dict[str, str], forge: str) -> Any:
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            hint = (
                "token is valid and has read access to the repository"
                if forge == "github"
                else "token is valid and has the `read_api` scope"
            )
            print(
                f"ERROR: {forge} returned {e.code} for {url}. "
                f"Check that your {hint}.",
                file=sys.stderr,
            )
            sys.exit(3)
        raise


def _api_paged(url: str, headers: dict[str, str], forge: str) -> list[Any]:
    """Fetch every page of a list endpoint that takes per_page and page."""
    base, sep, query = url.partition("?")
    params = dict(urllib.parse.parse_qsl(query))
    out: list[Any] = []
    page = 1
    while True:
        params.update({"per_page": str(PER_PAGE), "page": str(page)})
        chunk = _api(f"{base}?{urllib.parse.urlencode(params)}", headers, forge)
        if not isinstance(chunk, list) or not chunk:
            break
        out.extend(chunk)
        if len(chunk) < PER_PAGE:
            break
        page += 1
    return out


# ---------------------------------------------------------------------------
# GitHub
# ---------------------------------------------------------------------------

def fetch_github(host: str, project: str, number: int) -> dict[str, Any]:
    headers = github_headers()
    if host in ("github.com", "www.github.com"):
        api = "https://api.github.com"
    else:
        api = f"https://{host}/api/v3"
    base = f"{api}/repos/{project}/pulls/{number}"

    raw = _api(base, headers, "github")
    files = _api_paged(f"{base}/files", headers, "github")
    inline = _api_paged(f"{base}/comments", headers, "github")
    conversation = _api_paged(
        f"{api}/repos/{project}/issues/{number}/comments", headers, "github"
    )

    changes: list[dict[str, Any]] = []
    skipped: list[str] = []
    for f in files:
        if f.get("patch") is None:
            skipped.append(f["filename"])
            continue
        status = f.get("status", "")
        changes.append(
            {
                "old_path": f.get("previous_filename") or f["filename"],
                "new_path": f["filename"],
                "new_file": status == "added",
                "deleted_file": status == "removed",
                "renamed_file": status == "renamed",
                "diff": f["patch"] + "\n",
            }
        )

    # Group inline review comments into threads by walking in_reply_to_id to
    # the root comment. The API returns them oldest first.
    by_id = {c["id"]: c for c in inline}

    def root_id(comment: dict[str, Any]) -> int:
        seen: set[int] = set()
        while comment.get("in_reply_to_id") and comment["in_reply_to_id"] not in seen:
            seen.add(comment["id"])
            parent = by_id.get(comment["in_reply_to_id"])
            if parent is None:
                break
            comment = parent
        return comment["id"]

    threads: dict[int, dict[str, Any]] = {}
    for c in inline:
        thread = threads.setdefault(
            root_id(c),
            {"id": root_id(c), "resolvable": None, "resolved": None,
             "file": c.get("path"), "line": c.get("line"), "notes": []},
        )
        thread["notes"].append({"author": c["user"]["login"], "body": c.get("body") or ""})
    for c in conversation:
        threads.setdefault(
            c["id"],
            {"id": c["id"], "resolvable": None, "resolved": None,
             "file": None, "line": None, "notes": []},
        )["notes"].append({"author": c["user"]["login"], "body": c.get("body") or ""})

    result: dict[str, Any] = {
        "forge": "github",
        "mr": {
            "title": raw["title"],
            "description": raw.get("body") or "",
            "source_branch": raw["head"]["ref"],
            "target_branch": raw["base"]["ref"],
            "draft": raw.get("draft", False),
        },
        "changes": changes,
        "discussions": list(threads.values()),
        "draft_notes": [],
        "draft_notes_note": (
            "GitHub has no API for unsubmitted review comments. To proofread "
            "your notes, paste them or give their file path."
        ),
    }
    if skipped:
        result["skipped_files"] = skipped
    if len(files) >= GITHUB_FILE_CAP:
        result["truncated_files"] = (
            f"GitHub returned only the first {GITHUB_FILE_CAP} files."
        )
    return result


# ---------------------------------------------------------------------------
# GitLab
# ---------------------------------------------------------------------------

def fetch_gitlab(host: str, project: str, number: int) -> dict[str, Any]:
    headers = gitlab_headers(host)
    project_id = urllib.parse.quote(project, safe="")
    base = f"https://{host}/api/v4/projects/{project_id}/merge_requests/{number}"

    raw = _api(base, headers, "gitlab")
    diffs = _api_paged(f"{base}/diffs", headers, "gitlab")
    discussions_raw = _api_paged(f"{base}/discussions", headers, "gitlab")
    draft_raw = _api_paged(f"{base}/draft_notes", headers, "gitlab")

    changes: list[dict[str, Any]] = []
    skipped: list[str] = []
    for ch in diffs:
        diff = ch.get("diff")
        if diff is None or (diff == "" and not ch.get("new_file") and not ch.get("deleted_file")):
            skipped.append(ch.get("new_path") or ch.get("old_path") or "unknown")
            continue
        changes.append(
            {
                "old_path": ch.get("old_path"),
                "new_path": ch.get("new_path"),
                "new_file": ch.get("new_file", False),
                "deleted_file": ch.get("deleted_file", False),
                "renamed_file": ch.get("renamed_file", False),
                "diff": diff,
            }
        )

    discussions: list[dict[str, Any]] = []
    for disc in discussions_raw:
        notes = [n for n in disc.get("notes", []) if not n.get("system", False)]
        if not notes:
            continue
        first = notes[0]
        position = first.get("position")
        resolvable = first.get("resolvable", False)
        discussions.append(
            {
                "id": disc["id"],
                "resolvable": resolvable,
                "resolved": first.get("resolved", False) if resolvable else None,
                "file": position.get("new_path") if position else None,
                "line": position.get("new_line") if position else None,
                "notes": [
                    {"author": n["author"]["name"], "body": n["body"]} for n in notes
                ],
            }
        )

    draft_notes = [
        {
            "id": n["id"],
            "note": n["note"],
            "resolve_discussion": n.get("resolve_discussion", False),
            "file": (n.get("position") or {}).get("new_path"),
            "line": (n.get("position") or {}).get("new_line"),
        }
        for n in draft_raw
    ]

    result: dict[str, Any] = {
        "forge": "gitlab",
        "mr": {
            "title": raw["title"],
            "description": raw.get("description") or "",
            "source_branch": raw["source_branch"],
            "target_branch": raw["target_branch"],
            "draft": raw.get("draft", False),
        },
        "changes": changes,
        "discussions": discussions,
        "draft_notes": draft_notes,
    }
    if skipped:
        result["skipped_files"] = skipped
    if not draft_notes:
        result["draft_notes_note"] = "No draft notes found for this merge request."
    return result


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: fetch_review.py <mr-or-pr-url>", file=sys.stderr)
        sys.exit(1)

    forge, host, project, number = parse_url(sys.argv[1])
    if forge == "github":
        result = fetch_github(host, project, number)
    else:
        # GITLAB_HOST is a fallback for bare project names only; the URL host wins.
        result = fetch_gitlab(host or os.environ.get("GITLAB_HOST") or "gitlab.com",
                              project, number)

    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
