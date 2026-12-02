# Review: {title}

`{source_branch}` → `{target_branch}`

---

## What

{2-4 sentence summary of what the change does, based on description and diffs.}

## Why

{Motivation behind the change. Flag if unclear.}

## How

{Approach taken: architecture, patterns, notable implementation choices. Reference specific files/functions.}

## Suggested Review Order

> Order files so each one builds on the ones before it: data models, types, and interfaces first, then the core logic, then its callers, then tests. Every file is a separate link, copied from the file list that the fetch script prints. Do not shorten or merge file names (for example, never `FooController/Mapper/Views.cs` for three files). Group closely related files on one line, with one link for each file. List generated files, lock files, and trivial renames last on a single line.

1. [`{path}`]({url}): {one sentence: what this file contributes and why read it at this point}
2. ...

---

## Areas Needing Attention

> Omit any category that does not apply. Start each finding with a short bold label. Each category suggests labels, but use another one when it fits better. When a finding is about specific code, link to it with links from the `link` command. The link text is `path:line` or the name of the symbol, such as a function or a constant. A duplicate or drift finding links to both the new code and the existing code. If the existing code was not searched, say so in one line here.

- **{Label}:** [`{path}:{line}` or `{symbol}`]({link}) {finding}

### Correctness Risks
{Logic that looks wrong or fragile, unhandled edge cases, error handling gaps. Labels: Logic, Edge case, Error handling.}

### Design Concerns
{Questionable abstractions and coupling. Drift from the existing code: a function, implementation, type, or value that already exists, or an existing pattern done differently. Hardcoded values that belong in a constant or in configuration. Deviation from codebase conventions. Labels: Duplicate, Drift, Hardcoded, Convention, Abstraction.}

### Introduced Complexity
{Abstractions that may not pull their weight, hard-to-follow logic, new dependencies. Labels: Complexity, Dependency.}

### Security
{Changes to auth flows, secrets handling, input validation, privilege escalation paths. Labels: Auth, Secrets, Input validation.}

### Missing Tests
{Changed logic with no accompanying test changes. Label: Missing test.}

### Sensitive Paths
{Config files, infrastructure, deployment scripts, secret management. Labels: Config, Infrastructure, Deployment.}
