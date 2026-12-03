#!/usr/bin/env python3
"""Word-practice engine: draw a flashcard, show it, then type its examples.

The deck is a beamer PDF with one card per page (one word each). Pages are
numbered in wordlist order, so page N is the N-th word.

Subcommands:
    build            Index the PDF: per page, the headword and its examples.
    next [PAGE|WORD] Draw a card, render it to an image and load its typing text.
                     Use -w WORD when a word collides with a subcommand name.
    list             The words, one per line; each is a valid argument to next.
    list --long      Table: page, word, pronunciation.
    stats            How much of the deck has been drawn.
    cache-path       Print the typing buffer path.
    done SECONDS     Record the finished attempt (called by the launcher).
    help             Show this help.

Overrides:
    WORD_PDF          path to the flashcard PDF
    WORD_STATE_DIR    state directory (deck pointer, history)
    WORD_CACHE_DIR    cache directory (typing buffer, page image)

Standard library only; pdftotext/pdfinfo/pdftoppm come from poppler-utils.
"""

from __future__ import annotations

import json
import os
import random
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

APP = "word-practice"
PROJECT_DIR = Path(__file__).resolve().parent
DATA_DIR = PROJECT_DIR / "data"
INDEX_PATH = DATA_DIR / "words.json"
PDF_PATH = Path(
    os.environ.get("WORD_PDF", PROJECT_DIR / "flashcards" / "20261111flashcard.pdf")
)
STATE_DIR = Path(
    os.environ.get("WORD_STATE_DIR")
    or Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local" / "state")) / APP
)
CACHE_DIR = Path(
    os.environ.get("WORD_CACHE_DIR")
    or Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / APP
)
STATE_PATH = STATE_DIR / "state.json"
SESSION_PATH = STATE_DIR / "session.json"
HISTORY_PATH = STATE_DIR / "history.jsonl"
CACHE_PATH = CACHE_DIR / "typing.txt"
IMAGE_PATH = CACHE_DIR / "card.png"

PREP_MARK = "@@PREP\t"

# Typographic punctuation -> ASCII, so the text can actually be typed.
PUNCT = str.maketrans(
    {
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2013": "-",
        "\u2014": "--",
        "\u2026": "...",
        "\u00a0": " ",
        "\u2002": " ",
        "\u2003": " ",
        "\u2009": " ",
        "\u00ad": "",
        "\u200b": "",
        "\u2212": "-",  # minus sign
    }
)

FOOTER_RE = re.compile(r"^\s*\d+\s*/\s*\d+\s*$")
MEANING_RE = re.compile(r"^\s*Meaning:\s*", re.I)
EXAMPLES_RE = re.compile(r"^\s*Example Sentences:\s*", re.I)
IPA_RE = re.compile(r"^\s*\[[^\]]+\]\s*$")


# --------------------------------------------------------------------------
# PDF -> index
# --------------------------------------------------------------------------

def run(cmd: list[str]) -> str:
    return subprocess.run(
        cmd, check=True, capture_output=True, text=True
    ).stdout


def page_count(pdf: Path) -> int:
    out = run(["pdfinfo", str(pdf)])
    m = re.search(r"^Pages:\s+(\d+)", out, re.M)
    if not m:
        raise SystemExit(f"cannot read page count from {pdf}")
    return int(m.group(1))


def parse_page(text: str, page: int) -> dict:
    """Pull the headword, IPA and example sentences out of one page's text.

    The card layout is: headword, [ipa], "Meaning: ...", "Example Sentences:",
    then bullets. A picture caption or a stray math fragment can sit between
    bullets; it is kept only when the previous sentence is unfinished, which is
    how wrapped bullet lines are recovered.
    """
    lines = [ln.rstrip() for ln in text.replace("\u00a0", " ").splitlines()]
    lines = [ln.strip() for ln in lines]

    word = next((ln for ln in lines if ln), "")
    ipa = ""
    for ln in lines:
        if IPA_RE.match(ln):
            ipa = ln.strip()
            break

    try:
        start = next(i for i, ln in enumerate(lines) if EXAMPLES_RE.match(ln))
    except StopIteration:
        start = len(lines)

    examples: list[str] = []
    current: list[str] = []
    prev = ""

    def flush() -> None:
        if current:
            sentence = re.sub(r"\s+", " ", " ".join(current)).strip()
            if len(sentence) > 8:
                examples.append(sentence.translate(PUNCT))
        current.clear()

    for ln in lines[start + 1:]:
        if not ln or FOOTER_RE.match(ln):
            continue
        if ln.startswith("\u2022") or ln.startswith("*"):
            flush()
            current.append(ln.lstrip("\u2022* ").strip())
        elif current and not re.search(r"[.?!:;\"')\]]$", prev):
            # A wrapped continuation of the sentence above.
            current.append(ln)
        # else: caption, page furniture or a diagram fragment; drop it.
        prev = ln
    flush()

    return {"page": page, "word": word, "ipa": ipa, "examples": examples}


def build_index(force: bool = False) -> dict:
    if INDEX_PATH.exists() and not force:
        return json.loads(INDEX_PATH.read_text(encoding="utf-8"))
    if not PDF_PATH.exists():
        raise SystemExit(
            f"no flashcard PDF at {PDF_PATH}\n"
            "Put the deck in flashcards/ or set WORD_PDF."
        )
    total = page_count(PDF_PATH)
    text = run(["pdftotext", "-layout", str(PDF_PATH), "-"])
    pages = text.split("\f")
    cards = [parse_page(pages[i], i + 1) for i in range(min(total, len(pages)))]
    cards = [c for c in cards if c["word"]]
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    INDEX_PATH.write_text(
        json.dumps({"pdf": str(PDF_PATH), "total": total, "cards": cards},
                   ensure_ascii=False, indent=1),
        encoding="utf-8",
    )
    return {"pdf": str(PDF_PATH), "total": total, "cards": cards}


def load_index() -> dict:
    if not INDEX_PATH.exists():
        print("indexing the deck (first run)...", file=sys.stderr)
        return build_index()
    return json.loads(INDEX_PATH.read_text(encoding="utf-8"))


# --------------------------------------------------------------------------
# deck state
# --------------------------------------------------------------------------

def load_state(cards: list[dict]) -> dict:
    state = {}
    if STATE_PATH.exists():
        try:
            state = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            state = {}
    pages = [c["page"] for c in cards]
    order = state.get("order") or []
    if sorted(order) != sorted(pages):  # deck changed (new PDF/index)
        order = pages[:]
        random.shuffle(order)
        state = {"order": order, "pos": 0}
    state.setdefault("pos", 0)
    return state


def save_state(state: dict) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(state), encoding="utf-8")


def draw(cards: list[dict], target: str | None) -> dict:
    if target:
        if target.isdigit():
            for c in cards:
                if c["page"] == int(target):
                    return c
        low = target.strip().lower()
        for c in cards:
            if c["word"].lower() == low:
                return c
        raise SystemExit(f"no card matches {target!r}")

    state = load_state(cards)
    if state["pos"] >= len(state["order"]):
        random.shuffle(state["order"])
        state["pos"] = 0
    page = state["order"][state["pos"]]
    state["pos"] += 1
    save_state(state)
    return next(c for c in cards if c["page"] == page)


# --------------------------------------------------------------------------
# rendering
# --------------------------------------------------------------------------

def render_image(page: int) -> Path:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    run([
        "pdftoppm", "-png", "-singlefile", "-r", "150",
        "-f", str(page), "-l", str(page), str(PDF_PATH), str(IMAGE_PATH.with_suffix("")),
    ])
    produced = IMAGE_PATH.with_suffix("").with_suffix(".png")
    if produced != IMAGE_PATH and produced.exists():
        produced.replace(IMAGE_PATH)
    return IMAGE_PATH


def ascii_fold(text: str) -> str:
    """Accented letters to ASCII so the line can be typed (façade -> facade)."""
    import unicodedata
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def typing_text(card: dict) -> str:
    return "\n\n".join(ascii_fold(e) for e in card["examples"]) + "\n"


# --------------------------------------------------------------------------
# commands
# --------------------------------------------------------------------------

def cmd_build() -> int:
    index = build_index(force=True)
    print(f"indexed {len(index['cards'])} cards from {index['pdf']}")
    return 0


def cmd_next(target: str | None = None, prep: bool = False) -> int:
    index = load_index()
    cards = index["cards"]
    card = draw(cards, target)

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    CACHE_PATH.write_text(typing_text(card), encoding="utf-8")
    image = render_image(card["page"])
    SESSION_PATH.write_text(
        json.dumps({"page": card["page"], "word": card["word"],
                    "total": index["total"],
                    "example_count": len(card["examples"]),
                    "started": datetime.now().isoformat(timespec="seconds")}),
        encoding="utf-8",
    )

    print(f"{card['word']}  {card['ipa']}")
    print(f"card {card['page']}/{index['total']}  ·  {PDF_PATH.name}")
    if prep:
        print(f"{PREP_MARK}{CACHE_PATH}\t{image}\t{card['word']}\t"
              f"{card['ipa']}\t{card['page']}\t{index['total']}")
    return 0


def print_columns(words: list[str]) -> None:
    """Column-major layout sized to the terminal, like `ls`."""
    import shutil
    width = shutil.get_terminal_size((80, 24)).columns
    gap = 2
    cell = max(len(w) for w in words) + gap
    ncols = max(1, width // cell)
    nrows = -(-len(words) // ncols)
    for r in range(nrows):
        cells = [words[j * nrows + r] for j in range(ncols)
                 if j * nrows + r < len(words)]
        print("".join(c.ljust(cell) for c in cells).rstrip())


def cmd_list(long_form: bool = False) -> int:
    index = load_index()
    if long_form:
        for c in index["cards"]:
            print(f"{c['page']:>3}  {c['word']:<18} {c['ipa']}")
        return 0
    words = [c["word"] for c in index["cards"]]
    # On a terminal, use the width for a compact grid. When piped, keep one
    # word per line so `shuf -n1` and `$(...)` keep working.
    if sys.stdout.isatty():
        print_columns(words)
    else:
        for w in words:
            print(w)
    return 0


def cmd_stats() -> int:
    index = load_index()
    seen = set()
    attempts = 0
    if HISTORY_PATH.exists():
        for line in HISTORY_PATH.read_text(encoding="utf-8").splitlines():
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            seen.add(rec.get("page"))
            attempts += 1
    total = len(index["cards"])
    print(f"cards practised: {len(seen)}/{total}   attempts: {attempts}")
    return 0


def cmd_cache_path() -> int:
    print(CACHE_PATH)
    return 0


def cmd_done(seconds: str) -> int:
    try:
        elapsed = int(seconds)
    except ValueError:
        elapsed = 0
    session = {}
    if SESSION_PATH.exists():
        try:
            session = json.loads(SESSION_PATH.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            session = {}
    if not session:
        return 0
    rec = {
        "ts": datetime.now().isoformat(timespec="seconds"),
        "page": session.get("page"),
        "word": session.get("word"),
        "seconds": elapsed,
    }
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    with HISTORY_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec) + "\n")
    print(f"recorded {rec['word']} ({elapsed}s)")
    return 0


def cmd_help() -> int:
    print(__doc__.strip())
    return 0


def main(argv: list[str]) -> int:
    if not argv or argv[0] in ("-h", "--help", "help"):
        return cmd_help()

    cmd = argv[0]
    if cmd == "build":
        return cmd_build()
    if cmd == "list":
        return cmd_list(long_form=any(a in ("-L", "--long") for a in argv[1:]))
    if cmd == "stats":
        return cmd_stats()
    if cmd in ("cache-path", "paths"):
        return cmd_cache_path()
    if cmd == "done":
        return cmd_done(argv[1] if len(argv) > 1 else "0")
    if cmd in ("next", "-n"):
        args = argv[1:]
        prep = False
        target = None
        i = 0
        while i < len(args):
            a = args[i]
            if a in ("--prep", "-p"):
                prep = True
            elif a in ("-w", "--word"):
                i += 1
                target = args[i] if i < len(args) else None
            elif a == "--":
                i += 1
                if i < len(args):
                    target = args[i]
            else:
                target = a
            i += 1
        return cmd_next(target, prep)

    print(f"unknown command: {cmd}\n", file=sys.stderr)
    return cmd_help() or 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
