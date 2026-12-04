#!/usr/bin/env python3
"""Word-practice engine: draw a flashcard, show it, then type its examples.

Vocabulary, following the usual flashcard terms (Anki uses the same three):

    collection  the folder of decks, flashcards/ by default
    deck        one PDF in it, card01, card02, ...
    card        one page of a deck, i.e. one word

A deck is a beamer PDF with one card per page, pages in wordlist order, so
page N of a deck is its N-th word.

Subcommands:
    next [--prep]    Draw a card, render it to an image, load its typing text.
    decks            The deck names in the collection; each is a valid -c.
    words            Every word, one per line; each is a valid -w.
    table            Table: page, word, pronunciation.
    stats            How much of each deck has been drawn.
    build            Re-index one deck, or every deck with no -c.
    cache-path       Print the typing buffer path.
    done SECONDS     Record the finished attempt (called by the launcher).
    help             Show this help.

Choosing a deck and a card:
    -c DECK          use this deck; without -c a deck is picked at random
    -w WORD          draw that word; without -c it is searched in every deck

Overrides:
    WORD_DECK_DIR     the collection directory (default: flashcards/)
    WORD_STATE_DIR    state directory (deck pointers, history)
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
INDEX_DIR = DATA_DIR / "index"
# The collection: every *.pdf in this directory is one deck. Deck order is the
# sorted filename order, so card01, card02, ... come out in the order written.
DECK_DIR = Path(os.environ.get("WORD_DECK_DIR", PROJECT_DIR / "flashcards"))
# Before the collection existed the state and history belonged to this deck,
# which was then the only one. Old records carry no deck name, so they are read
# back as belonging to it rather than being silently dropped from the stats.
LEGACY_DECK = "card02"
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
# collection: the decks in flashcards/
# --------------------------------------------------------------------------

def deck_names() -> list[str]:
    """Every deck in the collection, in filename order."""
    if not DECK_DIR.is_dir():
        raise SystemExit(
            f"no flashcard collection at {DECK_DIR}\n"
            "Put the deck PDFs there or set WORD_DECK_DIR."
        )
    names = sorted(p.stem for p in DECK_DIR.glob("*.pdf"))
    if not names:
        raise SystemExit(
            f"the collection at {DECK_DIR} has no decks\n"
            "A deck is a PDF with one card per page, e.g. card01.pdf."
        )
    return names


def deck_pdf(deck: str) -> Path:
    return DECK_DIR / f"{deck}.pdf"


def check_deck(deck: str) -> str:
    names = deck_names()
    if deck not in names:
        raise SystemExit(
            f"no deck {deck!r} in {DECK_DIR}\n"
            "Available: " + ", ".join(names)
        )
    return deck


def index_path(deck: str) -> Path:
    return INDEX_DIR / f"{deck}.json"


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


def build_index(deck: str, force: bool = False) -> dict:
    out = index_path(deck)
    if out.exists() and not force:
        return json.loads(out.read_text(encoding="utf-8"))
    pdf = deck_pdf(deck)
    if not pdf.exists():
        raise SystemExit(f"no deck PDF at {pdf}")
    total = page_count(pdf)
    text = run(["pdftotext", "-layout", str(pdf), "-"])
    pages = text.split("\f")
    cards = [parse_page(pages[i], i + 1) for i in range(min(total, len(pages)))]
    cards = [c for c in cards if c["word"]]
    INDEX_DIR.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps({"deck": deck, "pdf": str(pdf), "total": total, "cards": cards},
                   ensure_ascii=False, indent=1),
        encoding="utf-8",
    )
    return {"deck": deck, "pdf": str(pdf), "total": total, "cards": cards}


def load_index(deck: str) -> dict:
    if not index_path(deck).exists():
        print(f"indexing {deck} (first run)...", file=sys.stderr)
        return build_index(deck)
    return json.loads(index_path(deck).read_text(encoding="utf-8"))


# --------------------------------------------------------------------------
# deck state: one shuffled order and position per deck
# --------------------------------------------------------------------------

def load_state() -> dict:
    """Every deck's pointer, as {"decks": {deck: {"order": [...], "pos": n}}}.

    Each deck walks its own shuffled order, so switching decks resumes each one
    where it was left; no card of a deck repeats until that deck is exhausted.
    The pre-collection file was a bare {order, pos} for the only deck there was,
    so it is adopted into that deck's slot instead of being thrown away.
    """
    if not STATE_PATH.exists():
        return {"decks": {}}
    try:
        raw = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {"decks": {}}
    if "decks" in raw and isinstance(raw["decks"], dict):
        return raw
    if "order" in raw:                       # legacy single-deck file
        return {"decks": {LEGACY_DECK: {"order": raw.get("order", []),
                                        "pos": raw.get("pos", 0)}}}
    return {"decks": {}}


def save_state(state: dict) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(state), encoding="utf-8")


def deck_pointer(state: dict, deck: str, cards: list[dict]) -> dict:
    """This deck's pointer, reshuffled when the deck itself changed."""
    pages = [c["page"] for c in cards]
    ptr = state["decks"].get(deck) or {}
    if sorted(ptr.get("order") or []) != sorted(pages):
        order = pages[:]
        random.shuffle(order)
        ptr = {"order": order, "pos": 0}
        state["decks"][deck] = ptr
    ptr.setdefault("pos", 0)
    return ptr


def draw(deck: str, cards: list[dict], target: str | None) -> dict:
    if target:
        low = target.strip().lower()
        for c in cards:
            if c["word"].lower() == low:
                return c
        if target.isdigit():
            for c in cards:
                if c["page"] == int(target):
                    return c
        raise SystemExit(f"no card {target!r} in deck {deck}")

    state = load_state()
    ptr = deck_pointer(state, deck, cards)
    if ptr["pos"] >= len(ptr["order"]):
        random.shuffle(ptr["order"])
        ptr["pos"] = 0
    page = ptr["order"][ptr["pos"]]
    ptr["pos"] += 1
    save_state(state)
    return next(c for c in cards if c["page"] == page)


# --------------------------------------------------------------------------
# rendering
# --------------------------------------------------------------------------

def render_image(deck: str, page: int) -> Path:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    run([
        "pdftoppm", "-png", "-singlefile", "-r", "150",
        "-f", str(page), "-l", str(page), str(deck_pdf(deck)), str(IMAGE_PATH.with_suffix("")),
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

def cmd_build(deck: str | None = None) -> int:
    names = [check_deck(deck)] if deck else deck_names()
    for name in names:
        index = build_index(name, force=True)
        print(f"indexed {len(index['cards'])} cards from {name} ({deck_pdf(name).name})")
    return 0


def cmd_next(deck: str | None = None, target: str | None = None,
             prep: bool = False) -> int:
    """Draw one card.

    With no -c a deck is picked at random from the collection and then a card
    is drawn from that deck. With no -w the card comes from the deck's own
    shuffled pointer, so nothing repeats until that deck is exhausted.
    """
    if deck:
        name = check_deck(deck)
        index = load_index(name)
        cards = index["cards"]
        if target and not any(c["word"].lower() == target.strip().lower()
                              or (target.isdigit() and c["page"] == int(target))
                              for c in cards):
            raise SystemExit(
                f"no card {target!r} in {name}\n"
                f"See the deck's words with: word-practice -c {name} -wl")
    else:
        names = deck_names()
        if target:
            # Search the whole collection; a word in two decks is ambiguous.
            hits = [(n, c) for n in names for c in load_index(n)["cards"]
                    if c["word"].lower() == target.strip().lower()
                    or (target.isdigit() and c["page"] == int(target))]
            if not hits:
                raise SystemExit(f"no card {target!r} in any deck")
            found = {n for n, _ in hits}
            if len(found) > 1:
                raise SystemExit(
                    f"{target!r} is in several decks: " + ", ".join(sorted(found)) +
                    "\nPick one with -c, e.g. word-practice -c " + sorted(found)[0] +
                    f" -w {target}")
            name = found.pop()
        else:
            name = random.choice(names)
        index = load_index(name)
        cards = index["cards"]

    card = draw(name, cards, target)

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    CACHE_PATH.write_text(typing_text(card), encoding="utf-8")
    image = render_image(name, card["page"])
    SESSION_PATH.write_text(
        json.dumps({"deck": name, "page": card["page"], "word": card["word"],
                    "total": index["total"],
                    "example_count": len(card["examples"]),
                    "started": datetime.now().isoformat(timespec="seconds")}),
        encoding="utf-8",
    )

    print(f"{card['word']}  {card['ipa']}")
    print(f"card {card['page']}/{index['total']}  ·  {name}")
    if prep:
        print(f"{PREP_MARK}{CACHE_PATH}\t{image}\t{card['word']}\t"
              f"{card['ipa']}\t{card['page']}\t{index['total']}\t{name}")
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


def cmd_decks() -> int:
    """The collection's members: one deck name per line, piped or not."""
    for name in deck_names():
        print(name)
    return 0


def cmd_words(deck: str | None = None) -> int:
    """Words of one deck, or of every deck under a heading."""
    names = [check_deck(deck)] if deck else deck_names()
    grouped = len(names) > 1
    for n in names:
        if grouped:
            print(f"# {n}")
        words = [c["word"] for c in load_index(n)["cards"]]
        # On a terminal, use the width for a compact grid. When piped, keep
        # one word per line so `shuf -n1` and `$(...)` keep working.
        if sys.stdout.isatty() and not grouped:
            print_columns(words)
        else:
            for w in words:
                print(w)
        if grouped:
            print()
    return 0


def cmd_table(deck: str | None = None) -> int:
    names = [check_deck(deck)] if deck else deck_names()
    grouped = len(names) > 1
    for n in names:
        if grouped:
            print(f"# {n}")
        for c in load_index(n)["cards"]:
            print(f"{c['page']:>3}  {c['word']:<18} {c['ipa']}")
        if grouped:
            print()
    return 0


def read_history() -> list[dict]:
    """History records; older ones predate decks and belong to LEGACY_DECK."""
    if not HISTORY_PATH.exists():
        return []
    out = []
    for line in HISTORY_PATH.read_text(encoding="utf-8").splitlines():
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        rec.setdefault("deck", LEGACY_DECK)
        out.append(rec)
    return out


def cmd_stats(deck: str | None = None) -> int:
    records = read_history()
    names = [check_deck(deck)] if deck else deck_names()
    rows = []
    for n in names:
        total = len(load_index(n)["cards"])
        mine = [r for r in records if r.get("deck") == n]
        seen = {r.get("page") for r in mine}
        rows.append((n, len(seen), total, len(mine)))
    if len(rows) == 1:
        n, seen, total, attempts = rows[0]
        print(f"cards practised: {seen}/{total}   attempts: {attempts}")
    else:
        for n, seen, total, attempts in rows:
            print(f"{n:<12} {seen:>4}/{total:<4} attempts: {attempts}")
        seen = sum(r[1] for r in rows)
        print(f"{'total':<12} {seen:>4}/{sum(r[2] for r in rows):<4} attempts: {sum(r[3] for r in rows)}")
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
        "deck": session.get("deck", LEGACY_DECK),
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
    """Parse the flags once, then dispatch.

    -c DECK picks a deck; -w WORD picks a card. Both may appear anywhere, so
    `-c card02 -wl`, `-wl -c card02` and `-c card02 words` are the same thing.
    """
    if not argv:
        return cmd_next()
    if argv[0] in ("-h", "--help", "help"):
        return cmd_help()

    deck = None
    target = None
    prep = False
    want_words = False
    want_list = False
    want_table = False
    sub = None
    positional: list[str] = []

    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("-c", "--cards", "--deck"):
            i += 1
            deck = argv[i] if i < len(argv) else None
        elif a in ("-w", "--word"):
            i += 1
            target = argv[i] if i < len(argv) else None
        elif a in ("-wl", "--words"):
            want_words = True
        elif a in ("-l", "--list"):
            # -l alone lists the collection's decks; -l with -c means that
            # deck's words, which is what -wl spells out unambiguously.
            want_list = True
        elif a in ("-s", "--stats"):
            sub = "stats"
        elif a in ("-L", "--long"):
            want_table = True
        elif a in ("--prep", "-p"):
            prep = True
        elif a == "--":
            i += 1
            if i < len(argv):
                target = argv[i]
        elif a.startswith("-") and a != "-":
            positional.append(a)
        else:
            positional.append(a)
        i += 1

    # A bare word or page number is still accepted, as an alias for -w.
    commands = {"build", "index", "stats", "s", "decks", "next", "n",
                "cache-path", "paths", "done", "help", "words", "table", "list"}
    for p in positional:
        if p in commands and sub is None:
            sub = p
        elif target is None:
            target = p

    if sub in ("build", "index"):
        return cmd_build(deck)
    if sub in ("stats", "s"):
        return cmd_stats(deck)
    if sub == "decks":
        return cmd_decks()
    if sub == "words":
        return cmd_words(deck)
    if sub == "list":
        return cmd_words(deck) if deck else cmd_decks()
    if sub == "table":
        return cmd_table(deck)
    if sub in ("cache-path", "paths"):
        return cmd_cache_path()
    if sub == "done":
        return cmd_done(target or "0")
    if sub == "help":
        return cmd_help()

    # No subcommand: the flags decide.
    if want_table:
        return cmd_table(deck)
    if want_words:
        return cmd_words(deck)
    if want_list:
        return cmd_words(deck) if deck else cmd_decks()
    return cmd_next(deck, target, prep)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
