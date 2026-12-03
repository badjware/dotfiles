---
name: code-review-helper
description: "Deep-reviews a GitLab merge request or GitHub pull request: semantic what/why/how analysis, suggests a file review order, reports findings with links to the code (correctness risks, design choices, drift from the existing code, hardcoded values, security implications, missing tests), lists existing discussion threads to avoid duplicates, answers questions about the change, and proofreads the user's draft review notes for grammar and correctness. Use when the user wants to review a merge request or pull request, or asks about a specific one."
version: 2
updated: 2026-12-02
compatibility: "Requires python3 (stdlib only) and network access to the forge host. GitHub auth uses GITHUB_TOKEN or the gh CLI. GitLab auth uses GITLAB_TOKEN or the glab CLI."
---

# MR and PR review

Assists with reviewing a GitLab merge request or a GitHub pull request in three phases: initial analysis, Q&A, and notes proofreading.

The review is static analysis. Do not build, test, or run the project's code to check a finding unless the user asks. This is the job of the CI pipeline. Read the diff and the code instead. The skill's own script and read-only commands such as `rg`, `jq`, and `git log` are allowed. This also applies to the snapshots: read their files, never run them.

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

The script saves the full data to a JSON file and prints a summary: the path of the file, the metadata, the description, the number of discussions and draft notes, and one Markdown link for each changed file with its status and line counts. Use these file links exactly as printed in the review order. Do not build file links yourself. Run the fetch script only once in Phase 1: the summary does not change, so scroll back to it instead of running the script again.

Read diffs, discussions, and draft notes from the JSON file with `jq`. Do not print the whole file, because it is often too large for the bash tool. The JSON has these keys:

- `forge`, `repo_url`: the forge type and the web URL of the repository
- `mr`: title, description, source branch, target branch, head commit SHA, draft flag
- `changes`: list of file diffs (`old_path`, `new_path`, `new_file`, `deleted_file`, `renamed_file`, `diff`, `url`). `url` opens the file in the forge diff view.
- `discussions`: existing comment threads (`file`, `line`, `resolved`, `notes`). On GitHub, this includes the summary of each submitted review. `resolved` is always null on GitHub, whose REST API does not expose it.
- `draft_notes`: the user's unsubmitted notes (`note`, `file`, `line`). On GitHub, these are the comments and the summary of the user's pending review.
- `skipped_files`, when present: files the forge returned without a patch, because they are binary or too large
- `truncated_files`, when present: the forge capped its file list, so the diffs are incomplete

If `skipped_files` or `truncated_files` is present, mention it briefly.

### Snapshots

Download snapshots of the target branch and of the head commit. The script gets them from the forge API, without `git`, and prints both folders:

```bash
python3 ./scripts/fetch_review.py snapshot <json-file>
```

- `target`: the code before the change. Use it to search the existing code.
- `head`: the code with the change. Use it to read a changed file in full and to get line numbers in the new version.

Do not get repository files any other way, for example with `curl` or raw file URLs. Do not use a local checkout: it can be out of date or hold local edits.

### Search the existing code

Look for drift: new code that repeats a function, implementation, type, or value that already exists, or that does differently what existing code already does.

In the `target` folder, search with `rg -n <pattern>` for each new function, type, and constant name, and for each literal value in the diff. The `target` snapshot does not hold the change, so the change itself cannot appear as a match.

If the snapshot command fails, skip the search and say so in the report.

### Code links

Every code link in "Findings" comes from the `link` command, including links to existing code. Never build or edit a code link yourself, even when its pattern looks obvious. When a finding needs a line you have no link for, run the command again.

Give each line as `<path>:<line>`, with the line number from the `head` snapshot for a changed file, or from the `target` snapshot for existing code. Give a bare `<path>` to link to the whole file. Copy paths exactly from the diff, or from `rg` run inside a snapshot folder, so that paths are relative to the repository root:

```bash
python3 ./scripts/fetch_review.py link <json-file> <path>[:<line>] ...
```

A line shown in the diff links to the diff view. Other lines link to the file at the head commit, or on the target branch if the change does not touch the file. Once the snapshot exists, the command checks that each path outside the change exists on the target branch. If it reports a missing path, find the correct path before you use it in the report.

### Analysis to produce

**Do not** report things the user can see for themselves (author, pipeline status, conflict status, file sizes). Focus on understanding.

Read [references/overview-template.md](references/overview-template.md) and fill it in. Follow it exactly: omit sections that do not apply, do not add sections that are not in the template.

Look for: logic errors and unhandled edge cases, error handling gaps, drift and duplicates of existing code, hardcoded values that belong in a constant or configuration, convention breaks, abstractions or dependencies that do not pull their weight, security changes (auth, secrets, input validation, privilege), and changed logic without tests. This is a checklist, not a list of sections to fill.

**Inclusion rule.** Report a finding only if all of these are true:

- The reviewer can act on it: ask for a change or ask the author a question.
- You checked it against the code. If you cannot confirm it, check it now or drop it. Never write "I did not confirm" or "most likely".
- The description, a document in the change (such as an ADR), or an existing thread does not already acknowledge it as a known trade-off.
- It reports a problem. Never report that something is fine, expected, or not a blocker.

Severity: `blocker` must change before merge; `issue` should change; `question` needs an answer from the author; `nit` is minor and optional.

Do not list or summarize the existing discussions in the report, not even in a closing paragraph. Phase 3 uses them to find duplicate notes. A finding can mention a thread that already raises the same point, in one clause.

---

## Phase 2: Q&A

Answer questions about the change. The user can refer to a finding by its ID (`F1`, `F2`, ...) from the report. Reference specific files, functions, or diff lines when relevant.

If something the user asks about cannot be answered from the current context (e.g. after a compaction), re-run the fetch script to restore the data, then answer.

---

## Phase 3: Notes proofreading

Run the fetch script again, because the user usually writes notes after Phase 1. Then read the `draft_notes` key of the JSON file. If the user wrote the notes somewhere else, ask them to paste the notes or give the path of a file that holds them.

If there are no notes to review, tell the user.

Check each note against `discussions` and call out any that duplicate or closely overlap an existing thread so the user can decide whether to post it.

Review the notes on two dimensions:

1. **Grammar and clarity**: fix typos, awkward phrasing, unclear references. Suggest reworded versions where helpful.

2. **Correctness**: verify every factual claim against the diff:
   - Does the code actually do what the user says it does?
   - Is the user's suggested fix or advice technically sound given the full context of the changes?
   - Are there any contradictions with other parts of the diff the user may have missed?

Read [references/notes-template.md](references/notes-template.md) and fill it in. Follow it exactly. Do not add sections that are not in the template, such as extra text for findings the user did not write a note for.
