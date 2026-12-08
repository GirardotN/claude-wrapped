---
name: wrapped
description: Build "Claude Wrapped", an animated recap page of the user's own Claude Code usage (messages, active time, tokens, tools, projects, languages, streaks, badges), generated locally with no network access. Use when the user types /wrapped or asks for their Claude Code recap, stats or year in review.
argument-hint: "[2026 | 2026-11 | month | week | 30d | all] [fr | en] [private] [demo]"
disable-model-invocation: true
---

# Claude Wrapped

The user typed: `$ARGUMENTS`

Run one command, then report in one or two sentences. Do not read the transcripts yourself and do not add statistics of your own.

## 1. Build the argument list

Never paste the user's text into the shell. Pick only from these tokens, and drop anything else:

| The user wrote | Pass |
|---|---|
| a year such as `2026` | `2026` |
| a month such as `2026-11` | `2026-11` |
| `year`, `month`, `week`, `all` (or `année`, `mois`, `semaine`, `tout`) | `year`, `month`, `week`, `all` |
| a number of days such as `30d` or `30j` | `30d` |
| `fr` or `en` | `fr` or `en` |
| `private`, `privé`, `anonyme` | `--private` |
| `demo`, `démo` | `--demo` |

With no period the script uses the current year. With no language, pass the language the user is writing in (`fr` or `en`).

## 2. Run it

```
python "${CLAUDE_SKILL_DIR}/wrapped.py" <arguments>
```

If `python` is not found, try `python3`, then `py -3`. Python 3.8 or later is the only requirement.

## 3. Report

The script prints one status line, then a line of totals.

- `OK <path>`: the page is written and already open in the browser. Tell the user so, give the path, and mention the keys: Space or the arrows to move, `L` to switch language, `P` to hide project and file names, `F` for full screen.
- `EMPTY ...`: nothing happened in that period. Suggest `/wrapped all`.
- `ERROR ...`: relay the message as it is.

Answer in the user's language.

## What the script does

It reads the session transcripts under the Claude Code config directory (`~/.claude/projects`), counts things, and writes two files under `~/.claude/wrapped/`: a cache and the HTML page. It uses the Python standard library only, makes no network request, and the page itself carries a Content-Security-Policy that blocks all loading. `--private` leaves project, file, command and skill names out of the page.
