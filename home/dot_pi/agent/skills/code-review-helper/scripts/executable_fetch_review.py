#!/usr/bin/env python3
"""
Fetch merge request or pull request data for review: metadata, file diffs,
discussion threads, and draft notes.

Usage: fetch_review.py <url>
  GitLab: fetch_review.py https://gitlab.com/mygroup/myproject/-/merge_requests/42
  GitHub: fetch_review.py https://github.com/myorg/myrepo/pull/42

  Saves the full data as JSON to /tmp/code-review-helper-<project>-<number>.json and
  prints a summary: the file path, metadata, description, counts, and one
  Markdown link per changed file.

       fetch_review.py link <review.json> <path>[:<line>] ...
  Prints a web link for each line or file, from the JSON saved by the first
  form. A line shown in the diff links to the MR or PR diff view. Any other
  line links to the file at the head commit if the MR changes the file, or on
  the target branch if it does not. A bare path links to the whole file. Once
  the snapshot below exists, it also checks that a path the MR does not
  change exists on the target branch.

       fetch_review.py snapshot <review.json>
  Downloads the target branch and the head commit from the forge API,
  extracts them into <review.json without .json>-target/ and -head/, and
  prints both folders. Reuses a folder if it already exists.

The forge is chosen from the URL pattern, so GitHub Enterprise and
self-hosted GitLab work without extra configuration.

Auth:
  GitHub: GITHUB_TOKEN, then GH_TOKEN, then `gh auth token`
  GitLab: GITLAB_TOKEN, then whatever token `glab` has stored for that host
  The host comes from the URL. GITLAB_HOST is used only if the URL has none.

Saved JSON keys:
  forge          "gitlab" or "github"
  repo_url       web URL of the repository
  mr             title, description, source_branch, target_branch, head_sha,
                 draft
  changes        list of {old_path, new_path, new_file, deleted_file,
                 renamed_file, diff, url}. url opens the file in the
                 MR or PR diff view
  discussions    list of comment threads: {id, file, line, resolved, notes}.
                 On GitHub, also one thread per submitted review summary
  draft_notes    the token owner's unsubmitted notes: {id, note,
                 resolve_discussion, file, line}. On GitHub, the comments
                 and the summary of the owner's pending review
  skipped_files  files with no usable patch (binary or oversized)
  truncated_files  present when the forge capped the file list
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

HTTP_TIMEOUT = 60
PER_PAGE = 100
USER_AGENT = "code-review-helper"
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

def _github_api(host: str) -> str:
    """Return the REST API base URL for a GitHub or GitHub Enterprise host."""
    if host in ("github.com", "www.github.com"):
        return "https://api.github.com"
    return f"https://{host}/api/v3"


def _hunk_end_line(hunk: str) -> int | None:
    """Return the new-side line number of the last line of a review comment's
    diff_hunk, which is the commented line. The review comments endpoint
    returns no `line`. Return None if the hunk ends on a removed line."""
    lines = hunk.splitlines()
    match = re.match(r"@@ -\d+(?:,\d+)? \+(\d+)", lines[0]) if lines else None
    if not match or lines[-1].startswith("-"):
        return None
    body = lines[1:]
    return int(match.group(1)) + sum(not l.startswith("-") for l in body) - 1


def fetch_github(host: str, project: str, number: int) -> dict[str, Any]:
    headers = github_headers()
    api = _github_api(host)
    base = f"{api}/repos/{project}/pulls/{number}"

    raw = _api(base, headers, "github")
    files = _api_paged(f"{base}/files", headers, "github")
    inline = _api_paged(f"{base}/comments", headers, "github")
    conversation = _api_paged(
        f"{api}/repos/{project}/issues/{number}/comments", headers, "github"
    )
    # GitHub shows a PENDING review only to its author, so a pending review
    # here belongs to the token owner.
    reviews = _api_paged(f"{base}/reviews", headers, "github")
    pending = [r for r in reviews if r.get("state") == "PENDING"]
    pending_comments = [
        c
        for r in pending
        for c in _api_paged(f"{base}/reviews/{r['id']}/comments", headers, "github")
    ]

    files_url = f"https://{host}/{project}/pull/{number}/files"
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
                "url": f"{files_url}#diff-{hashlib.sha256(f['filename'].encode()).hexdigest()}",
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
    for r in reviews:
        if r in pending or not r.get("body"):
            continue
        threads[r["id"]] = {
            "id": r["id"], "resolvable": None, "resolved": None,
            "file": None, "line": None,
            "notes": [{"author": r["user"]["login"], "body": r["body"]}],
        }

    draft_notes = [
        {"id": r["id"], "note": r["body"], "resolve_discussion": False,
         "file": None, "line": None}
        for r in pending
        if r.get("body")
    ] + [
        {"id": c["id"], "note": c.get("body") or "", "resolve_discussion": False,
         "file": c.get("path"), "line": _hunk_end_line(c.get("diff_hunk") or "")}
        for c in pending_comments
    ]

    result: dict[str, Any] = {
        "forge": "github",
        "repo_url": f"https://{host}/{project}",
        "mr": {
            "title": raw["title"],
            "description": raw.get("body") or "",
            "source_branch": raw["head"]["ref"],
            "target_branch": raw["base"]["ref"],
            "head_sha": raw["head"]["sha"],
            "draft": raw.get("draft", False),
        },
        "changes": changes,
        "discussions": list(threads.values()),
        "draft_notes": draft_notes,
    }
    if skipped:
        result["skipped_files"] = skipped
    if not draft_notes:
        result["draft_notes_note"] = "No pending review found for this pull request."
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

    diffs_url = f"https://{host}/{project}/-/merge_requests/{number}/diffs"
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
                # GitLab anchors each file by the SHA1 of new_path, or old_path if empty.
                "url": f"{diffs_url}#{hashlib.sha1((ch.get('new_path') or ch.get('old_path') or '').encode()).hexdigest()}",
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
        "repo_url": f"https://{host}/{project}",
        "mr": {
            "title": raw["title"],
            "description": raw.get("description") or "",
            "source_branch": raw["source_branch"],
            "target_branch": raw["target_branch"],
            "head_sha": raw["sha"],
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
# Line links
# ---------------------------------------------------------------------------

def _old_line(diff: str, new_line: int) -> int | None:
    """Return the old-file line number GitLab pairs with `new_line` in a
    unified diff, or None if the diff does not show `new_line`. An added line
    gets the number of the next old line, as in GitLab's line codes."""
    old = new = 0
    for text in diff.splitlines():
        hunk = re.match(r"@@ -(\d+)(?:,\d+)? \+(\d+)", text)
        if hunk:
            old, new = int(hunk.group(1)), int(hunk.group(2))
        elif text.startswith("+"):
            if new == new_line:
                return old
            new += 1
        elif text.startswith("-"):
            old += 1
        elif text.startswith(" "):
            if new == new_line:
                return old
            old += 1
            new += 1
    return None


def print_links(review_file: str, refs: list[str]) -> None:
    """Print a web link for each `<path>:<line>` or `<path>` in `refs`, using
    the JSON that the fetch command saved in `review_file`. A bare path links
    to the whole file.

    When the snapshot of the target branch exists, a path that the MR does
    not change must exist in it. Otherwise the function prints an error for
    it and exits with status 1 after the other links."""
    with open(review_file) as f:
        review = json.load(f)
    forge = review["forge"]
    target = review["mr"]["target_branch"]
    blob = review["repo_url"] + ("/-/blob/" if forge == "gitlab" else "/blob/")
    changes = {c["new_path"]: c for c in review["changes"]}
    target_dir = _snapshot_dir(review_file)
    check_paths = os.path.isdir(target_dir)
    failed = False
    for ref in refs:
        path, _, line_text = ref.rpartition(":")
        if not path or not line_text.isdigit():
            path, line_text = ref, ""
        change = changes.get(path)
        if change is None:
            if check_paths and not os.path.lexists(os.path.join(target_dir, path)):
                print(f"ERROR: {path} is not in the MR and not on {target}",
                      file=sys.stderr)
                failed = True
                continue
            anchor = f"#L{line_text}" if line_text else ""
            print(f"{blob}{target}/{path}{anchor}")
            continue
        if not line_text:
            print(change["url"])
            continue
        line = int(line_text)
        old = _old_line(change["diff"], line)
        if old is None:
            print(f"{blob}{review['mr']['head_sha']}/{path}#L{line}")
        elif forge == "github":
            print(f"{change['url']}R{line}")
        else:
            print(f"{change['url']}_{old}_{line}")
    if failed:
        sys.exit(1)


# ---------------------------------------------------------------------------
# Snapshots
# ---------------------------------------------------------------------------

def _snapshot_dir(review_file: str, side: str = "target") -> str:
    """Return the folder that holds the `side` ("target" or "head") snapshot
    for `review_file`."""
    return review_file.removesuffix(".json") + "-" + side


def _strip_top(member: tarfile.TarInfo, dest: str) -> tarfile.TarInfo | None:
    """Tar extraction filter: drop the archive's top-level folder from each
    path, and skip members that the `data` filter rejects as unsafe."""
    name = member.name.partition("/")[2]
    if not name:
        return None
    member = member.replace(name=name, deep=False)
    if member.islnk():
        member = member.replace(linkname=member.linkname.partition("/")[2], deep=False)
    try:
        return tarfile.data_filter(member, dest)
    except tarfile.FilterError:
        return None


def snapshot(review_file: str) -> None:
    """Download the target branch and the head commit of the MR saved in
    `review_file`, extract each one, and print the two folders. Reuse a
    folder if it already exists."""
    with open(review_file) as f:
        review = json.load(f)
    for side, ref in (("target", review["mr"]["target_branch"]),
                      ("head", review["mr"]["head_sha"])):
        dest = _snapshot_dir(review_file, side)
        if not os.path.isdir(dest):
            _download(review, ref, dest)
        print(f"{side}: {dest}")


def _download(review: dict[str, Any], ref: str, dest: str) -> None:
    """Download the repository archive of `review` at `ref` (a branch or a
    commit) from the forge API and extract it into `dest`."""
    url = urllib.parse.urlparse(review["repo_url"])
    host, project = url.netloc, url.path.strip("/")
    ref = urllib.parse.quote(ref, safe="")
    if review["forge"] == "github":
        headers = github_headers()
        archive = f"{_github_api(host)}/repos/{project}/tarball/{ref}"
    else:
        headers = gitlab_headers(host)
        archive = (f"https://{host}/api/v4/projects/"
                   f"{urllib.parse.quote(project, safe='')}/repository/archive.tar.gz?sha={ref}")
    # Extract into a temporary folder first, so a failed download never
    # leaves a partial snapshot that a later run would reuse.
    tmp = tempfile.mkdtemp(dir=os.path.dirname(dest))
    try:
        request = urllib.request.Request(archive, headers=headers)
        with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT) as resp, \
                tarfile.open(fileobj=resp, mode="r|gz") as tar:
            tar.extractall(tmp, filter=_strip_top)
    except (urllib.error.URLError, tarfile.TarError, OSError) as e:
        shutil.rmtree(tmp, ignore_errors=True)
        print(f"ERROR: Cannot download {archive}: {e}", file=sys.stderr)
        sys.exit(3)
    os.rename(tmp, dest)


# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------

def print_summary(review: dict[str, Any], path: str) -> None:
    """Print what the analysis starts from: the path of the saved JSON,
    metadata, description, counts, and one Markdown link per changed file.
    Diffs, discussions, and draft notes stay in the file."""
    mr = review["mr"]
    out = [
        f"Full data: {path}",
        f"Forge: {review['forge']}",
        f"Repository: {review['repo_url']}",
        f"Title: {mr['title']}",
        f"Branches: {mr['source_branch']} -> {mr['target_branch']}",
        f"Head commit: {mr['head_sha']}",
        f"Draft: {mr['draft']}",
        f"Discussions: {len(review['discussions'])}",
        f"Draft notes: {len(review['draft_notes'])}",
    ]
    if review.get("skipped_files"):
        out.append(f"Skipped files: {', '.join(review['skipped_files'])}")
    if review.get("truncated_files"):
        out.append(f"Truncated: {review['truncated_files']}")
    out += ["", "Description:", mr["description"].strip() or "(none)", "",
            f"Files ({len(review['changes'])}):"]
    for c in review["changes"]:
        diff = c["diff"].splitlines()
        added = sum(1 for line in diff if line.startswith("+"))
        removed = sum(1 for line in diff if line.startswith("-"))
        if c["new_file"]:
            status = "added"
        elif c["deleted_file"]:
            status = "deleted"
        elif c["renamed_file"]:
            status = f"renamed from {c['old_path']}"
        else:
            status = "modified"
        out.append(f"- [`{c['new_path']}`]({c['url']}) {status} +{added} -{removed}")
    print("\n".join(out))


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: fetch_review.py <mr-or-pr-url>\n"
              "       fetch_review.py link <review.json> <path>[:<line>] ...\n"
              "       fetch_review.py snapshot <review.json>",
              file=sys.stderr)
        sys.exit(1)

    if sys.argv[1] == "link" and len(sys.argv) >= 4:
        print_links(sys.argv[2], sys.argv[3:])
        return
    if sys.argv[1] == "snapshot" and len(sys.argv) == 3:
        snapshot(sys.argv[2])
        return

    forge, host, project, number = parse_url(sys.argv[1])
    if forge == "github":
        result = fetch_github(host, project, number)
    else:
        # GITLAB_HOST is a fallback for bare project names only; the URL host wins.
        result = fetch_gitlab(host or os.environ.get("GITLAB_HOST") or "gitlab.com",
                              project, number)

    path = f"/tmp/code-review-helper-{project.replace('/', '-')}-{number}.json"
    with open(path, "w") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
    print_summary(result, path)


if __name__ == "__main__":
    main()
