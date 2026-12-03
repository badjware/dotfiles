# Notes proofreading

> One section per note, in file order, then line order. Number the notes `N1`, `N2`, ... so the user can refer to them. The location is a link from the `link` command for the note's `file` and `line`, with `path:line` as the link text. Use "Review summary" for a note with no file, and "Pasted note" for a note the user pasted. Omit the Duplicate line and the Issues list when they do not apply. If a note has no issues, write "No change." and omit the final version.

## N{n}: [`{path}:{line}`]({link})

**Duplicate:** {the existing thread that raises the same point, with its author, in one sentence}

- `grammar` {the wrong text, then the fix}
- `clarity` {the unclear part, and why a reader can misread it}
- `correctness` {the claim that does not match the code, and what the code does, with a link from the `link` command}

```markdown
{the final version, ready to paste, in the language of the original note}
```
