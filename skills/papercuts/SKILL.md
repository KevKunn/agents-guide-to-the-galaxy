---
name: papercuts
description: "Maintain ~/code/papercuts.md, the log of tooling problems and their fixes. Read it FIRST when tooling fails unexpectedly or an error looks familiar; append after solving one. Use for 'check the papercuts', 'log this papercut', or /papercuts."
---

# Papercuts

One machine-global log of development friction, shared by every agent session on this machine.

**File:** `C:\Users\KevinCsele\code\papercuts.md` (`~/code/papercuts.md` in Bash).

A papercut is a problem in the tooling, the environment, the configuration or the
workflow. It is not a bug in the product code. Product bugs belong in Jira.

## Read it first

Read the log before you debug, when:

- A tool, command or MCP server fails and the cause is not clear.
- An error message looks familiar.
- A build, restore, test run or container build breaks on the environment, not on the code.
- A path, credential, port or version does not behave as documented.
- The user asks "did we hit this before".

Grep the log for a keyword. Do not read the whole file:

```bash
grep -i "locked-mode" ~/code/papercuts.md
```

Read the full file only when the grep finds nothing and the symptom stays unclear.

## Append a row

Append a row when both conditions are true:

- You lost time to a papercut. Use 10 minutes as the limit.
- You found the fix, or you found the reason and a workaround.

Do not append a problem you did not solve. Do not append a one-off typo.

Write one row. Append it to the end of the table:

```bash
printf '| %s | %s | %s | %s |\n' "$(date +%F)" "<symptom>" "<fix>" "<project>" >> ~/code/papercuts.md
```

| Column | Content |
| --- | --- |
| date | `YYYY-MM-DD` |
| symptom | The observable failure. Quote the exact error text when it is short. |
| fix | The command, setting or change that resolved it. |
| project | The repository or tool, for example `WwCafDb`, `agents-guide-to-the-galaxy`, `docker`. |

Keep each cell to one line. Escape a `|` inside a cell as `\|`.

## Rules

- One row for one problem. Update the existing row instead of a duplicate row.
- Write the fix so a later session can apply it without the session context.
- Never write a password, a token, a connection string or a licence key into the log.
- Tell the user in one line when you append a row. Do not ask first.
- Create the file with the table header when it does not exist.
