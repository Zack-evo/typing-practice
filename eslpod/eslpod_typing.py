#!/usr/bin/env python3
"""ESL Podcast typing-practice engine.

Subcommands:
    build          Extract the story/dialogue from every Learning Guide PDF into JSONL.
    next [FLAG]    Draw an episode (random if FLAG omitted, specific if given).
    help           Show help.

The flag is the 4-digit episode number (e.g. 0019, 0500, 1169).
"""

from __future__ import annotations

import json
import random
import re
import subprocess
import sys
import textwrap
from pathlib import Path

# Paths come from paths.py: databases sit beside the clone, state and caches
# follow the XDG spec, and local_config.py can pin any of them per machine.
import paths

APP = "eslpod-practice"
SRC_ENV = "ESLPOD_SRC"
DATA_DIR = paths.data_dir(APP)
DB_PATH = DATA_DIR / "eslpod_articles.jsonl"
STATE_PATH = paths.ensure(paths.state_dir(APP) / ".eslpod_typing_state.json")
CACHE_PATH = paths.ensure(paths.cache_dir(APP) / "typetest_eslpod.txt")

EP_NUM_RE = re.compile(r"ESLPod_(\d{4})")
START_MARK_RE = re.compile(r"[\[<]start of [A-Za-z]+[\]>]?", re.IGNORECASE)
END_MARK_RE = re.compile(r"[\[<]end of [A-Za-z]+[\]>]?", re.IGNORECASE)
TITLE_RE = re.compile(r"^ESL Podcast\s+[\d,]+\s*[-–—:]\s*(.+)$", re.MULTILINE)
SPEAKER_RE = re.compile(r"^[A-Z][A-Za-z.' -]{0,30}:\s")

# The guides carry an anti-piracy footer that pdftotext inlines into the body.
# On a page without a clean break it lands mid-sentence, so it has to be cut
# out and the two halves rejoined -- deleting the string alone leaves "I took
# the paint" split across a paragraph break.
NOTICE_RE = re.compile(
    r"\s*these materials on another website or distributing them in any way "
    r"is prohibited\.",
    re.IGNORECASE,
)

# The guide's audio index sits above the transcript and leaks in three shapes:
#
#   Slow dialog: 0:40                (own line)
#   Slow dialog 0:50 Explanation 3:00 Fast dialog 13:03   (colons lost, joined)
#   Fast dialog: 13:25 I went to...  (glued to the first line of the story)
#
# Requiring a minute:second time after the label keeps ordinary prose such as
# "longer explanations" (0061) untouched.
INDEX_RE = re.compile(
    r"(?i)\b(?:audio index|slow dialog|fast dialog|explanations?)\s*:?\s*"
    r"\d{1,2}:\d{2}\b[ \t]*"
)

# Some guides close with a byline, either as its own paragraph (0029) or glued
# to the last line of dialogue (0144).
BYLINE_RE = re.compile(
    r"\s*(?:Script|Story|Written)\s+by\s+Dr\.?\s+[A-Z][\w.'-]*(?:\s+[A-Z][\w.'-]*)*\s*$"
)

# Two-character mojibake pairs produced by the PDF font map: an em dash and a
# right single quote. Legitimate accents (fiance, Zàijiàn, naïve, Adiós) are
# left alone -- only these exact sequences are rewritten.
MOJIBAKE = {
    "\u00c4\u00ee": "--",   # em dash
    "\u00c4\u00f4": "'",    # right single quote / apostrophe
}

# Episode 0100 (an interview) ends with a music-credits block that belongs to
# the recording, not to the script. Match it whole, anchored at the end of the
# text, so a stray "visit their website" mid-episode is never touched.
CREDITS_RE = re.compile(
    r"\s*(?:"
    r"Music from this podcast is from the Podshow Podsafe Music Network at "
    r"music\.podsafe\.com\."
    r"(?:\s*Happy Birthday song by Craymo\.)?"
    r"(?:\s*Visit their website https?://\S+\.)?"
    r"|Special thanks to .{1,80}?for hosting this podcast\."
    r")\s*$",
    re.IGNORECASE,
)


# Smart punctuation -> ASCII so it is actually typeable.
PUNCT = str.maketrans(
    {
        "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
        "\u2014": "--", "\u2013": "-", "\u2026": "...",
        "\u00a0": " ", "\u2002": " ", "\u2003": " ", "\u2009": " ",
        "\u201a": "", "\u201e": "",  # stray low quotes
        "\u00ad": "", "\u200b": "",
    }
)

# One screen at 18 pt: ~75 columns x 20 lines, leaving room for tt's status
# line. Measured in wrapped lines, not characters -- see split_long().
WRAP_COLS = 75
MAX_LINES = 20
# Kept for reference/reporting only; split_long() no longer uses it.
MAX_PARAGRAPH_CHARS = WRAP_COLS * MAX_LINES


def pdf_text(pdf: Path) -> str:
    cp = subprocess.run(
        ["pdftotext", "-enc", "UTF-8", "-q", str(pdf), "-"],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if cp.returncode != 0:
        raise RuntimeError(cp.stderr.strip() or f"pdftotext failed: {pdf.name}")
    return cp.stdout


def clean_lines(lines: list[str], drop=()) -> list[str]:
    """Drop page headers/footers and normalize punctuation.

    `drop` carries repeated running headers that the generic rules miss -- for
    example a wrapped title whose second line appears at the top of every page.
    """
    drop = {d.strip() for d in drop if d and d.strip()}
    out: list[str] = []
    for ln in lines:
        s = ln.strip()
        if not s:
            out.append("")
            continue
        if re.fullmatch(r"\d{1,3}", s):
            continue  # page number
        if "copyright" in s.lower() or "Center for Educational Development" in s:
            continue  # footer notice
        if "eslpod.com" in s.lower():
            continue  # URL in header
        if s == "English as a Second Language Podcast":
            continue  # header
        if s in drop:
            continue  # running header that survived the generic rules
        if re.match(r"(?i)^ESL PODCAST\s+[\d,]+", s):
            continue  # running title header, incl. the ALL-CAPS variant
        s = INDEX_RE.sub("", s).strip()
        if not s:
            continue  # line was only an audio-index entry
        for bad, good in MOJIBAKE.items():
            s = s.replace(bad, good)
        out.append(s.translate(PUNCT))
    return out


def reflow(lines: list[str]) -> str:
    """Join wrapped lines into one flowing string."""
    parts: list[str] = []
    for ln in lines:
        ln = ln.strip()
        if not ln:
            continue
        if parts and parts[-1].endswith("-") and ln[:1].islower():
            parts[-1] = parts[-1][:-1] + ln
        else:
            parts.append(ln)
    return " ".join(parts)


def reflow_story(lines: list[str]) -> str:
    """Group into paragraphs: new paragraph at a speaker label or blank line."""
    paragraphs: list[str] = []
    cur: list[str] = []
    for ln in lines:
        s = ln.strip()
        if not s:
            if cur:
                paragraphs.append(reflow(cur))
                cur = []
        elif SPEAKER_RE.match(s):
            if cur:
                paragraphs.append(reflow(cur))
                cur = []
            cur.append(s)
        else:
            cur.append(s)
    if cur:
        paragraphs.append(reflow(cur))
    return "\n\n".join(paragraphs)


def _screen_lines(text: str) -> int:
    """How many 75-column lines this paragraph occupies once tt wraps it."""
    return len(textwrap.wrap(" ".join(text.split()), WRAP_COLS))


def split_long(text: str) -> str:
    """Split over-long paragraphs at sentence boundaries so each fits on screen.

    Measured in wrapped lines rather than characters: a 1500-character
    paragraph can wrap to 21 lines because word wrapping wastes space at the
    right margin, and the cap is a screen, not a byte count.
    """
    out: list[str] = []
    for para in text.split("\n\n"):
        if _screen_lines(para) <= MAX_LINES:
            out.append(para)
            continue
        sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z])", para)
        cur = ""
        for s in sentences:
            candidate = f"{cur} {s}".strip() if cur else s
            if cur and _screen_lines(candidate) > MAX_LINES:
                out.append(cur)
                cur = s
            else:
                cur = candidate
        if cur:
            out.append(cur)
    return "\n\n".join(out)


def strip_notice(text: str) -> str:
    """Cut the anti-piracy footer out of the body and rejoin what it split.

    Three shapes occur, measured across the 803 affected episodes:

      * footer at the very end               -> drop it, nothing to rejoin
      * footer after a finished sentence     -> rejoin as a new paragraph
      * footer mid-sentence                  -> rejoin with a single space

    The second shape covers speaker turns, which is why the check is on the
    text before the footer rather than on a guess about page layout.
    """
    while True:
        m = NOTICE_RE.search(text)
        if not m:
            return text
        before = text[: m.start()].rstrip()
        after = text[m.end() :].lstrip()
        if not after:
            text = before
        elif SPEAKER_RE.match(after) or re.search(r"[.?!\"']$", before):
            text = f"{before}\n\n{after}"
        else:
            text = f"{before} {after}"


def strip_credits(text: str) -> str:
    """Drop the trailing credits block (episode 0100 only).

    Both forms are anchored to the end of the text, so an episode that happens
    to mention a website mid-script keeps it. The loop matters: in 0100 the
    music block sits *after* the thanks line, so removing one exposes the other
    at the end, and a single pass would leave the thanks behind.
    """
    while True:
        stripped = CREDITS_RE.sub("", text).rstrip()
        if stripped == text:
            return text
        text = stripped


def strip_byline(text: str) -> str:
    """Remove a trailing 'Script by Dr. X' byline, alone or glued to the text."""
    return BYLINE_RE.sub("", text).rstrip()


def _continue_title(text: str, match: re.Match, title: str) -> tuple[str, str]:
    """Append a wrapped title's second line, and drop it from the body.

    In some guides the title breaks across two lines in the PDF:

        ESL Podcast 520 - Getting Directions and
        Parking Instructions

        GLOSSARY

    Only the first line matched TITLE_RE, and the second leaked into the body
    as a stray paragraph. A continuation is the next line when it is short and
    followed by a blank line -- which is what distinguishes it from the first
    line of the transcript.

    Returns (title, text, tail) with that line removed from text. `tail` is the
    continuation line, so the caller can also drop it wherever it reappears as a
    running page header.
    """
    rest = text[match.end():].splitlines(keepends=True)
    idx = 0
    while idx < len(rest) and not rest[idx].strip():
        idx += 1
    if idx >= len(rest):
        return title, text, ""
    nxt = rest[idx].strip()
    after = rest[idx + 1].strip() if idx + 1 < len(rest) else ""
    if not (
        nxt
        and len(nxt) < 70
        and after == ""
        and not re.match(r"(?i)^(glossary|script|complete transcript|audio index|www\.)", nxt)
        and not nxt.isupper()
    ):
        return title, text, ""
    remainder = "".join(rest[:idx] + rest[idx + 1:])
    return f"{title} {nxt}".strip(), text[:match.end()] + remainder, nxt


def extract(pdf: Path) -> tuple[str, str] | None:
    """Return (title, story_text), or None if nothing was found."""
    text = pdf_text(pdf)
    title = ""
    tm = TITLE_RE.search(text)
    tail = ""
    if tm:
        title = tm.group(1).strip()
        title, text, tail = _continue_title(text, tm, title)

    # Format B: full learning guide with a COMPLETE TRANSCRIPT section.
    ct = re.search(r"COMPLETE TRANSCRIPT", text)
    if ct:
        sm = START_MARK_RE.search(text, ct.end())
        if sm:
            em = END_MARK_RE.search(text, sm.end())
            if em:
                lines = text[sm.end() : em.start()].splitlines()
                lines = clean_lines(lines, drop=(tail,))
                return title, strip_byline(strip_credits(strip_notice(split_long(reflow_story(lines)))))

    # Format A: early episodes are just "Audio Index: HH:MM" + transcript.
    ai = re.search(r"Audio Index", text)
    if ai:
        nl = text.find("\n", ai.end())
        body = text[nl + 1 :] if nl != -1 else text[ai.end() :]
        lines = clean_lines(body.splitlines(), drop=(tail,))
        return title, strip_byline(strip_credits(strip_notice(split_long(reflow_story(lines)))))

    # Format C: the very earliest episodes are just the story, no header at all.
    lines = clean_lines(text.splitlines(), drop=(tail,))
    return title, strip_byline(strip_credits(strip_notice(split_long(reflow_story(lines)))))


def parse_name(stem: str) -> tuple[str, str]:
    """Return (flag, title-from-filename)."""
    flag = ""
    m = EP_NUM_RE.search(stem)
    if m:
        flag = m.group(1)
    title = re.sub(r"^ESLPod_\d{4}\s*[-–—]?\s*", "", stem).strip()
    return flag, title


def cmd_build() -> int:
    src = paths.source_dir(SRC_ENV, SRC_ENV, "the ESL Podcast Learning Guides")
    pdfs = list(src.glob("*.pdf"))
    # Deduplicate: keep the titled file when both titled and bare copies exist.
    best: dict[str, Path] = {}
    for pdf in pdfs:
        m = EP_NUM_RE.search(pdf.stem)
        if not m:
            continue
        num = m.group(1)
        prev = best.get(num)
        if prev is None or len(pdf.stem) > len(prev.stem):
            best[num] = pdf

    articles: list[dict] = []
    errors: list[str] = []
    for i, num in enumerate(sorted(best), 1):
        pdf = best[num]
        try:
            got = extract(pdf)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{pdf.name}: {exc}")
            continue
        if not got:
            continue
        pdf_title, text = got
        flag, fn_title = parse_name(pdf.stem)
        title = fn_title or pdf_title
        articles.append(
            {"flag": flag, "title": title, "source": pdf.stem, "text": text}
        )
        if i % 100 == 0:
            print(f"  ...{i}/{len(best)}", flush=True)

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with DB_PATH.open("w", encoding="utf-8") as f:
        for a in articles:
            f.write(json.dumps(a, ensure_ascii=False) + "\n")

    STATE_PATH.unlink(missing_ok=True)

    print(f"PDFs found:    {len(pdfs)}")
    print(f"Unique eps:    {len(best)}")
    print(f"Episodes saved: {len(articles)}")
    if errors:
        print(f"Errors: {len(errors)}")
        for e in errors[:20]:
            print(f"  ! {e}")
    print(f"Database: {DB_PATH}")
    return 0


def load_articles() -> list[dict]:
    return [json.loads(ln) for ln in DB_PATH.read_text(encoding="utf-8").splitlines() if ln.strip()]


def load_seen() -> set[str]:
    """Flags already typed, used only for the coverage line.

    The draw itself is pure random and remembers nothing: this ledger exists so
    the episode can say 'practised 12 / 1077'. It never steers the draw.
    """
    if not STATE_PATH.exists():
        return set()
    try:
        raw = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, ValueError):
        return set()
    if isinstance(raw, dict) and isinstance(raw.get("seen"), list):
        return {str(s) for s in raw["seen"]}
    return set()          # old queue format records order, not coverage


def save_seen(seen: set[str]) -> None:
    STATE_PATH.write_text(json.dumps({"seen": sorted(seen)}), encoding="utf-8")


def show(a: dict, remaining: str | None = None) -> None:
    print()
    print(f"ESL Podcast {a.get('flag', '')}")
    if a.get("title"):
        print(a["title"])
    if remaining is not None:
        print(remaining)


def cmd_next(flag: str | None = None) -> int:
    if not DB_PATH.exists():
        print("No database yet. Run: python3 eslpod/eslpod_typing.py build", file=sys.stderr)
        return 1
    articles = load_articles()
    if not articles:
        print("Database is empty.", file=sys.stderr)
        return 1

    if flag is not None:
        matches = [a for a in articles if a.get("flag") == flag]
        if not matches:
            print(f"No episode with flag '{flag}'.", file=sys.stderr)
            return 1
        a = matches[0]
        CACHE_PATH.write_text(a["text"] + "\n", encoding="utf-8")
        show(a)
        return 0

    # Pure random: every draw is independent, so an episode can repeat. Nothing
    # is consumed, so there is no deck and no queue.
    idx = random.randrange(len(articles))
    a = articles[idx]
    seen = load_seen()
    seen.add(str(a.get("flag") or idx))
    save_seen(seen)

    CACHE_PATH.write_text(a["text"] + "\n", encoding="utf-8")
    show(a, f"practised {len(seen)} / {len(articles)}")
    return 0


HELP = """ESL Podcast typing practice.

Usage:
  eslpod-practice [FLAG]   type an episode (random if FLAG is omitted)
  eslpod-practice -h       show this help

The flag is the 4-digit episode number, e.g. 0019 or 1169.
"""


def main() -> int:
    args = sys.argv[1:]
    if not args or args[0] in ("-h", "--help", "help"):
        print(HELP)
        return 0 if args else 2
    cmd = args[0]
    if cmd == "build":
        return cmd_build()
    if cmd == "next":
        return cmd_next(args[1] if len(args) > 1 else None)
    if cmd in ("cache-path", "paths"):
        # The launcher asks for this instead of hardcoding a directory, so a
        # clone in any location works.
        print(CACHE_PATH)
        return 0
    print(HELP)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
