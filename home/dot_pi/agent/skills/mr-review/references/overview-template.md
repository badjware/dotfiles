# Review: {title}

`{source_branch}` → `{target_branch}`

---

## What

{1-2 sentences: what the change does, based on the description and the diffs.}

## Why

{1-2 sentences: the motivation. Flag it if unclear.}

## How

{Only the implementation choices that are not obvious from the diff and that the description does not explain. At most 3 short bullets. Omit the section if there are none.}

## Suggested Review Order

> Order files so each one builds on the ones before it: data models, types, and interfaces first, then the core logic, then its callers, then tests. Every file is a separate link, copied from the file list that the fetch script prints. Do not shorten or merge file names (for example, never `FooController/Mapper/Views.cs` for three files). Group closely related files on one line, with one link for each file. List generated files, lock files, and trivial renames last on a single line.

1. [`{path}`]({url}): {one sentence: what this file contributes and why read it at this point}
2. ...

---

## Findings

> One flat list, sorted by severity: `blocker`, then `issue`, then `question`, then `nit`. Only findings that pass the inclusion rule in SKILL.md. Start each finding with its ID (`F1`, `F2`, ... in list order), the severity, and a short bold label (for example Logic, Edge case, Drift, Duplicate, Missing test, Auth). When a finding is about specific code, link to it with links from the `link` command. The link text is `path:line` or the name of the symbol, such as a function or a constant. A duplicate or drift finding links to both the new code and the existing code. If the existing code was not searched, say so in one line here. If no finding passes the rule, write "Nothing found."

- **F{n}** `{severity}` **{Label}:** [`{path}:{line}` or `{symbol}`]({link}) {finding}
