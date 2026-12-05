#!/usr/bin/env python3
"""GRE "Analyze an Issue" typing-practice engine.

Subcommands:
    build            Parse the official ETS Issue Topic Pool PDF into JSONL.
    next [FLAG]      Draw a topic and load its default essay for typing.
    preview KEY      Load another stance of the current topic (1/2/3).
    menu             Print the stance menu for the current topic.
    list             One-line summary of every topic.
    check            Verify every paragraph fits one 18 pt screen.
    report           Write this user's practice report and print its path.
    help             Show help.

Pass -u NAME / --user NAME (or set GRE_USER) to keep a separate history and
practice report per person. Without it the login name is used, so ordinary
single-user runs behave exactly as before.

Each topic carries up to three model essays, keyed by stance:
    for        commits to the statement
    against    commits against it
    balanced   concedes both halves, lands on a qualified position

The flag is the 3-digit topic number (001-159) in ETS pool order.
"""

from __future__ import annotations

import datetime
import json
import os
import random
import re
import shutil
import subprocess
import sys
import textwrap
import unicodedata
from pathlib import Path

# Paths come from paths.py: databases sit beside the clone, state, caches and
# reports follow the XDG spec, and local_config.py can pin any per machine.
import paths

APP = "gre-issue-practice"
DATA_DIR = paths.data_dir(APP)
TOPICS_PATH = DATA_DIR / "gre_issue_pool.jsonl"
ESSAYS_PATH = DATA_DIR / "gre_issue_essays.jsonl"
PDF_PATH = paths.optional_file("GRE_PDF", "GRE_PDF", DATA_DIR / "issue-pool.pdf")
CACHE_PATH = paths.ensure(paths.cache_dir(APP) / "typetest_gre.txt")

# Left padding for the paged view: `less` puts text hard against the window
# edge, which reads cramped. Two columns is enough to look deliberate without
# wasting a narrow pane.
PAD = "  "

# Per-user state lives beside the shared data; the report lives with the GRE
# material so it is easy to find next to the pool itself.
STATE_DIR = paths.ensure_dir(paths.state_dir(APP))
REPORT_ROOT = paths.report_dir(APP)

# The account that owned the history before per-user separation existed. Its
# old state file is adopted on first run so the stance memory is not lost.
OWNER = os.environ.get("USER") or "zack"
CURRENT_USER = os.environ.get("GRE_USER") or OWNER

# Flag 000 is a two-paragraph demonstration. Drawing it skips the statement,
# the instruction, the note and the stance menu: it drops straight into typing.
DEMO_FLAG = "000"

# Demo runs are written to their own report directory, under this name.
DEMO_USER = "demo"

# "demo" is not a debating stance; it exists so the demonstration entry has a
# stance key like every other essay. It is last so it never appears first in a
# menu, and the demo path never shows a menu anyway.
STANCES = ("for", "against", "balanced", "demo")
DEFAULT_STANCE = "balanced"

END_RE = re.compile(r"(position\.|based\.|presented\.)$")

# Smart punctuation -> ASCII so it is actually typeable, matching digest-practice.
PUNCT = str.maketrans({
    "\u2018": "'", "\u2019": "'",
    "\u201c": '"', "\u201d": '"',
    "\u2014": "--", "\u2013": "-", "\u2026": "...",
    "\u00a0": " ", "\u2002": " ", "\u2003": " ", "\u2009": " ",
    "\u00ad": "", "\u200b": "",
})

# --------------------------------------------------------------------------
# per-user paths
# --------------------------------------------------------------------------

def user_slug(user: str) -> str:
    """Filesystem-safe user name; never empty.

    Lowercased on purpose: '-u Zack' and '-u zack' must not become two different
    people with two histories and two reports.
    """
    u = re.sub(r"[^a-z0-9._-]", "_", str(user).strip().lower())[:32].strip("._-")
    if u:
        return u
    fallback = re.sub(r"[^a-z0-9._-]", "_", str(OWNER).strip().lower())[:32].strip("._-")
    return fallback or "default"


def state_path() -> Path:
    return STATE_DIR / f".gre_issue_state.{user_slug(CURRENT_USER)}.json"


def session_path() -> Path:
    return STATE_DIR / f".gre_issue_session.{user_slug(CURRENT_USER)}.json"


def legacy_state_path() -> Path:
    return STATE_DIR / ".gre_issue_state.json"


def legacy_session_path() -> Path:
    return STATE_DIR / ".gre_issue_session.json"


def report_dir() -> Path:
    return REPORT_ROOT / user_slug(CURRENT_USER)


def history_path() -> Path:
    return report_dir() / "history.jsonl"


def report_path() -> Path:
    return report_dir() / "report.md"


def cache_path() -> Path:
    """The essay currently loaded for typing, per user.

    Two people practising at once must not overwrite each other's essay, so the
    typing buffer is namespaced like the deck. The owner keeps the original
    unsuffixed file, so existing habits and the typetest_gre.txt alias still work.
    """
    slug = user_slug(CURRENT_USER)
    if slug == user_slug(OWNER):
        return CACHE_PATH
    return CACHE_PATH.with_name(f"{CACHE_PATH.stem}.{slug}{CACHE_PATH.suffix}")


# At 18 pt the kitty window shows about 75 columns and 20 lines, so a paragraph
# longer than this would scroll off the screen mid-paragraph. 75 x 20 = 1500.
WRAP_COLS = 75
MAX_LINES = 20
MAX_PARAGRAPH_CHARS = WRAP_COLS * MAX_LINES


def sanitize(text: str) -> str:
    """Make text typeable: ASCII punctuation, single spaces, no trailing blanks."""
    text = text.translate(PUNCT)
    text = re.sub(r"[ \t]+", " ", text)
    return "\n\n".join(p.strip() for p in text.split("\n\n") if p.strip())


def paragraph_lines(para: str, cols: int = WRAP_COLS) -> int:
    """Number of screen lines a paragraph occupies when wrapped at `cols`."""
    return len(textwrap.wrap(" ".join(para.split()), width=cols))


# --------------------------------------------------------------------------
# terminal output
# --------------------------------------------------------------------------

def term_width(default: int = 80) -> int:
    """Usable terminal width.

    $COLUMNS comes first because the launcher captures this program's output
    with command substitution and prints it afterwards, so stdout is a pipe by
    the time wrapping happens and the tty size is not available. Falling back
    to shutil covers running the engine directly from a shell.
    """
    for source in (os.environ.get("COLUMNS"), None):
        if source is None:
            try:
                source = shutil.get_terminal_size().columns
            except OSError:
                source = default
        try:
            width = int(source)
        except (TypeError, ValueError):
            continue
        if width > 0:
            return max(20, width)
    return default


def emit(text: str, indent: str = "  ") -> None:
    """Print text wrapped to the terminal, keeping paragraph breaks.

    Kitty does wrap by default, but it breaks at the window edge with no
    indent, so a wrapped instruction reads like a new line of input. Wrapping
    here with a hanging indent makes the shape of the paragraph visible.

    Source strings are rejoined before wrapping: the instruction is stored as
    one 357-character line, and the statement's own line breaks came from the
    ETS PDF layout rather than from any meaning.

    GRE_RAW=1 prints the stored text untouched, for scripts that parse output.
    """
    if os.environ.get("GRE_RAW"):
        print(text)
        return
    width = term_width()
    for block in re.split(r"\n\s*\n", text.strip()):
        paragraph = " ".join(block.split())
        if not paragraph:
            continue
        print(textwrap.fill(paragraph, width=width,
                            initial_indent=indent, subsequent_indent=indent))


# --------------------------------------------------------------------------
# building the topic pool
# --------------------------------------------------------------------------

def parse_topics(text: str) -> list[tuple[str, str]]:
    """Return (statement, instruction) pairs from the pool PDF text."""
    text = text.replace("\f", "\n")
    lines = [ln.strip() for ln in text.splitlines()]

    keep: list[str] = []
    for ln in lines:
        if not ln:
            keep.append("")
            continue
        if re.fullmatch(r"\d{1,3}", ln):
            continue  # page number
        if "ets.org" in ln.lower():
            continue  # URL
        if "copyright" in ln.lower():
            break  # footer: drop it and everything after
        keep.append(ln)

    start = 0
    for i, ln in enumerate(keep):
        if ln.endswith("actual test."):
            start = i + 1
            break
    body = keep[start:]

    topics: list[tuple[str, str]] = []
    i, n = 0, len(body)
    while i < n:
        while i < n and not body[i]:
            i += 1
        if i >= n:
            break
        stmt: list[str] = []
        while i < n and body[i] and not body[i].startswith("Write a response"):
            stmt.append(body[i])
            i += 1
        while i < n and not body[i]:
            i += 1
        if i >= n:
            break
        instr: list[str] = []
        while i < n and body[i]:
            instr.append(body[i])
            if END_RE.search(body[i]):
                i += 1
                break
            i += 1
        topics.append((" ".join(stmt).strip(), " ".join(instr).strip()))
    return topics


def classify(instruction: str) -> str:
    if "agree or disagree with the statement" in instruction:
        return "statement"
    if "agree or disagree with the recommendation" in instruction:
        return "recommendation"
    if "claim and the reason" in instruction:
        return "claim-reason"
    if "agree or disagree with the claim." in instruction:
        return "claim"
    if "which view more closely aligns" in instruction:
        return "views"
    if "views on the policy" in instruction:
        return "policy"
    return "other"


def pdf_text(pdf: Path) -> str:
    cp = subprocess.run(
        ["pdftotext", "-enc", "UTF-8", "-q", str(pdf), "-"],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if cp.returncode != 0:
        raise RuntimeError(cp.stderr.strip() or f"pdftotext failed: {pdf.name}")
    return cp.stdout


def cmd_build() -> int:
    topics = parse_topics(pdf_text(PDF_PATH))
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with TOPICS_PATH.open("w", encoding="utf-8") as f:
        for i, (stmt, instr) in enumerate(topics, 1):
            f.write(json.dumps({
                "flag": f"{i:03d}",
                "statement": stmt,
                "instruction": instr,
                "type": classify(instr),
            }, ensure_ascii=False) + "\n")
    state_path().unlink(missing_ok=True)
    if user_slug(CURRENT_USER) == user_slug(OWNER):
        legacy_state_path().unlink(missing_ok=True)
    print(f"Topics parsed: {len(topics)}")
    print(f"Database: {TOPICS_PATH}")
    return 0


def load_topics() -> list[dict]:
    if not TOPICS_PATH.exists():
        return []
    return [json.loads(ln) for ln in TOPICS_PATH.read_text(encoding="utf-8").splitlines() if ln.strip()]


# Parsing the essay file costs ~2.5 s (478 records, 1.5 MB), and is_demo() is
# called once per essay, so an uncached loader turned every draw into a
# three-second wait. Cache on (path, mtime, size) so it is parsed once per run
# and still notices edits.
_ESSAYS_CACHE: tuple | None = None


def load_essays() -> dict[str, dict[str, dict]]:
    """Return {flag: {stance: entry}}. Lines without a stance are 'balanced'."""
    global _ESSAYS_CACHE
    try:
        st = ESSAYS_PATH.stat()
        key = (str(ESSAYS_PATH), st.st_mtime_ns, st.st_size)
    except OSError:
        key = None
    if key is not None and _ESSAYS_CACHE and _ESSAYS_CACHE[0] == key:
        return _ESSAYS_CACHE[1]
    if not ESSAYS_PATH.exists():
        return {}
    out: dict[str, dict[str, dict]] = {}
    for ln in ESSAYS_PATH.read_text(encoding="utf-8").splitlines():
        if not ln.strip():
            continue
        e = json.loads(ln)
        stance = e.get("stance") or DEFAULT_STANCE
        out.setdefault(e["flag"], {})[stance] = e
    if key is not None:
        _ESSAYS_CACHE = (key, out)
    return out


def ordered_stances(by_stance: dict[str, dict]) -> list[str]:
    return [s for s in STANCES if s in by_stance]


def is_demo(flag: str | None) -> bool:
    """True for the demonstration entry and anything else marked type 'demo'."""
    if not flag:
        return False
    if flag == DEMO_FLAG:
        return True
    e = load_essays().get(flag) or {}
    return any(v.get("type") == "demo" for v in e.values())


# --------------------------------------------------------------------------
# session: which topic is loaded, and which stance is in the cache
# --------------------------------------------------------------------------

def write_session(flag: str, avail: list[str], loaded: str) -> None:
    session_path().write_text(json.dumps({
        "flag": flag, "available": avail, "loaded": loaded,
    }), encoding="utf-8")


def read_session() -> dict | None:
    p = session_path()
    if not p.exists() and user_slug(CURRENT_USER) == user_slug(OWNER):
        p = legacy_session_path()
    if not p.exists():
        return None
    try:
        s = json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, ValueError):
        return None
    if not isinstance(s, dict) or "flag" not in s:
        return None
    return s


def load_state() -> dict:
    """Stance memory for this user: which pole Enter should load next.

    Draws are pure random and consume nothing, so there is no queue any more.
    Older files still carry a 'queue' key; it is ignored here and dropped the
    next time the state is written.
    """
    p = state_path()
    if not p.exists() and user_slug(CURRENT_USER) == user_slug(OWNER) and legacy_state_path().exists():
        p = legacy_state_path()
    if not p.exists():
        return {"last_default": "against"}
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, ValueError):
        return {"last_default": "against"}
    if not isinstance(raw, dict):          # legacy: bare queue, nothing to keep
        return {"last_default": "against"}
    return {"last_default": raw.get("last_default", "against")}


def save_state(state: dict) -> None:
    state_path().write_text(
        json.dumps({"last_default": state.get("last_default", "against")}),
        encoding="utf-8")


def pick_default(avail: list[str], state: dict) -> str:
    """Alternate for/against so hitting Enter does not always give one pole."""
    if "for" in avail and "against" in avail:
        nxt = "for" if state.get("last_default") == "against" else "against"
        state["last_default"] = nxt
        return nxt
    return avail[0]


def show(e: dict, stance: str, remaining: str | None = None) -> None:
    print()
    head = f"GRE Issue #{e['flag']}  [{e.get('type', '')}]  ({stance})"
    if len(head) <= term_width():
        print(head)
    else:
        # A narrow pane cannot hold the topic number and type tag on one line.
        print(f"GRE Issue #{e['flag']}  ({stance})")
        if e.get("type"):
            print(f"  [{e['type']}]")
    print()
    emit(e["statement"])
    print()
    emit(e["instruction"])
    if e.get("note"):
        print()
        emit(f"Note ({stance}): {e['note']}")
    if remaining is not None:
        print()
        print(remaining)


# --------------------------------------------------------------------------
# practice history and per-user report
# --------------------------------------------------------------------------

def read_history() -> list[dict]:
    """Every recorded event for this user, oldest first. Skips bad lines."""
    p = history_path()
    if not p.exists():
        return []
    out: list[dict] = []
    for ln in p.read_text(encoding="utf-8").splitlines():
        ln = ln.strip()
        if not ln:
            continue
        try:
            e = json.loads(ln)
        except (json.JSONDecodeError, ValueError):
            continue
        if isinstance(e, dict):
            out.append(e)
    return out


def log_event(event: str, flag: str, stance: str = "", type_: str = "",
              seconds: float | None = None, words: int | None = None,
              wpm: float | None = None) -> None:
    """Append one practice event. This is the only durable record of what a user
    actually practised, so it is written immediately rather than at exit.

    `seconds` is the wall time spent typing, recorded on the 'typed' event.
    """
    report_dir().mkdir(parents=True, exist_ok=True)
    rec = {
        "ts": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "user": user_slug(CURRENT_USER),
        "event": event,
        "flag": flag,
        "stance": stance,
        "type": type_,
    }
    if seconds is not None:
        rec["seconds"] = round(float(seconds), 1)
    if words is not None:
        rec["words"] = int(words)
    if wpm is not None:
        rec["wpm"] = round(float(wpm), 1)
    with history_path().open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")


def practice_sessions() -> list[dict]:
    """Fold the event stream into one record per draw.

    A preview changes the stance of the session in progress, so the record ends
    up describing the essay the user actually typed rather than the default.
    A 'typed' event attaches the wall time spent typing to that same session.
    """
    sessions: list[dict] = []
    for e in read_history():
        kind = e.get("event")
        if kind == "draw":
            sessions.append({
                "ts": e.get("ts", ""),
                "flag": e.get("flag", ""),
                "stance": e.get("stance", ""),
                "type": e.get("type", ""),
                "seconds": None,
            })
        elif kind == "preview" and sessions and sessions[-1]["flag"] == e.get("flag"):
            sessions[-1]["stance"] = e.get("stance") or sessions[-1]["stance"]
            if e.get("type"):
                sessions[-1]["type"] = e["type"]
        elif kind == "typed" and sessions and sessions[-1]["flag"] == e.get("flag"):
            secs = e.get("seconds")
            if isinstance(secs, (int, float)):
                # Several timed attempts on one draw accumulate.
                prior = sessions[-1].get("seconds") or 0
                sessions[-1]["seconds"] = round(prior + float(secs), 1)
    return sessions


def fmt_duration(seconds: float | None) -> str:
    """Seconds -> '1m 07s' / '43s', or '-' when nothing was timed."""
    if not isinstance(seconds, (int, float)) or seconds <= 0:
        return "-"
    total = int(round(seconds))
    if total < 60:
        return f"{total}s"
    return f"{total // 60}m {total % 60:02d}s"


def cmd_timed(seconds: str, words: str = "0") -> int:
    """Record one typing attempt against the loaded session.

    Called by the shell wrapper right after the typing program exits. `tt` draws
    its own end-of-test report on screen, and that report overflows the terminal
    once the mistake list is long, so the wrapper suppresses it (-noreport) and
    this writes the detailed record here instead.

    The terminal only sees a short line; the full detail goes to
    <report>/sessions/<timestamp>-<flag>-<stance>.txt.
    """
    s = read_session()
    if not s:
        return 0            # nothing loaded: nothing to attribute the time to
    try:
        secs = float(seconds)
    except (TypeError, ValueError):
        print(f"timed needs a number of seconds, got {seconds!r}", file=sys.stderr)
        return 2
    try:
        n_words = max(0, int(words))
    except (TypeError, ValueError):
        n_words = 0
    if secs <= 0:
        return 0            # an instant exit is not an attempt worth recording

    flag = s["flag"]
    stance = s.get("loaded", "") or ""
    wpm = (n_words / (secs / 60.0)) if (secs > 0 and n_words) else 0.0

    log_event("typed", flag, stance, "", seconds=secs, words=n_words, wpm=wpm)

    # Detailed per-attempt record. This is where the information tt would have
    # printed lives now, so nothing is lost by suppressing its screen report.
    try:
        det_dir = report_dir() / "sessions"
        det_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.datetime.now().astimezone().strftime("%Y%m%d-%H%M%S")
        detail = det_dir / f"{stamp}-{flag}-{stance or 'x'}.txt"
        lines = [
            f"date      {datetime.datetime.now().astimezone().isoformat(timespec='seconds')}",
            f"user      {user_slug(CURRENT_USER)}",
            f"topic     {flag}" + ("  (demo)" if is_demo(flag) else ""),
            f"stance    {stance or '-'}",
            f"type      {(load_essays().get(flag, {}).get(stance) or {}).get('type', '-')}",
            f"elapsed   {fmt_duration(secs)}  ({secs:.1f}s)",
            f"words     {n_words}",
            f"wpm       {wpm:.0f}",
            "",
            "wpm is words in the loaded text divided by wall time. Accuracy and the",
            "per-word mistake list are not captured: tt only exposes them by drawing",
            "them on screen, and that report overflows narrow terminals.",
        ]
        detail.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except OSError:
        pass

    try:
        build_report()
    except OSError:
        pass

    # Short terminal summary: no mistake list, one line.
    bits = [f"{flag}" + (" demo" if is_demo(flag) else "")]
    if stance:
        bits.append(stance)
    bits.append(fmt_duration(secs))
    if n_words:
        bits.append(f"{n_words} words")
        bits.append(f"{wpm:.0f} wpm")
    print("Typing: " + "  ·  ".join(bits))
    return 0


def build_report() -> Path:
    """Rewrite report.md for this user from the recorded events."""
    import textwrap as _tw

    all_sessions = practice_sessions()
    # The demonstration has its own user and its own directory, but keep the
    # filter for the case where an old log has demo rows mixed in.
    demo_runs = [x for x in all_sessions if is_demo(x["flag"])]
    sessions = [x for x in all_sessions if not is_demo(x["flag"])]

    topics = load_topics()
    total = len(topics) or len([f for f in load_essays() if not is_demo(f)])
    seen = {x["flag"] for x in sessions if x["flag"]}
    remaining = [t["flag"] for t in topics if t.get("flag") not in seen]

    stance_counts: dict[str, int] = {}
    for x in sessions:
        key = x["stance"] or "unknown"
        stance_counts[key] = stance_counts.get(key, 0) + 1

    days = sorted({x["ts"][:10] for x in all_sessions if x["ts"]})
    # Every attempt counts as typing time, demo included: it is real time spent.
    timed = [x["seconds"] for x in all_sessions if isinstance(x.get("seconds"), (int, float))]
    total_seconds = round(sum(timed), 1) if timed else 0.0
    avg_seconds = (total_seconds / len(timed)) if timed else 0.0
    wpms = [x["wpm"] for x in all_sessions if isinstance(x.get("wpm"), (int, float)) and x["wpm"]]
    avg_wpm = (sum(wpms) / len(wpms)) if wpms else 0.0
    coverage = (len(seen) / total * 100) if total else 0.0
    user = user_slug(CURRENT_USER)
    now = datetime.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M")

    L: list[str] = []
    L.append(f"# GRE Issue typing practice - {user}")
    L.append("")
    L.append(f"Generated {now}  ")
    L.append(f"Pool {total} topics  ")
    L.append(f"Report {report_path()}")
    L.append("")
    L.append("## Totals")
    L.append("")
    L.append(f"- sessions: {len(sessions)}")
    if demo_runs:
        L.append(f"- demo runs: {len(demo_runs)}  (flag {DEMO_FLAG})")
    L.append(f"- distinct topics: {len(seen)} of {total}  ({coverage:.1f}% coverage)")
    L.append(f"- days practised: {len(days)}")
    if total_seconds:
        L.append(f"- time typing: {fmt_duration(total_seconds)}  "
                 f"(average {fmt_duration(avg_seconds)} over {len(timed)} timed attempt"
                 f"{'' if len(timed) == 1 else 's'})")
    if avg_wpm:
        L.append(f"- average speed: {avg_wpm:.0f} wpm")
    if stance_counts:
        split = ", ".join(f"{k} {v}" for k, v in sorted(stance_counts.items()))
        L.append(f"- stances typed: {split}")
    L.append("")

    L.append("## Recent sessions")
    L.append("")
    if all_sessions:
        L.append("| when | topic | stance | type | time | wpm |")
        L.append("| --- | --- | --- | --- | --- | --- |")
        for x in reversed(all_sessions[-12:]):
            mark = " (demo)" if is_demo(x["flag"]) else ""
            sp = x.get("wpm")
            L.append(f"| {x['ts'].replace('T', ' ')} | {x['flag']}{mark} | "
                     f"{x['stance'] or '-'} | {x['type'] or '-'} | "
                     f"{fmt_duration(x.get('seconds'))} | "
                     f"{f'{sp:.0f}' if isinstance(sp, (int, float)) and sp else '-'} |")
    else:
        L.append("No sessions recorded yet. Draw a topic with `gre-issue-practice`, "
                 "or try the demo: `gre-issue-practice 000`.")
    L.append("")

    L.append(f"## Not yet practised ({len(remaining)})")
    L.append("")
    if remaining:
        L.append("```")
        L.extend(_tw.wrap(" ".join(remaining), width=72))
        L.append("```")
    else:
        L.append("Every topic in the pool has been drawn at least once.")
    L.append("")

    L.append("## Detail files")
    L.append("")
    L.append(f"One file per timed attempt in `{report_dir() / 'sessions'}/`, holding the "
             "topic, stance, elapsed time, word count and wpm.")
    L.append("")

    L.append("## What this measures")
    L.append("")
    L.append("Each row is one topic drawn, the stance that was loaded, and the wall time ")
    L.append("spent typing it. wpm is the word count of the loaded text divided by that ")
    L.append("time. Accuracy and the per-word mistake list are not recorded: `tt` only ")
    L.append("exposes them by drawing them on screen, and that report overflows narrow ")
    L.append("terminals, so it is suppressed in favour of this file.")
    L.append("")

    report_dir().mkdir(parents=True, exist_ok=True)
    out = report_path()
    out.write_text("\n".join(L), encoding="utf-8")
    return out


def cmd_report() -> int:
    p = build_report()
    sessions = practice_sessions()
    seen = {x["flag"] for x in sessions if not is_demo(x["flag"])}
    total = len(load_topics()) or len([f for f in load_essays() if not is_demo(f)])
    print(f"user   : {user_slug(CURRENT_USER)}")
    print(f"report : {p}")
    print(f"history: {history_path()}")
    timed = [x["seconds"] for x in sessions if isinstance(x.get("seconds"), (int, float))]
    total_seconds = sum(timed) if timed else 0
    print(f"sessions: {len(sessions)}   topics: {len(seen)}/{total}")
    if total_seconds:
        print(f"time    : {fmt_duration(total_seconds)} typed over {len(timed)} attempt"
              f"{'' if len(timed) == 1 else 's'}")
    return 0


PREP_MARK = "@@PREP\t"


def _emit_prep(flag: str) -> None:
    """Last line of a draw: the typing buffer, then the kind.

    The shell wrapper strips this line and acts on it, which saves spawning a
    second python just to ask two questions.
    """
    kind = "demo" if is_demo(flag) else "practice"
    # The effective user is included because a demo draw switches to the "demo"
    # account, and the wrapper's follow-up call must read THAT session.
    print(f"{PREP_MARK}{cache_path()}\t{kind}\t{user_slug(CURRENT_USER)}")


def cmd_next(flag: str | None = None, with_menu: bool = False,
             with_prep: bool = False) -> int:
    essays = load_essays()
    if not essays:
        print("No essays yet. Add them to gre_issue_essays.jsonl.", file=sys.stderr)
        return 1

    state = load_state()
    remaining = None

    if flag is not None:
        if flag not in essays:
            print(f"No essay for flag '{flag}'. Run 'gre-issue-practice -l' to list flags.",
                  file=sys.stderr)
            return 1
    else:
        real = [k for k in essays if not is_demo(k)]
        # Pure random: every draw is independent, so any topic can come up again
        # straight away. Nothing is consumed, so there is no deck to exhaust and
        # no queue to persist.
        flag = random.choice(real)
        seen = {e.get("flag") for e in read_history()
                if e.get("event") == "draw" and not is_demo(e.get("flag"))}
        seen.add(flag)
        remaining = f"practised {len(seen)} / {len(real)}"

    by_stance = essays[flag]
    avail = ordered_stances(by_stance)
    default = pick_default(avail, state)

    # The demonstration bypasses everything except loading the text: no statement,
    # no instruction, no note, no stance menu. It also leaves the deck and the
    # practice report untouched, so a demo run never counts as real coverage.
    if is_demo(flag):
        # A demo run is always recorded under the user "demo", whoever ran it, so
        # the demo never mixes with a person's practice history.
        global CURRENT_USER
        CURRENT_USER = DEMO_USER
        cache_path().write_text(sanitize(by_stance[default]["essay"]) + "\n", encoding="utf-8")
        write_session(flag, avail, default)
        # The demo is practice too: it is logged and it shows up in the report,
        # so you can see the whole flow end to end. It is tagged 'demo' and kept
        # out of the pool-coverage figures, which only count real topics.
        log_event("draw", flag, default, "demo")
        try:
            build_report()
        except OSError:
            pass
        if with_prep:
            _emit_prep(flag)
        return 0

    save_state(state)
    cache_path().write_text(sanitize(by_stance[default]["essay"]) + "\n", encoding="utf-8")
    write_session(flag, avail, default)

    # Print first, bookkeep second: the report rewrite costs ~150 ms and the user
    # should not stare at a blank screen waiting for it.
    show(by_stance[default], default, remaining)
    if with_menu:
        _print_menu(avail, default)

    log_event("draw", flag, default, by_stance[default].get("type", ""))
    try:
        build_report()
    except OSError:
        pass          # a read-only report dir must not stop the typing session
    if with_prep:
        _emit_prep(flag)
    return 0


def _print_menu(avail: list[str], loaded: str) -> None:
    parts = [f"[{i}] {st}" for i, st in enumerate(avail, 1)]
    line = ("Which essay?  " + "   ".join(parts) +
            f"   Enter: start typing   (loaded: {loaded})")
    width = term_width()
    if len(line) <= width:
        print(line)
        return
    # The menu is deliberately one line, but it is 88 characters wide with three
    # stances and wraps mid-word at the edge of a narrow pane. Break it at the
    # separators it already has instead, so the choices stay aligned.
    choices = "   " + "   ".join(parts)
    hint = f"   Enter: start typing   (loaded: {loaded})"
    print("Which essay?")
    if len(choices) <= width:
        print(choices)
    else:
        # Three stances will not fit side by side in a very narrow pane.
        for part in parts:
            print(f"  {part}")
    # Very narrow panes cannot fit the hint even alone; shorten it there.
    if len(hint) <= width:
        print(hint)
    else:
        print(f"   Enter  (loaded: {loaded})")


def cmd_menu() -> int:
    """Print the stance menu for the loaded topic."""
    s = read_session()
    if not s:
        return 1
    _print_menu(s.get("available") or [], s.get("loaded", ""))
    return 0


def cmd_preview(key: str) -> int:
    """Load stance `key` (1-based index into the session's available list)."""
    s = read_session()
    if not s:
        print("No topic loaded. Run: gre-issue-practice", file=sys.stderr)
        return 1
    avail = s.get("available") or []
    try:
        idx = int(key) - 1
    except ValueError:
        print(f"Unknown choice '{key}'.", file=sys.stderr)
        return 1
    if not 0 <= idx < len(avail):
        print(f"Unknown choice '{key}'.", file=sys.stderr)
        return 1

    stance = avail[idx]
    essays = load_essays()
    e = essays.get(s["flag"], {}).get(stance)
    if not e:
        print(f"No {stance} essay for flag {s['flag']}.", file=sys.stderr)
        return 1

    cache_path().write_text(sanitize(e["essay"]) + "\n", encoding="utf-8")

    # Record the stance now loaded for this topic; practice_sessions() folds it
    # into the draw that opened the session.
    log_event("preview", s["flag"], stance, e.get("type", ""))
    try:
        build_report()
    except OSError:
        pass
    write_session(s["flag"], avail, stance)
    print(f"--- {stance} ---")
    if e.get("note"):
        # The note is one long line in the database; wrap it here or the
        # terminal wraps it at the edge mid-word, the same defect the pager
        # had. It sits directly above the paged essay, so it carries the same
        # left padding to line up with it.
        # Budget: the launcher wraps the paged essay to COLUMNS - 2, so the
        # note uses the same figure or it would run wider than the text under
        # it by a few columns.
        width = max(10, term_width() - 2 - len(PAD))
        for line in wrap_line(" ".join(f"Note: {e['note']}".split()), width):
            print(PAD + line)
    print()
    return 0


def cmd_list() -> int:
    topics = load_topics()
    if not topics:
        print("No topics. Run: python3 gre-issue/gre_issue_practice.py build", file=sys.stderr)
        return 1
    essays = load_essays()
    marks = {"for": "F", "against": "A", "balanced": "B", "demo": "D"}
    if is_demo(DEMO_FLAG):
        print(f"{DEMO_FLAG} [{'demo':14}] D    Typing demonstration - two short paragraphs, no menu")
    for t in topics:
        have = ordered_stances(essays.get(t["flag"], {}))
        tag = "".join(marks[s] for s in have) or "-"
        print(f"{t['flag']} [{t['type']:14}] {tag:3}  {t['statement']}")
    return 0


def cmd_check() -> int:
    """Verify every paragraph fits one screen at the enlarged typing font."""
    essays = load_essays()
    if not essays:
        print("No essays to check.", file=sys.stderr)
        return 1
    over: list[tuple[str, int]] = []
    dirty: list[str] = []
    worst = ("", 0)
    paragraphs = 0
    count = 0
    for flag in sorted(essays):
        for stance, e in essays[flag].items():
            count += 1
            if sanitize(e["essay"]) != e["essay"].strip():
                dirty.append(f"{flag}/{stance}")
            for para in e["essay"].split("\n\n"):
                if not para.strip():
                    continue
                paragraphs += 1
                n = paragraph_lines(para)
                if n > worst[1]:
                    worst = (f"{flag}/{stance}", n)
                if n > MAX_LINES:
                    over.append((f"{flag}/{stance}", n))
    print(f"topics: {len(essays)}   essays: {count}   paragraphs: {paragraphs}")
    print(f"limit: {MAX_LINES} lines x {WRAP_COLS} cols at 18 pt")
    print(f"longest paragraph: {worst[1]} lines ({worst[0]})")
    print(f"over the limit  : {len(over)}" + (f"  -> {over}" if over else ""))
    print(f"needs sanitizing: {len(dirty)}" + (f"  -> {dirty}" if dirty else ""))
    return 0 if not over and not dirty else 1


def cmd_stats() -> int:
    """How many topics have which stances."""
    essays = load_essays()
    both = sum(1 for f in essays if {"for", "against"} <= set(essays[f]))
    only_bal = sum(1 for f in essays if set(essays[f]) == {"balanced"})
    total = sum(len(v) for f, v in essays.items() if not is_demo(f))
    n_topics = sum(1 for f in essays if not is_demo(f))
    print(f"topics: {n_topics}   essays: {total}")
    print(f"for+against ready: {both}")
    print(f"balanced only    : {only_bal}")
    return 0


HELP = """GRE "Analyze an Issue" typing practice.

Usage:
  gre-issue-practice [FLAG]   draw a topic (random if FLAG omitted)
  gre-issue-practice -l       list all topics (F=for A=against B=balanced)
  gre-issue-practice -c       check every paragraph fits one 18 pt screen
  gre-issue-practice -s       show how many topics have for/against pairs
  gre-issue-practice -r       rebuild this user's practice report
  gre-issue-practice 000      the demo: two sentences, straight into typing
  gre-issue-practice -h       show this help

  -u NAME / --user NAME       practise as NAME

Each user gets a separate history and a separate practice report. Without -u
the login name is used, so a single-user run behaves as it always did.

Reports live under the report directory, in a folder per user:
  <reports>/<user>/
      report.md      summary: coverage, stance mix, what is left
      history.jsonl  one line per draw and per stance preview

The flag is the 3-digit topic number (001-159) from the official ETS pool.

After the topic is shown you get a menu:

  1  preview the FOR essay        (commits to the statement)
  2  preview the AGAINST essay    (commits against it)
  3  preview the BALANCED essay   (concedes both, lands qualified)

Previewing writes that essay to the typing cache, so you can look at one,
then the other, then press Enter. Enter at any point starts typing whatever
is currently loaded. Only the stances that exist for this topic are offered.
"""


def take_user_flag(args: list[str]) -> list[str]:
    """Pull -u/--user out of argv so it can appear anywhere on the line.

    Handles '-u bob', '--user bob' and '--user=bob'. Sets CURRENT_USER.
    """
    global CURRENT_USER
    rest: list[str] = []
    i = 0
    while i < len(args):
        a = args[i]
        if a in ("-u", "--user"):
            if i + 1 >= len(args):
                print("-u/--user needs a name.", file=sys.stderr)
                raise SystemExit(2)
            CURRENT_USER = args[i + 1]
            i += 2
            continue
        if a.startswith("--user="):
            CURRENT_USER = a.split("=", 1)[1]
            i += 1
            continue
        rest.append(a)
        i += 1
    return rest


# --------------------------------------------------------------------------
# wrapping for the pager
# --------------------------------------------------------------------------

def char_width(ch: str) -> int:
    """Terminal columns one character occupies.

    CJK glyphs are double width; textwrap counts them as one, so a mixed line
    would overflow by one column per wide character.
    """
    if unicodedata.combining(ch):
        return 0
    return 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1


def display_width(text: str) -> int:
    return sum(char_width(ch) for ch in text)


def wrap_line(text: str, width: int) -> list[str]:
    """Break one paragraph at word boundaries to fit `width` columns.

    The essay is handed to the pager already wrapped because `bat` wraps at
    character level by default. That turns "availability" into "availab" /
    "ility" at the window edge, which is unreadable. A single token wider than
    the line (a URL, say) is the one case that still has to be split.
    """
    words = text.split()
    if not words:
        return []
    lines: list[str] = []
    current: list[str] = []
    used = 0
    for word in words:
        w = display_width(word)
        if current and used + 1 + w > width:
            lines.append(" ".join(current))
            current, used = [word], w
        else:
            used += (1 + w) if current else w
            current.append(word)
    if current:
        lines.append(" ".join(current))

    out: list[str] = []
    for line in lines:
        if display_width(line) <= width:
            out.append(line)
            continue
        buf: list[str] = []
        used = 0
        for ch in line:
            cw = char_width(ch)
            if buf and used + cw > width:
                out.append("".join(buf))
                buf, used = [], 0
            buf.append(ch)
            used += cw
        if buf:
            out.append("".join(buf))
    return out


def cmd_wrap(width: int | None = None) -> int:
    """Print the loaded essay wrapped, so the pager never breaks a word.

    Reads the typing buffer rather than the database: what you read is exactly
    what you are about to type.

    Lines are indented by PAD on the left. `less` starts text hard against the
    window edge, which looks cramped on a wide pane; the width passed in is the
    full budget, so the text is wrapped to width - PAD and the padding fits
    inside it rather than pushing the right margin off the screen.
    """
    p = cache_path()
    if not p.exists():
        print("Nothing loaded yet. Draw a topic first.", file=sys.stderr)
        return 1
    if not width or width < 10:
        width = term_width()
    inner = max(10, width - len(PAD))
    text = p.read_text(encoding="utf-8")
    for i, block in enumerate(re.split(r"\n\s*\n", text.strip("\n"))):
        if i:
            print()
        for line in wrap_line(" ".join(block.split()), inner):
            print(PAD + line)
    return 0


def main() -> int:
    args = take_user_flag(sys.argv[1:])
    if not args or args[0] in ("-h", "--help", "help"):
        print(HELP)
        return 0 if args else 2
    cmd = args[0]
    if cmd == "build":
        return cmd_build()
    if cmd in ("-l", "--list", "list"):
        return cmd_list()
    if cmd in ("-c", "--check", "check"):
        return cmd_check()
    if cmd in ("-s", "--stats", "stats"):
        return cmd_stats()
    if cmd in ("-r", "--report", "report"):
        return cmd_report()
    # Internal: let the shell wrapper learn where this user's typing buffer is,
    # so the per-user path logic lives in exactly one place.
    if cmd in ("-C", "--cache-path", "cache-path"):
        print(cache_path())
        return 0
    # Internal: one call returning everything the shell wrapper needs before
    # typing (typing-buffer path, then whether this is the demo). Saves spawning
    # python three separate times on the path the user waits on.
    if cmd in ("-P", "--prep", "prep"):
        flag = (read_session() or {}).get("flag", "")
        print(cache_path())
        print("demo" if is_demo(flag) else "practice")
        return 0
    # Internal: let the shell wrapper know whether a flag is the demo, so it can
    # skip the stance menu and drop straight into typing.
    if cmd in ("-t", "--timed", "timed"):
        return cmd_timed(args[1] if len(args) > 1 else "0",
                         args[2] if len(args) > 2 else "0")
    if cmd in ("-k", "--kind", "kind"):
        target = args[1] if len(args) > 1 else (read_session() or {}).get("flag", "")
        print("demo" if is_demo(target) else "practice")
        return 0
    if cmd == "next":
        rest_next = [a for a in args[1:] if a not in ("--menu", "-m", "--prep")]
        return cmd_next(rest_next[0] if rest_next else None,
                        with_menu=("--menu" in args or "-m" in args),
                        with_prep=("--prep" in args))
    if cmd == "menu":
        return cmd_menu()
    if cmd == "wrap":
        try:
            width = int(args[1]) if len(args) > 1 else None
        except ValueError:
            width = None
        return cmd_wrap(width)
    if cmd in ("cache-path", "paths"):
        # The launcher asks for this instead of hardcoding a directory.
        print(cache_path())
        return 0
    if cmd == "preview":
        if len(args) < 2:
            print("preview needs a choice (1/2/3).", file=sys.stderr)
            return 1
        return cmd_preview(args[1])
    # A bare 3-digit flag is a topic number, not a subcommand: 'gre-issue-practice 042'.
    if re.fullmatch(r"\d{1,3}", cmd):
        return cmd_next(cmd.zfill(3))
    print(HELP)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
