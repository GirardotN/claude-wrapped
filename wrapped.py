#!/usr/bin/env python3
"""Claude Wrapped - a local, offline recap of your Claude Code usage.

Reads the session transcripts Claude Code keeps under ~/.claude/projects,
aggregates them, and writes one self-contained HTML page.

Standard library only. No network access. Nothing leaves this machine.
The only files written are a cache and the generated page, both under
<claude config dir>/wrapped/.
"""

import argparse
import calendar
import collections
import datetime as dt
import json
import locale
import os
import random
import re
import sys
import webbrowser
from pathlib import Path

CACHE_VERSION = 3
GAP = 300           # seconds: a longer silence is not counted as active time
STRETCH_GAP = 900   # seconds: a longer silence ends a "marathon" stretch

HERE = Path(__file__).resolve().parent
CONFIG_DIR = Path(os.environ.get("CLAUDE_CONFIG_DIR") or (Path.home() / ".claude"))
PROJECTS_DIR = CONFIG_DIR / "projects"
OUT_DIR = CONFIG_DIR / "wrapped"
CACHE_FILE = OUT_DIR / "cache.json"

# Bulky transcript lines that hold nothing we count; skipped before JSON parsing.
SKIP_PREFIXES = (
    b'{"type":"api-request', b'{"type":"data-flow', b'{"type":"attachment"',
    b'{"type":"file-history', b'{"type":"queue-operation"',
)
FILE_TOOLS = {"Edit", "Write", "Read", "NotebookEdit", "MultiEdit"}
SHELL_TOOLS = {"Bash", "PowerShell"}
AGENT_TOOLS = {"Agent", "Task"}
GIT_COMMIT = re.compile(r"\bgit\b[^|;&\n]*\bcommit\b")
COMMAND_TAG = re.compile(r"<command-name>\s*(/[^<\s]+)\s*</command-name>")

# Claude API list prices in USD per million tokens, from
# https://platform.claude.com/docs/en/about-claude/pricing (read on PRICES_DATE).
# (input, output, cache read, 5-minute cache write, 1-hour cache write)
# The longest matching prefix of the model id wins.
PRICES_DATE = "2026-12-08"
PRICES = {
    "claude-fable-5-2": (8, 40, 0.20, 10, 16), "claude-mythos-5-2": (8, 40, 0.20, 10, 16),
    "claude-fable-5-1": (10, 50, 0.25, 12.5, 20), "claude-mythos-5-1": (10, 50, 0.25, 12.5, 20),
    "claude-fable-5": (10, 50, 1, 12.5, 20), "claude-mythos-5": (10, 50, 1, 12.5, 20),
    "claude-opus-5-5": (4, 20, 0.20, 5, 8),
    "claude-opus-5": (5, 25, 0.50, 6.25, 10), "claude-opus-4-8": (5, 25, 0.50, 6.25, 10),
    "claude-opus-4-7": (5, 25, 0.50, 6.25, 10), "claude-opus-4-6": (5, 25, 0.50, 6.25, 10),
    "claude-opus-4-5": (5, 25, 0.50, 6.25, 10),
    "claude-opus-4-1": (15, 75, 1.50, 18.75, 30), "claude-opus-4": (15, 75, 1.50, 18.75, 30),
    "claude-sonnet-5-5": (2, 10, 0.10, 2.5, 4), "claude-sonnet-5": (2, 10, 0.20, 2.5, 4),
    "claude-sonnet-4": (3, 15, 0.30, 3.75, 6),
    "claude-haiku-5-5": (0.10, 0.50, 0.01, 0.125, 0.20),
    "claude-haiku-4-5": (1, 5, 0.10, 1.25, 2),
}
# Claude Haiku 5.5 charges these rates for a request whose prompt is over 100,000 tokens.
HAIKU_55_LONG = (0.50, 2.50, 0.05, 0.625, 1)
# Fast mode doubles the rates on the models that offer it.
FAST_MODELS = ("claude-fable-5-2", "claude-mythos-5-2", "claude-opus-5-5", "claude-opus-5")

LANGS = {
    "py": "Python", "pyi": "Python", "ipynb": "Jupyter", "js": "JavaScript", "mjs": "JavaScript",
    "cjs": "JavaScript", "jsx": "JavaScript", "ts": "TypeScript", "tsx": "TypeScript",
    "html": "HTML", "htm": "HTML", "css": "CSS", "scss": "CSS", "sass": "CSS", "less": "CSS",
    "md": "Markdown", "mdx": "Markdown", "json": "JSON", "jsonl": "JSON", "yml": "YAML",
    "yaml": "YAML", "toml": "TOML", "rs": "Rust", "go": "Go", "java": "Java", "kt": "Kotlin",
    "swift": "Swift", "c": "C", "h": "C", "cpp": "C++", "cc": "C++", "hpp": "C++", "cs": "C#",
    "rb": "Ruby", "php": "PHP", "sh": "Shell", "bash": "Shell", "zsh": "Shell",
    "ps1": "PowerShell", "sql": "SQL", "vue": "Vue", "svelte": "Svelte", "astro": "Astro",
    "lua": "Lua", "dart": "Dart", "r": "R", "tex": "LaTeX", "xml": "XML", "svg": "SVG",
    "txt": "Text", "csv": "CSV", "ini": "Config", "cfg": "Config", "env": "Config",
    "gd": "GDScript", "ex": "Elixir", "exs": "Elixir", "scala": "Scala", "zig": "Zig",
}


# ── Reading transcripts ──────────────────────────────────────────────────────

def parse_ts(s):
    """'2026-09-30T20:14:11.229Z' -> epoch seconds (UTC)."""
    try:
        return int(calendar.timegm((int(s[0:4]), int(s[5:7]), int(s[8:10]),
                                    int(s[11:13]), int(s[14:16]), int(s[17:19]))))
    except Exception:
        return None


def basename(p):
    return re.split(r"[\\/]", str(p or ""))[-1][:80]


def ev_assistant(m):
    msg = m.get("message")
    if not isinstance(msg, dict):
        return None
    model = str(msg.get("model") or "")
    uid = str(m.get("uuid") or "")[:18]
    ts = parse_ts(str(m.get("timestamp") or ""))
    if not uid or ts is None or model.startswith("<"):
        return None
    u = msg.get("usage") if isinstance(msg.get("usage"), dict) else {}
    tools = []
    content = msg.get("content")
    for b in content if isinstance(content, list) else []:
        if not isinstance(b, dict) or b.get("type") != "tool_use":
            continue
        name = str(b.get("name") or "?")[:90]
        inp = b.get("input") if isinstance(b.get("input"), dict) else {}
        detail = ""
        if name in FILE_TOOLS:
            detail = basename(inp.get("file_path") or inp.get("notebook_path"))
        elif name == "Skill":
            detail = str(inp.get("skill") or "")[:60]
        elif name in AGENT_TOOLS:
            detail = str(inp.get("subagent_type") or "")[:60]
        elif name in SHELL_TOOLS and GIT_COMMIT.search(str(inp.get("command") or "")):
            detail = "commit"
        tools.append(name + "\t" + detail)

    def n(k):
        v = u.get(k)
        return v if isinstance(v, int) else 0

    split = u.get("cache_creation") if isinstance(u.get("cache_creation"), dict) else {}
    one_hour = split.get("ephemeral_1h_input_tokens")
    return [0, uid, ts, str(m.get("sessionId") or "")[:13], model, str(msg.get("id") or uid)[:32],
            n("input_tokens"), n("output_tokens"), n("cache_read_input_tokens"),
            n("cache_creation_input_tokens"), 1 if m.get("isSidechain") else 0, tools,
            one_hour if isinstance(one_hour, int) else 0, 1 if u.get("speed") == "fast" else 0]


def ev_user(m):
    uid = str(m.get("uuid") or "")[:18]
    ts = parse_ts(str(m.get("timestamp") or ""))
    if not uid or ts is None:
        return None
    sid = str(m.get("sessionId") or "")[:13]
    r = m.get("toolUseResult")
    if r is not None:
        # An edit result: count changed lines from the recorded patch.
        if isinstance(r, dict) and isinstance(r.get("structuredPatch"), list) and r.get("filePath"):
            added = removed = 0
            for hunk in r["structuredPatch"]:
                for line in (hunk.get("lines") or []) if isinstance(hunk, dict) else []:
                    if line[:1] == "+":
                        added += 1
                    elif line[:1] == "-":
                        removed += 1
            if not r["structuredPatch"] and r.get("type") == "create" and isinstance(r.get("content"), str):
                added = r["content"].count("\n") + 1 if r["content"] else 0
            if added or removed:
                return [2, uid, ts, sid, added, removed, basename(r["filePath"])]
        return None
    if m.get("isSidechain") or m.get("isMeta") or m.get("isCompactSummary"):
        return None
    origin = m.get("origin")
    if isinstance(origin, dict) and origin.get("kind") != "human":
        return None
    msg = m.get("message")
    content = msg.get("content") if isinstance(msg, dict) else None
    if isinstance(content, list):
        if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
            return None
        text = " ".join(str(b.get("text") or "") for b in content
                        if isinstance(b, dict) and b.get("type") == "text")
    elif isinstance(content, str):
        text = content
    else:
        return None
    text = text.strip()
    cmd = COMMAND_TAG.search(text)
    if cmd:
        return [1, uid, ts, sid, 0, cmd.group(1)[:40], 0]
    if not text or (not isinstance(origin, dict) and text.startswith("<")):
        return None  # injected by the harness, not typed by a person
    return [1, uid, ts, sid, len(text), "", 0]


def scan_file(path):
    events, cwds = [], collections.Counter()
    try:
        with open(path, "rb") as fh:
            for raw in fh:
                if raw.startswith(SKIP_PREFIXES) or b'"timestamp"' not in raw:
                    continue
                try:
                    m = json.loads(raw)
                except Exception:
                    continue
                if not isinstance(m, dict):
                    continue
                t = m.get("type")
                if t == "assistant":
                    e = ev_assistant(m)
                elif t == "user":
                    e = ev_user(m)
                elif t == "pr-link":
                    ts = parse_ts(str(m.get("timestamp") or ""))
                    e = [3, str(m.get("prUrl") or "")[:200], ts] if ts and m.get("prUrl") else None
                else:
                    continue
                if isinstance(m.get("cwd"), str):
                    cwds[m["cwd"]] += 1
                if e:
                    events.append(e)
    except OSError:
        pass
    return {"ev": events, "cwd": [c for c, _ in cwds.most_common(12)]}


def load_transcripts(use_cache=True, progress=True):
    """Return {relative path: {"ev": [...], "cwd": [...]}} using an incremental cache."""
    cache = {}
    if use_cache:
        try:
            raw = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
            if raw.get("v") == CACHE_VERSION:
                cache = raw.get("files", {})
        except Exception:
            cache = {}
    found, todo = {}, []
    if PROJECTS_DIR.is_dir():
        for root, _dirs, names in os.walk(str(PROJECTS_DIR)):
            for name in names:
                if not name.endswith(".jsonl"):
                    continue
                full = os.path.join(root, name)
                try:
                    st = os.stat(full)
                except OSError:
                    continue
                rel = os.path.relpath(full, str(PROJECTS_DIR)).replace("\\", "/")
                sig = [st.st_size, int(st.st_mtime)]
                old = cache.get(rel)
                if old and old.get("sig") == sig:
                    found[rel] = old
                else:
                    todo.append((rel, full, sig))
    total = sum(s[0] for _, _, s in todo) or 1
    done = 0
    for rel, full, sig in todo:
        rec = scan_file(full)
        rec["sig"] = sig
        found[rel] = rec
        done += sig[0]
        if progress and sys.stderr.isatty():
            sys.stderr.write("\r  reading transcripts... %3d%%" % (100 * done // total))
            sys.stderr.flush()
    if todo and progress and sys.stderr.isatty():
        sys.stderr.write("\r" + " " * 40 + "\r")
    if use_cache and (todo or len(found) != len(cache)):
        try:
            OUT_DIR.mkdir(parents=True, exist_ok=True)
            tmp = CACHE_FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps({"v": CACHE_VERSION, "files": found}, separators=(",", ":")),
                           encoding="utf-8")
            os.replace(str(tmp), str(CACHE_FILE))
        except OSError:
            pass
    return found


# ── Project names ────────────────────────────────────────────────────────────

def _encode(path):
    return re.sub(r"[^A-Za-z0-9]", "-", path).lower()


def _norm_cwd(c):
    m = re.match(r"^/([a-zA-Z])/(.*)$", c) if os.name == "nt" else None
    return "%s:\\%s" % (m.group(1).upper(), m.group(2).replace("/", "\\")) if m else c


def project_names(files):
    """Map each top-level transcript folder to a readable project name.

    Claude Code names the folder after the start directory with every
    non-alphanumeric character replaced by '-', which cannot be reversed.
    We recover the real name from a working directory recorded inside.
    """
    by_top = collections.defaultdict(list)
    for rel, rec in files.items():
        by_top[rel.split("/")[0]].extend(rec.get("cwd") or [])
    names = {}
    for top, cwds in by_top.items():
        base = top.split("--claude-worktrees-")[0]
        cands = [_norm_cwd(c) for c in cwds]
        root = next((c for c in cands if _encode(c) == base.lower()), None)
        if root is None:
            cut = [c for c in cands if _encode(c).startswith(base.lower())]
            if cut:
                root = min(cut, key=len)[:len(base)]
        probe = (root or base).lower()
        if "scratch-workspaces" in probe or "scratch" in basename(probe):
            names[top] = "\x00scratch"
        elif root:
            names[top] = basename(root.rstrip("\\/")) or base
        else:
            names[top] = base.strip("-").split("-")[-1] or base
    return names


# ── Period ───────────────────────────────────────────────────────────────────

def resolve_period(arg, now):
    a = (arg or "year").strip().lower()
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if a in ("year", "annee", "année", "an"):
        a = str(now.year)
    if re.fullmatch(r"\d{4}", a):
        y = int(a)
        return {"kind": "year", "value": a}, dt.datetime(y, 1, 1), dt.datetime(y + 1, 1, 1)
    if a in ("month", "mois"):
        a = "%04d-%02d" % (now.year, now.month)
    m = re.fullmatch(r"(\d{4})-(\d{1,2})", a)
    if m and 1 <= int(m.group(2)) <= 12:
        y, mo = int(m.group(1)), int(m.group(2))
        end = dt.datetime(y + (mo == 12), mo % 12 + 1, 1)
        return {"kind": "month", "value": "%04d-%02d" % (y, mo)}, dt.datetime(y, mo, 1), end
    if a in ("week", "semaine"):
        a = "7d"
    m = re.fullmatch(r"(\d{1,4})[dj]", a)
    if m and int(m.group(1)) > 0:
        n = int(m.group(1))
        return ({"kind": "days", "value": str(n)},
                midnight - dt.timedelta(days=n - 1), midnight + dt.timedelta(days=1))
    if a in ("all", "tout", "toujours"):
        return {"kind": "all", "value": ""}, None, None
    raise ValueError(a)


# ── Aggregation ──────────────────────────────────────────────────────────────

def active_seconds(stamps):
    total = 0
    for a, b in zip(stamps, stamps[1:]):
        if b - a <= GAP:
            total += b - a
    return total


def model_name(mid):
    s = re.sub(r"-\d{8}$", "", mid.replace("claude-", ""))
    parts = s.split("-")
    words = [p.capitalize() for p in parts if not p.isdigit()]
    nums = [p for p in parts if p.isdigit()]
    return (" ".join(words) + (" " + ".".join(nums) if nums else "")).strip() or mid


def tool_label(name):
    if name.startswith("mcp__"):
        parts = name.split("__")
        return parts[-1].replace("_", " ").replace("-", " ")
    return name


def top(counter, n, key="n"):
    return [{"name": k, key: v} for k, v in counter.most_common(n)]


def load_prices():
    """The built-in list prices, plus any override from a prices.json file."""
    prices = dict(PRICES)
    for p in (HERE / "prices.json", OUT_DIR / "prices.json"):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        for key, v in data.items() if isinstance(data, dict) else []:
            try:
                prices[str(key)] = (float(v["input"]), float(v["output"]), float(v["cache_read"]),
                                    float(v["cache_write_5m"]), float(v["cache_write_1h"]))
            except Exception:
                continue
    return prices


def price_response(prices, model, tok_in, tok_out, read, write, write_1h, fast):
    """Cost in USD of one API response, split as [input, output, cache read, cache write]; None if unknown."""
    key = max((k for k in prices if model.startswith(k)), key=len, default=None)
    if key is None:
        return None
    rate = prices[key]
    if key == "claude-haiku-5-5" and tok_in + read + write > 100_000 and rate == PRICES[key]:
        rate = HAIKU_55_LONG
    k = (2 if fast and key in FAST_MODELS else 1) / 1e6
    write_1h = min(write_1h, write)
    return [tok_in * rate[0] * k, tok_out * rate[1] * k, read * rate[2] * k,
            ((write - write_1h) * rate[3] + write_1h * rate[4]) * k]


def aggregate(file_events, t0, t1):
    """file_events: iterable of (project name, events). Returns the page data or None."""
    seen = set()
    A, U, P, prs = [], [], [], {}
    for proj, events in file_events:
        for e in events:
            ts = e[2]
            if (t0 is not None and ts < t0) or (t1 is not None and ts >= t1):
                continue
            if e[0] == 3:
                prs.setdefault(e[1], ts)
                continue
            if e[1] in seen:
                continue
            seen.add(e[1])
            (A if e[0] == 0 else U if e[0] == 1 else P).append((proj, e))
    if not A and not U:
        return None

    local = dt.datetime.fromtimestamp

    def day(ts):
        return local(ts).strftime("%Y-%m-%d")

    # Tokens: several transcript lines share one API response; count each once.
    responses = {}
    tools = collections.Counter()
    file_edits = collections.Counter()
    skills = collections.Counter()
    agent_types = collections.Counter()
    commits = 0
    stamps = []
    by_session = collections.defaultdict(list)
    by_project = collections.defaultdict(list)
    session_project = {}
    for proj, e in A:
        r = responses.get(e[5])
        if r is None:
            responses[e[5]] = [e[4], e[6], e[7], e[8], e[9]] + (e[12:14] if len(e) > 13 else [0, 0])
        else:
            for i in (1, 2, 3, 4):
                r[i] = max(r[i], e[5 + i])
            if len(e) > 13:
                r[5], r[6] = max(r[5], e[12]), max(r[6], e[13])
        stamps.append(e[2])
        by_session[e[3]].append(e[2])
        by_project[proj].append(e[2])
        if not e[10]:
            session_project.setdefault(e[3], proj)
        for tool in e[11]:
            name, _, detail = tool.partition("\t")
            if name.startswith("mcp__ccd_"):
                continue  # the desktop app's own bookkeeping, not work
            tools[name] += 1
            if name in ("Edit", "Write", "NotebookEdit", "MultiEdit") and detail:
                file_edits[detail] += 1
            elif name == "Skill" and detail:
                skills[detail.split(":")[-1]] += 1
            elif name in AGENT_TOOLS:
                agent_types[detail or "general-purpose"] += 1
            elif detail == "commit":
                commits += 1

    models = collections.defaultdict(lambda: [0, 0, 0, 0])
    prices = load_prices()
    model_cost = collections.Counter()
    type_cost = [0.0, 0.0, 0.0, 0.0]
    unpriced = set()
    for model, i, o, cr, cw, cw1h, fast in responses.values():
        m = models[model]
        m[0] += i; m[1] += o; m[2] += cr; m[3] += cw
        parts = price_response(prices, model, i, o, cr, cw, cw1h, fast)
        if parts is None:
            unpriced.add(model)
            continue
        model_cost[model] += sum(parts)
        for k in range(4):
            type_cost[k] += parts[k]
    tok_in = sum(m[0] for m in models.values())
    tok_out = sum(m[1] for m in models.values())
    tok_cr = sum(m[2] for m in models.values())
    tok_cw = sum(m[3] for m in models.values())
    tok_total = tok_in + tok_out + tok_cr + tok_cw

    # Prompts typed by a person.
    hours = [0] * 24
    dow = [0] * 7
    commands = collections.Counter()
    prompt_days = collections.Counter()
    session_prompts = collections.Counter()
    project_prompts = collections.Counter()
    lengths = []
    latest = None
    for proj, e in U:
        d = local(e[2])
        stamps.append(e[2])
        by_session[e[3]].append(e[2])
        by_project[proj].append(e[2])
        session_project.setdefault(e[3], proj)
        hours[d.hour] += 1
        dow[d.weekday()] += 1
        prompt_days[d.strftime("%Y-%m-%d")] += 1
        session_prompts[e[3]] += 1
        project_prompts[proj] += 1
        if e[5]:
            commands[e[5]] += 1
        else:
            lengths.append(e[4])
        if d.hour < 5:
            key = d.hour * 60 + d.minute
            if latest is None or key > latest[0]:
                latest = (key, d)
    if not U:  # no typed prompts recorded: fall back to Claude's own activity
        for _proj, e in A:
            d = local(e[2])
            hours[d.hour] += 1
            dow[d.weekday()] += 1

    # Active time and stretches, on one merged timeline so parallel sessions are not doubled.
    stamps.sort()
    day_active = collections.Counter()
    for a, b in zip(stamps, stamps[1:]):
        if b - a <= GAP:
            day_active[day(a)] += b - a
    for s in (stamps[0], stamps[-1]):
        day_active[day(s)] += 0
    for d in prompt_days:
        day_active[d] += 0
    active_total = sum(day_active.values())
    best = (0, stamps[0])
    start = prev = stamps[0]
    for s in stamps[1:] + [stamps[-1] + STRETCH_GAP + 1]:
        if s - prev > STRETCH_GAP:
            if prev - start > best[0]:
                best = (prev - start, start)
            start = s
        prev = s

    active_days = sorted(d for d in day_active)
    dates = [dt.date(int(d[:4]), int(d[5:7]), int(d[8:10])) for d in active_days]
    streak = cur = 1
    streak_end = dates[0]
    for a, b in zip(dates, dates[1:]):
        cur = cur + 1 if (b - a).days == 1 else 1
        if cur > streak:
            streak, streak_end = cur, b
    busiest = max(active_days, key=lambda d: (day_active[d], prompt_days[d]))

    sessions = []
    for sid, st in by_session.items():
        st.sort()
        sessions.append((active_seconds(st), sid, st[0]))
    longest = max(sessions)

    # Lines of code.
    added = removed = 0
    lang_lines = collections.Counter()
    lang_files = collections.defaultdict(set)
    project_lines = collections.Counter()
    for proj, e in P:
        added += e[4]
        removed += e[5]
        ext = e[6].rsplit(".", 1)[-1].lower() if "." in e[6] else ""
        lang = LANGS.get(ext) or (ext.upper()[:10] if ext else "?")
        lang_lines[lang] += e[4] + e[5]
        lang_files[lang].add(e[6])
        project_lines[proj] += e[4] + e[5]

    proj_secs = {p: active_seconds(sorted(st)) for p, st in by_project.items()}
    proj_total = sum(proj_secs.values()) or 1
    projects = [{"name": p, "sec": s, "prompts": project_prompts[p], "lines": project_lines[p],
                 "share": s / proj_total}
                for p, s in sorted(proj_secs.items(), key=lambda x: -x[1])[:8] if s >= 300]

    tool_total = sum(tools.values())
    n_agents = sum(tools[t] for t in AGENT_TOOLS)
    n_web = tools["WebSearch"] + tools["WebFetch"]
    n_shell = sum(tools[t] for t in SHELL_TOOLS)
    n_browser = sum(v for k, v in tools.items()
                    if any(w in k.lower() for w in ("browser", "chrome", "computer")))
    n_prompts = len(U)
    avg_prompt = sum(lengths) / len(lengths) if lengths else 0
    night = sum(hours[22:]) + sum(hours[:5])
    dawn = sum(hours[5:9])
    hour_total = sum(hours) or 1
    weekend_days = sum(1 for d in dates if d.weekday() >= 5)

    # Archetype: each trait is a ratio against the level where it becomes notable.
    tt = tool_total or 1
    scores = {
        "orchestra": n_agents / tt / 0.03,
        "automate": n_shell / tt / 0.40,
        "build": (tools["Edit"] + tools["Write"]) / tt / 0.30,
        "investigate": (tools["Read"] + tools["Grep"] + tools["Glob"]) / tt / 0.35,
        "research": n_web / tt / 0.05,
        "pilot": n_browser / tt / 0.10,
        "night": night / hour_total / 0.25,
        "dawn": dawn / hour_total / 0.25,
        "marathon": best[0] / 3600 / 4,
        "sprint": 1.2 if len(sessions) >= 5 and n_prompts / len(sessions) < 6 else 0,
        "novel": avg_prompt / 400,
        "haiku": min(2.0, 60 / avg_prompt) if avg_prompt else 0,
        "polish": tools["Edit"] / (tools["Write"] + 1) / 6,
    }
    ranked = sorted(((min(v, 2.0), k) for k, v in scores.items() if v >= 1), reverse=True)
    traits = [k for _, k in ranked[:3]] or ["allround"]

    def badge(bid, value, target):
        return {"id": bid, "value": value, "target": target, "on": value >= target}

    badges = [
        badge("streak7", streak, 7), badge("streak30", streak, 30),
        badge("days100", len(active_days), 100), badge("prompts1k", n_prompts, 1000),
        badge("marathon", best[0] // 60, 180), badge("night", 1 if latest else 0, 1),
        badge("weekend", weekend_days, 10), badge("out1m", tok_out, 1_000_000),
        badge("tok1b", tok_total, 1_000_000_000), badge("lines10k", added, 10_000),
        badge("polyglot", len([l for l in lang_lines if l != "?"]), 5),
        badge("fleet", n_agents, 100), badge("tools20", len(tools), 20),
        badge("skills5", len(skills), 5), badge("commits50", commits, 50),
        badge("prs10", len(prs), 10),
    ]

    model_list = sorted(models.items(), key=lambda x: -sum(x[1]))
    cost = None
    if model_cost:
        cost = {
            "total": round(sum(model_cost.values()), 2), "date": PRICES_DATE,
            "byModel": [{"name": model_name(k), "usd": round(v, 2)} for k, v in model_cost.most_common(6)],
            "byType": {"in": round(type_cost[0], 2), "out": round(type_cost[1], 2),
                       "cacheRead": round(type_cost[2], 2), "cacheWrite": round(type_cost[3], 2)},
            "unpriced": sorted(model_name(k) for k in unpriced),
        }

    return {
        "totals": {
            "prompts": n_prompts, "sessions": len(sessions), "activeDays": len(active_days),
            "activeSec": active_total, "responses": len(responses), "toolCalls": tool_total,
            "tokens": {"in": tok_in, "out": tok_out, "cacheRead": tok_cr, "cacheWrite": tok_cw,
                       "total": tok_total},
            "linesAdded": added, "linesRemoved": removed, "filesEdited": len(file_edits),
            "commits": commits, "prs": len(prs), "agents": n_agents, "web": n_web,
            "toolKinds": len(tools), "novels": round(tok_out * 0.75 / 90000, 1),
        },
        "cost": cost,
        "models": [{"name": model_name(mid), "tokens": sum(m), "out": m[1],
                    "share": sum(m) / (tok_total or 1)} for mid, m in model_list[:6]],
        "hours": hours, "dow": dow,
        "days": [[d, day_active[d] // 60, prompt_days[d]] for d in active_days],
        "first": active_days[0], "last": active_days[-1],
        "records": {
            "streak": streak, "streakEnd": streak_end.isoformat(),
            "busiest": {"date": busiest, "sec": day_active[busiest], "prompts": prompt_days[busiest]},
            "marathon": {"sec": best[0], "date": day(best[1])},
            "session": {"sec": longest[0], "date": day(longest[2]),
                        "prompts": session_prompts[longest[1]],
                        "project": session_project.get(longest[1], "")},
            "latest": {"time": latest[1].strftime("%H:%M"), "date": latest[1].strftime("%Y-%m-%d")}
            if latest else None,
            "peakHour": hours.index(max(hours)), "peakDow": dow.index(max(dow)),
            "weekendDays": weekend_days, "avgPrompt": round(avg_prompt),
            "longestPrompt": max(lengths) if lengths else 0,
        },
        "tools": [{"name": tool_label(k), "n": v, "mcp": k.startswith("mcp__")}
                  for k, v in tools.most_common(10)],
        "projects": projects,
        "langs": [{"name": k, "lines": v, "files": len(lang_files[k])}
                  for k, v in lang_lines.most_common(8) if k != "?"],
        "files": top(file_edits, 6),
        "commands": top(commands, 8), "skills": top(skills, 8), "agentTypes": top(agent_types, 5),
        "traits": traits, "badges": badges,
    }


def anonymise(data):
    """Replace project and file names so the page can be shared as a file."""
    for i, p in enumerate(data["projects"]):
        p["name"] = "\x00p%d" % (i + 1)
    for f in data["files"]:
        f["name"] = "\x00f" + (f["name"].rsplit(".", 1)[-1] if "." in f["name"] else "")
    data["records"]["session"]["project"] = ""
    data["commands"], data["skills"], data["agentTypes"] = [], [], []
    n = 0
    for t in data["tools"]:
        if t.get("mcp"):
            n += 1
            t["name"] = "\x00mcp%d" % n
    return data


# ── Demo data ────────────────────────────────────────────────────────────────

def demo_events(now):
    rnd = random.Random(11)
    projects = ["atlas-api", "orchard-web", "kiln", "field-notes", "tidepool"]
    tool_pool = (["Bash"] * 30 + ["Edit"] * 22 + ["Read"] * 20 + ["Write"] * 8 + ["Grep"] * 9
                 + ["Glob"] * 3 + ["Agent"] * 3 + ["WebSearch"] * 2 + ["WebFetch"] * 2 + ["Skill"]
                 + ["mcp__github__create_pull_request", "mcp__browser__navigate", "TodoWrite"])
    files = ["routes.py", "schema.sql", "App.tsx", "index.css", "README.md", "worker.rs",
             "config.yaml", "test_api.py", "Layout.tsx", "main.go", "build.sh"]
    out = {p: [] for p in projects}
    n = 0
    start = dt.datetime(now.year, 1, 1)
    for offset in range((now - start).days + 1):
        d = start + dt.timedelta(days=offset)
        if rnd.random() < (0.7 if d.weekday() >= 5 else 0.2):
            continue
        for _ in range(rnd.choice([1, 1, 2, 3])):
            proj = rnd.choices(projects, [5, 4, 3, 2, 1])[0]
            sid = "demo%d" % n
            hour = rnd.choice([9, 10, 10, 11, 14, 15, 15, 16, 17, 21, 22, 23, 1])
            t = int((d + dt.timedelta(hours=hour, minutes=rnd.randint(0, 59))).timestamp())
            model = rnd.choices(["claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"], [6, 3, 1])[0]
            for _turn in range(rnd.randint(2, 16)):
                n += 1
                cmd = rnd.choice(["/review", "/init", "/compact"]) if rnd.random() < 0.05 else ""
                out[proj].append([1, "u%d" % n, t, sid, 0 if cmd else rnd.randint(15, 520), cmd, 0])
                for _k in range(rnd.randint(1, 10)):
                    n += 1
                    t += rnd.randint(4, 80)
                    tool = rnd.choice(tool_pool)
                    fname = rnd.choice(files)
                    detail = ""
                    if tool in FILE_TOOLS:
                        detail = fname
                    elif tool == "Skill":
                        detail = rnd.choice(["code-review", "frontend-design", "pdf", "docs", "simplify"])
                    elif tool == "Agent":
                        detail = rnd.choice(["Explore", "general-purpose", "Plan"])
                    elif tool == "Bash" and rnd.random() < 0.06:
                        detail = "commit"
                    out[proj].append([0, "a%d" % n, t, sid, model, "m%d" % n, rnd.randint(2, 80),
                                      rnd.randint(90, 2200), rnd.randint(20000, 160000),
                                      rnd.randint(0, 9000), 0, [tool + "\t" + detail]])
                    if tool in ("Edit", "Write"):
                        n += 1
                        out[proj].append([2, "p%d" % n, t, sid, rnd.randint(1, 70), rnd.randint(0, 25), fname])
                    if rnd.random() < 0.004:
                        out[proj].append([3, "https://example.invalid/pr/%d" % n, t])
                t += rnd.randint(20, 500)
    return list(out.items())


# ── Output ───────────────────────────────────────────────────────────────────

def guess_lang():
    for v in (os.environ.get("LC_ALL"), os.environ.get("LANG")):
        if v:
            return "fr" if v.lower().startswith("fr") else "en"
    try:
        loc = locale.getlocale()[0] or ""
    except Exception:
        loc = ""
    return "fr" if loc.lower().startswith("fr") else "en"


def render(data):
    template = (HERE / "template.html").read_text(encoding="utf-8")
    # '<' is escaped so nothing read from a transcript can close the script tag.
    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    blob = blob.replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    return template.replace('"__WRAPPED_DATA__"', blob, 1)


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description="Claude Wrapped: a local recap of your Claude Code usage.")
    ap.add_argument("words", nargs="*", help="period (2026, 2026-11, month, week, 30d, all) and/or language (fr, en)")
    ap.add_argument("--demo", action="store_true", help="use made-up data instead of your transcripts")
    ap.add_argument("--private", action="store_true", help="leave project, file and command names out of the page")
    ap.add_argument("--no-open", action="store_true", help="do not open the page in the browser")
    ap.add_argument("--no-cache", action="store_true", help="re-read every transcript")
    ap.add_argument("--json", action="store_true", help="print the aggregated data instead of writing a page")
    ap.add_argument("--out", help="where to write the page")
    args = ap.parse_args(argv)

    lang, period_arg = None, None
    for w in args.words:
        if w.lower() in ("fr", "en"):
            lang = w.lower()
        elif w.lower() in ("demo", "démo"):
            args.demo = True
        elif w.lower() in ("private", "privé", "prive", "anonyme"):
            args.private = True
        else:
            period_arg = w
    now = dt.datetime.now()
    try:
        period, start, end = resolve_period(period_arg, now)
    except ValueError as err:
        print("ERROR unknown period %r. Use a year (2026), a month (2026-11), "
              "month, week, 30d or all." % str(err))
        return 2
    t0 = start.timestamp() if start else None
    t1 = end.timestamp() if end else None

    if args.demo:
        file_events = demo_events(now)
    else:
        if not PROJECTS_DIR.is_dir():
            print("ERROR no Claude Code transcripts found in %s" % PROJECTS_DIR)
            return 1
        files = load_transcripts(use_cache=not args.no_cache)
        names = project_names(files)
        file_events = [(names[rel.split("/")[0]], rec["ev"]) for rel, rec in files.items()]

    data = aggregate(file_events, t0, t1)
    if data is None:
        print("EMPTY no activity found for this period. Try: all")
        return 3
    if args.private:
        anonymise(data)
    data.update({"v": 1, "lang": lang or guess_lang(), "period": period,
                 "demo": bool(args.demo), "private": bool(args.private),
                 "generated": now.strftime("%Y-%m-%d %H:%M")})
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=1))
        return 0

    slug = (period["kind"] + ("-" + period["value"] if period["value"] else "")) + ("-demo" if args.demo else "")
    out = Path(args.out) if args.out else OUT_DIR / ("wrapped-%s.html" % slug)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render(data), encoding="utf-8")
    t = data["totals"]
    print("OK %s" % out)
    print("prompts=%d sessions=%d active_days=%d active_hours=%.1f tokens=%d"
          % (t["prompts"], t["sessions"], t["activeDays"], t["activeSec"] / 3600, t["tokens"]["total"]))
    if not args.no_open:
        try:
            webbrowser.open(out.resolve().as_uri())
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
