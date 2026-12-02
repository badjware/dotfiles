---
name: mr-review
description: "Deep-reviews a GitLab merge request or GitHub pull request: semantic what/why/how analysis, flags code areas needing attention (correctness risks, design choices, security implications, missing tests, introduced TODOs), lists existing discussion threads to avoid duplicates, answers questions about the change, and proofreads the user's draft review notes for grammar and correctness. Use when the user wants to review a merge request or pull request, or asks about a specific one."
version: 1
updated: 2026-12-02
compatibility: "Requires python3 (stdlib only) and network access to the forge host. GitHub auth uses GITHUB_TOKEN or the gh CLI. GitLab auth uses GITLAB_TOKEN or the glab CLI."
---

# MR and PR review

Assists with reviewing a GitLab merge request or a GitHub pull request in three phases: initial analysis, Q&A, and notes proofreading.

## Setup

The fetch script selects the forge from the URL, so GitHub Enterprise and self-hosted GitLab need no extra configuration. If the script reports a missing token, tell the user to set one:

- GitLab: `export GITLAB_TOKEN=<personal-access-token>`, or run `glab auth login`
- GitHub: `export GITHUB_TOKEN=<token>`, or run `gh auth login`

## Phase 1: Fetch and analyze

If the user provided a merge request or pull request URL (as a command argument or in their message), use it. Otherwise ask for it.

Run the fetch script:

```bash
python3 ./scripts/fetch_review.py <mr-or-pr-url>
```

The script outputs JSON with these keys:

- `mr`: title, description, source branch, target branch, draft flag
- `changes`: list of file diffs (`old_path`, `new_path`, `new_file`, `deleted_file`, `renamed_file`, `diff`)
- `discussions`: existing comment threads (`file`, `line`, `resolved`, `notes`). `resolved` is always null on GitHub, whose REST API does not expose it.
- `draft_notes`: the user's unsubmitted notes. Empty on GitHub.
- `skipped_files`, when present: files the forge returned without a patch, because they are binary or too large
- `truncated_files`, when present: the forge capped its file list, so the diffs are incomplete

If `skipped_files` or `truncated_files` is present, mention it briefly.

### Analysis to produce

**Do not** report things the user can see for themselves (author, pipeline status, conflict status, file sizes). Focus on understanding.

Read [references/overview-template.md](references/overview-template.md) and fill it in. Follow it exactly: omit sections that do not apply, do not add sections that are not in the template.

---

## Phase 2: Q&A

Answer questions about the change. Reference specific files, functions, or diff lines when relevant.

If something the user asks about cannot be answered from the current context (e.g. after a compaction), re-run the fetch script to restore the data, then answer.

---

## Phase 3: Notes proofreading

On GitLab, the user's draft notes are already in the `draft_notes` key of the Phase 1 output. GitHub has no API for unsubmitted review comments, so ask the user to paste their notes or give the path of a file that holds them.

If there are no notes to review, tell the user.

Check each note against `discussions` and call out any that duplicate or closely overlap an existing thread so the user can decide whether to post it.

Review the notes on two dimensions:

1. **Grammar and clarity**: fix typos, awkward phrasing, unclear references. Suggest reworded versions where helpful.

2. **Correctness**: verify every factual claim against the diff:
   - Does the code actually do what the user says it does?
   - Is the user's suggested fix or advice technically sound given the full context of the changes?
   - Are there any contradictions with other parts of the diff the user may have missed?

Present the proofread version with issues called out inline, then a clean final version the user can copy-paste.
