# Claude Wrapped

A recap of your time with Claude Code, as an animated page you open in your browser. Type `/wrapped` and get fourteen slides: messages sent, active hours, tokens, cost at API rates, your peak hour, an activity calendar, records, tools, projects, languages, your working style, badges, and a card you can save as an image.

Everything is computed on your machine. Nothing is uploaded.

[Version française](README.fr.md)

![The cost slide, with made-up demo data](docs/cost.jpg)

![The card to share, with made-up demo data](docs/card.jpg)

## Install

Copy this folder into your personal skills directory under the name `wrapped`.

macOS and Linux:

```bash
git clone https://github.com/GirardotN/claude-wrapped.git ~/.claude/skills/wrapped
```

Windows (PowerShell):

```powershell
git clone https://github.com/GirardotN/claude-wrapped.git "$env:USERPROFILE\.claude\skills\wrapped"
```

You need Python 3.8 or later. There is nothing else to install.

## Use

In Claude Code:

```
/wrapped              the current year
/wrapped 2025         a given year
/wrapped 2026-11      a given month
/wrapped month        the current month
/wrapped week         the last 7 days
/wrapped 30d          the last 30 days
/wrapped all          your whole history
/wrapped all en       choose the language (fr or en)
/wrapped private      leave project, file, command and skill names out of the page
/wrapped demo         made-up data, for screenshots
```

Or directly, without Claude:

```bash
python wrapped.py 2026 en
```

In the page: Space or the arrow keys move between slides, `L` switches language, `P` hides project and file names, `F` goes full screen.

## What it measures

| Slide | Where the number comes from |
|---|---|
| Messages | Prompts you typed. Tool results, sub-agent prompts and messages injected by the app are not counted. |
| Active time | Gaps between consecutive events, counted only when shorter than 5 minutes, on one merged timeline so parallel sessions are not doubled. |
| Tokens | The usage recorded with each reply, counted once per reply. |
| Lines of code | The patches recorded after each edit. |
| Projects | The folder each session was started in. Worktrees are folded into their project. |
| Marathon | The longest stretch without a break over 15 minutes. |

Resumed and forked sessions repeat earlier lines in a new transcript file. Every line is counted once.

### Cost at API rates

One slide shows what the same usage would have cost on the Claude API, by model and by token type. Each reply is priced on its own, with the public prices written in `wrapped.py` (`PRICES`, read on `PRICES_DATE`):

- input, output, cache reads, and 5-minute and 1-hour cache writes each have their own rate;
- Claude Haiku 5.5 moves to its higher rate when the prompt is over 100,000 tokens;
- fast mode doubles the rate on the models that offer it;
- web searches, which the API bills separately, are not counted.

It is an estimate: a subscription is not billed per token. When prices change, correct `PRICES`, or create `~/.claude/wrapped/prices.json` with rates in dollars per million tokens, keyed by the start of the model id:

```json
{
  "claude-opus-5-5": { "input": 4, "output": 20, "cache_read": 0.2, "cache_write_5m": 5, "cache_write_1h": 8 }
}
```

### One machine only

The skill reads the transcripts stored on the computer it runs on. Sessions started on another computer or in the cloud are not included.

## Privacy and safety

- `wrapped.py` uses the Python standard library only. It opens no socket and runs no other program. It asks your system to open the finished page in your browser, and `--no-open` skips that.
- It reads `~/.claude/projects/**/*.jsonl` (or `$CLAUDE_CONFIG_DIR/projects`).
- It writes two files, both in `~/.claude/wrapped/`: `cache.json` and the page. The cache holds counts, timestamps, tool names and file names. It holds no prompt text and no file contents.
- The page carries a Content-Security-Policy of `default-src 'none'`: it cannot load a script, font or image, or send a request.
- Text taken from transcripts is escaped before it is embedded and is only ever inserted as text.
- The page contains your project and file names. Before sending the HTML file to someone, generate it with `private`. The image card never contains names.
- The skill sets `disable-model-invocation`, so it runs only when you type `/wrapped`. It declares no pre-approved tools: Claude Code asks you before running the command.

## Develop

```bash
python -m unittest discover -s tests
python wrapped.py demo --out demo.html
```

`wrapped.py` reads and aggregates; `template.html` holds all the markup, styles and both languages. To add a language, add a block to `STR` in the template.

## Credits

The idea of a `/wrapped` skill comes from [natedemoss/Claude-Code-Wrapped-Skill](https://github.com/natedemoss/Claude-Code-Wrapped-Skill). This is an independent rewrite and shares no code with it.

MIT licence.
