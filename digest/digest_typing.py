#!/usr/bin/env python3
"""English Digest typing-practice engine.

Subcommands:
    build   Extract the "2 The article" reading from every PDF and write the
            JSONL database (run once, and again when you add new months).
    next    Draw the next article from the prebuilt JSONL, write it to the
            typing cache, and print the full title. No PDF work happens here.

Paths are hardcoded below; edit them if you move things.
"""

from __future__ import annotations

import json
import os
import random
import re
import subprocess
import sys
import unicodedata
from html import unescape
from pathlib import Path
from statistics import median

# Paths come from paths.py: databases sit beside the clone, state and caches
# follow the XDG spec, and local_config.py can pin any of them per machine.
import paths

APP = "digest-practice"
SRC_ENV = "DIGEST_SRC"
DATA_DIR = paths.data_dir(APP)
DB_PATH = DATA_DIR / "english_digest_articles.jsonl"
STATE_PATH = paths.ensure(paths.state_dir(APP) / ".digest_typing_state.json")
CACHE_PATH = paths.ensure(paths.cache_dir(APP) / "typetest.txt")

# Left padding for the paged view: `less` puts text hard against the window
# edge, which reads cramped. Two columns is enough to look deliberate without
# wasting a narrow pane.
PAD = "  "

# --- regexes tuned to the study-guide layout ---------------------------------

ARTICLE_START_RE = re.compile(r"^\s*2\s+The article\b\s*$")
SECTION_END_RE = re.compile(
    r"^\s*(3|4|5|6|7|8|9)\s+(Featured|Word list|Phrases|Grammar|Listening|Comprehension|Speaking)\b"
)
CREDITS_RE = re.compile(r"^\s*Credits and sources\b")
KEY_POINT_RE = re.compile(r"^\s*The key point\b")
PAGE_NUM_RE = re.compile(r"^\s*\d{1,2}\s*$")
FIGURE_RE = re.compile(r"^\s*Figure\s+\d+\s*:")

# Smart punctuation -> ASCII so it is actually typeable.
PUNCT = str.maketrans(
    {
        "\u2018": "'",  # left single quote
        "\u2019": "'",  # right single quote / apostrophe
        "\u201c": '"',  # left double quote
        "\u201d": '"',  # right double quote
        "\u2014": "--",  # em dash
        "\u2013": "-",  # en dash
        "\u2026": "...",  # ellipsis
        "\u00a0": " ",  # no-break space
        "\u2002": " ",  # en space
        "\u2003": " ",  # em space
        "\u2009": " ",  # thin space
        "\u00ad": "",  # soft hyphen
        "\u200b": "",  # zero-width space
    }
)


LINE_RE = re.compile(
    r'<line\b[^>]*?yMin="([\d.]+)"[^>]*?yMax="([\d.]+)"[^>]*?>(.*?)</line>', re.S
)
WORD_RE = re.compile(
    r'<word\b[^>]*?xMin="([\d.]+)"[^>]*?xMax="([\d.]+)"[^>]*?>(.*?)</word>', re.S
)


def pdf_bbox_lines(pdf: Path) -> list[tuple[int, float, str]]:
    """Return (page_index, y_min, text) for every text line, in reading order."""
    cp = subprocess.run(
        ["pdftotext", "-enc", "UTF-8", "-bbox-layout", "-q", str(pdf), "-"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if cp.returncode != 0:
        raise RuntimeError(cp.stderr.strip() or f"pdftotext failed: {pdf.name}")

    lines: list[tuple[int, float, str]] = []
    for page_idx, chunk in enumerate(re.split(r"<page\b", cp.stdout)[1:]):
        for line_m in LINE_RE.finditer(chunk):
            ymin = float(line_m.group(1))
            parts: list[str] = []
            prev_xmax: float | None = None
            for wm in WORD_RE.finditer(line_m.group(3)):
                xmin = float(wm.group(1))
                xmax = float(wm.group(2))
                text = unescape(wm.group(3))
                # Adjacent glyphs (apostrophes, periods) have ~0pt gap; a real
                # word space is several points wide.
                if prev_xmax is not None and xmin - prev_xmax > 1.0:
                    parts.append(" ")
                parts.append(text)
                prev_xmax = xmax
            lines.append((page_idx, ymin, "".join(parts)))
    return lines


def reflow(lines: list[str]) -> str:
    """Join wrapped lines into one flowing string, rejoining hyphenated splits."""
    parts: list[str] = []
    for ln in lines:
        ln = ln.strip()
        if not ln:
            continue
        if parts and parts[-1].endswith("-") and ln[:1].islower():
            # mid-word split across a line break: "repro-" + "duce"
            parts[-1] = parts[-1][:-1] + ln
        else:
            parts.append(ln)
    return " ".join(parts)


def first_sentence_of(text: str) -> str:
    """The first sentence of the article (for the title preview)."""
    m = re.search(r"[.!?](?:\s|$)", text)
    if m:
        return text[: m.end()].rstrip()
    return text[:200].rstrip()


# Longest paragraph (in chars) that still fits on one screen at the enlarged
# typing font. ~75 chars/line x 20 lines at 18 pt, leaving room for tt's status
# line.
MAX_PARAGRAPH_CHARS = 1500


# Contraction suffixes (and a few common contractions) that must stay joined
# to the apostrophe: "it's", "don't", "you're", "o'clock", "'tis", etc.
CONTRACTION_WORDS = {
    "re", "ve", "ll", "d", "m", "s", "t",
    "clock", "tis", "twas", "cause", "em", "nuff", "round", "til",
}


def fix_apostrophes(text: str) -> str:
    """Repair apostrophe spacing introduced by PDF glyph boxes."""
    # 1) remove stray space before a contraction suffix: "Griffin' s" -> "Griffin's"
    text = re.sub(r"' (re|ve|ll|d|m|s|t)\b", r"'\1", text, flags=re.IGNORECASE)
    # 2) collapse a duplicated suffix left by pdftotext glyph boxes:
    #    "Taiwan' ss" -> "Taiwan's", "aren' tt" -> "aren't", "we' rere" -> "we're"
    text = re.sub(
        r"(\w+')\s+(ss|tt|dd|mm|rere|veve|llll)\b",
        lambda m: m.group(1) + m.group(2)[: len(m.group(2)) // 2],
        text,
        flags=re.IGNORECASE,
    )
    # 3) insert missing space after a possessive/closing apostrophe:
    #    "patients'suffering" -> "patients' suffering"
    def repl(m: re.Match) -> str:
        rest = m.group(2)
        return m.group(1) + ("" if rest.lower() in CONTRACTION_WORDS else " ") + rest
    text = re.sub(r"(\w')([A-Za-z]+)", repl, text)
    return text


def split_long(text: str) -> str:
    """Split any over-long paragraph at sentence boundaries so each fits on screen."""
    out: list[str] = []
    for para in text.split("\n\n"):
        if len(para) <= MAX_PARAGRAPH_CHARS:
            out.append(para)
            continue
        sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z])", para)
        cur = ""
        for s in sentences:
            if cur and len(cur) + 1 + len(s) > MAX_PARAGRAPH_CHARS:
                out.append(cur)
                cur = s
            else:
                cur = f"{cur} {s}".strip() if cur else s
        if cur:
            out.append(cur)
    return "\n\n".join(out)


# Context-specific corrections for whisper transcription errors.
CORRECTIONS = [
    ("Infused, he visits", "Confused, he visits"),
    ("They're suffering often unnoticed", "Their suffering often unnoticed"),
    ("patterns of abuse of behavior", "patterns of abusive behavior"),
    ("Abuse of behavior is often inconsistent", "Abusive behavior is often inconsistent"),
    ("all-eat-shape cutlet", "oval-shaped cutlet"),
    (
        "Continuously in all weather conditions, they use",
        "Operating continuously in all weather conditions, they use",
    ),
    (
        "The humble snail may appear simple, but its mouth tells a different story. They possess",
        "The humble snail may appear simple, but its mouth tells a different story. It possesses",
    ),
    ("Project Project", "Project"),
    ("k' nuh", "k-nuh"),
    (
        "per unit. warranty each, starter filter packs. Includes three units, two-year",
        "per unit. Includes three units, two-year warranty each, starter filter packs.",
    ),
]


def fix_quotes(text: str) -> str:
    """Repair spaces around double quotation marks lost by PDF glyph boxes."""
    def fix_para(para: str) -> str:
        out: list[str] = []
        is_open = True
        for i, ch in enumerate(para):
            if ch == '"':
                if is_open:
                    if out and out[-1] not in " \t(":
                        out.append(" ")
                    out.append(ch)
                    is_open = False
                else:
                    out.append(ch)
                    nxt = para[i + 1] if i + 1 < len(para) else ""
                    if nxt and (nxt.isalnum() or nxt == "("):
                        out.append(" ")
                    is_open = True
            else:
                out.append(ch)
        return "".join(out)

    return "\n\n".join(fix_para(p) for p in text.split("\n\n"))


def polish(text: str) -> str:
    """Apply word-level corrections and quote-spacing repairs."""
    for old, new in CORRECTIONS:
        text = text.replace(old, new)
    return fix_quotes(text)


def detect_breaks(kept: list[tuple[int, float, str]]) -> list[bool]:
    """True where a new paragraph starts (bigger-than-normal vertical gap)."""
    gaps = [
        kept[i][1] - kept[i - 1][1]
        for i in range(1, len(kept))
        if kept[i][0] == kept[i - 1][0] and kept[i][1] > kept[i - 1][1]
    ]
    if not gaps:
        return [False] * len(kept)
    threshold = median(gaps) * 1.3

    breaks = [False] * len(kept)
    for i in range(1, len(kept)):
        p0, y0, _ = kept[i - 1]
        p1, y1, _ = kept[i]
        if p0 != p1:
            continue  # page boundary: text continues, no break
        if y1 - y0 > threshold:
            breaks[i] = True
    return breaks


def join_paragraphs(kept: list[tuple[int, float, str]]) -> str:
    """Reflow each paragraph and join with blank lines (tt's paragraph delimiter)."""
    breaks = detect_breaks(kept)
    paragraphs: list[str] = []
    cur: list[str] = []
    for i, (_, _, s) in enumerate(kept):
        if breaks[i] and cur:
            paragraphs.append(reflow(cur))
            cur = []
        cur.append(s)
    if cur:
        paragraphs.append(reflow(cur))
    return "\n\n".join(paragraphs)


def extract_article(pdf: Path) -> tuple[str, str] | None:
    """Return (title, text) for the article in a PDF, or None if it has none."""
    lines = pdf_bbox_lines(pdf)

    start = None
    for i, (_, _, t) in enumerate(lines):
        if ARTICLE_START_RE.match(t):
            start = i
            break
    if start is None:
        return None
    start_page = lines[start][0]

    article: list[tuple[int, float, str]] = []
    for i in range(start + 1, len(lines)):
        page, ymin, t = lines[i]
        s = t.strip()
        if SECTION_END_RE.match(s) or CREDITS_RE.match(s) or KEY_POINT_RE.match(s):
            break
        if page > start_page and ymin < 60:
            # running header (article title + "English Digest") at the top of
            # later pages; drop it regardless of how its text is split.
            continue
        article.append((page, ymin, s))

    # Strip layout artifacts: page headers, page numbers, figure captions.
    kept: list[tuple[int, float, str]] = []
    i, n = 0, len(article)
    while i < n:
        page, ymin, s = article[i]
        if s.startswith("English Digest"):
            # page-header marker; drop it and the running-title line(s) above it
            while kept and kept[-1][0] == page:
                kept.pop()
            i += 1
            continue
        if "English Digest" in s:
            # one-line page header (title + "English Digest" on the same line)
            i += 1
            continue
        if PAGE_NUM_RE.match(s):
            i += 1
            continue
        if FIGURE_RE.match(s):
            # skip the caption block up to the next section heading
            i += 1
            while i < n and article[i][2] and not SECTION_END_RE.match(article[i][2]):
                i += 1
            continue
        kept.append((page, ymin, s))
        i += 1

    if not kept:
        return None

    text = polish(split_long(fix_apostrophes(join_paragraphs(kept).translate(PUNCT))))
    title = first_sentence_of(text)
    return title, text


MONTH_RE = re.compile(r"(\d{4})年(\d{2})月號")
UNIT_RE = re.compile(r"Unit\s*(\d+(?:-\d+)?)")


def parse_filename(stem: str) -> tuple[str, str, str]:
    month = unit = ""
    m = MONTH_RE.search(stem)
    if m:
        month = f"{m.group(1)}-{m.group(2)}"
    u = UNIT_RE.search(stem)
    if u:
        unit = u.group(1)
    cn = re.sub(r"^\d{4}年\d{2}月號\s+Unit\s+\d+(?:-\d+)?\s*", "", stem)
    cn = re.sub(r"^M(?=[\u4e00-\u9fff])", "", cn)  # stray "M" rename artifact
    return month, unit, cn.strip()


def make_flag(stem: str) -> str:
    """Short unique flag from the filename: YYMM + 'u'+unit, or YYMM + unit+part."""
    yy = mm = ""
    m = MONTH_RE.search(stem)
    if m:
        yy, mm = m.group(1)[2:], m.group(2)
    u = UNIT_RE.search(stem)
    if u:
        part = u.group(1)
        if "-" in part:
            unit, sub = part.split("-", 1)
            return f"{yy}{mm}{unit.zfill(2)}{sub}"
        return f"{yy}{mm}u{part.zfill(2)}"
    return f"{yy}{mm}"


def cmd_build() -> int:
    src = paths.source_dir(SRC_ENV, SRC_ENV, "the English Digest PDFs")
    pdfs = sorted(src.glob("*.pdf"))
    articles: list[dict] = []
    skipped: list[str] = []
    errors: list[str] = []

    for pdf in pdfs:
        try:
            got = extract_article(pdf)
        except Exception as exc:  # noqa: BLE001 - report and continue
            errors.append(f"{pdf.name}: {exc}")
            continue
        if got is None:
            skipped.append(pdf.name)
            continue
        title, text = got
        month, unit, cn = parse_filename(pdf.stem)
        articles.append(
            {
                "month": month,
                "unit": unit,
                "flag": make_flag(pdf.stem),
                "source": pdf.stem,
                "cn_title": cn,
                "title": title,
                "text": text,
            }
        )

    articles.sort(key=lambda a: a["source"])
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with DB_PATH.open("w", encoding="utf-8") as f:
        for a in articles:
            f.write(json.dumps(a, ensure_ascii=False) + "\n")

    # a fresh DB resets the coverage ledger
    STATE_PATH.unlink(missing_ok=True)

    print(f"PDFs found:      {len(pdfs)}")
    print(f"Articles saved:  {len(articles)}")
    print(f"Skipped (no '2 The article'): {len(skipped)}")
    for s in skipped:
        print(f"  - {s}")
    if errors:
        print(f"Errors: {len(errors)}")
        for e in errors:
            print(f"  ! {e}")
    print(f"Database: {DB_PATH}")
    return 0


def load_articles() -> list[dict]:
    return [json.loads(ln) for ln in DB_PATH.read_text(encoding="utf-8").splitlines() if ln.strip()]


def load_seen() -> set[str]:
    """Flags already typed, used only for the coverage line.

    The draw itself is pure random and remembers nothing: this ledger exists so
    the article can say 'practised 12 / 134'. It never steers the draw.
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


def show_article(a: dict, remaining: str | None = None) -> None:
    print()
    print(f"{a.get('month', '')} · Unit {a.get('unit', '')}".strip(" ·"))
    if a.get("flag"):
        print(f"flag: {a['flag']}")
    if a.get("cn_title"):
        print(a["cn_title"])
    if a.get("title"):
        print(a["title"])
    if remaining is not None:
        print(remaining)


def cmd_next(flag: str | None = None) -> int:
    if not DB_PATH.exists():
        print("No database yet. Run: python3 digest/digest_typing.py build", file=sys.stderr)
        return 1
    articles = load_articles()
    if not articles:
        print("Database is empty.", file=sys.stderr)
        return 1

    if flag is not None:
        matches = [a for a in articles if a.get("flag") == flag]
        if not matches:
            print(f"No article with flag '{flag}'. Run 'digest-practice -l' to list flags.", file=sys.stderr)
            return 1
        a = matches[0]
        CACHE_PATH.write_text(a["text"] + "\n", encoding="utf-8")
        show_article(a)
        return 0

    # Pure random: every draw is independent, so an article can repeat. Nothing
    # is consumed, so there is no deck and no queue.
    idx = random.randrange(len(articles))
    a = articles[idx]
    seen = load_seen()
    seen.add(str(a.get("flag") or idx))
    save_seen(seen)

    CACHE_PATH.write_text(a["text"] + "\n", encoding="utf-8")
    show_article(a, f"practised {len(seen)} / {len(articles)}")
    return 0


def _unit_sort_key(unit: str) -> tuple[int, int]:
    """Sort key for unit labels: '07' -> (7, 0), '08-1' -> (8, 1)."""
    if "-" in unit:
        main, sub = unit.split("-", 1)
        return (int(main), int(sub))
    return (int(unit), 0)


def terminal_width() -> int:
    """Usable width for the list layout.

    $COLUMNS first, because the engine may be run inside a command
    substitution where stdout is a pipe but the terminal is still known;
    otherwise ask the tty, then fall back to 80.
    """
    import shutil
    for src in (os.environ.get("COLUMNS"), None):
        if src is None:
            try:
                src = shutil.get_terminal_size().columns
            except OSError:
                src = 80
        try:
            w = int(src)
        except (TypeError, ValueError):
            continue
        if w > 0:
            return max(20, w)
    return 80


def truncate(text: str, width: int) -> str:
    """Cut to `width` display columns, marking the cut with an ellipsis.

    Counted in display columns, not characters: a CJK title is twice as wide
    as it looks to len(), so slicing on character count would overflow.
    """
    if display_width(text) <= width:
        return text
    if width <= 1:
        return "\u2026"[:width]
    out, used = [], 0
    for ch in text:
        cw = char_width(ch)
        if used + cw > width - 1:
            break
        out.append(ch)
        used += cw
    return "".join(out) + "\u2026"


# A closing mark must not start a line, and an opening mark must not end one.
# Chinese puts no spaces between words, so a wrapped title has to break between
# characters; these two sets are what keeps the break from landing in the wrong
# place ("關鍵技 / 巧" reads as a typo, "關鍵 / 技巧" does not).
CJK_CLOSERS = "，。！？、；：）」』》〉】…·"
CJK_OPENERS = "（「『《〈【"


def _title_tokens(text: str) -> list[str]:
    """Split into atoms: Latin words stay whole, CJK breaks per character."""
    out: list[str] = []
    buf = ""
    for ch in text:
        if ch.isspace():
            if buf:
                out.append(buf)
                buf = ""
            out.append(" ")
        elif unicodedata.east_asian_width(ch) in ("W", "F"):
            if buf:
                out.append(buf)
                buf = ""
            out.append(ch)
        else:
            buf += ch
    if buf:
        out.append(buf)
    return out


def _wrap_at(text: str, width: int) -> list[str]:
    """Greedy wrap of a title to `width` display columns."""
    toks = _title_tokens(text.strip())
    lines: list[str] = []
    cur: list[str] = []
    used = 0
    for t in toks:
        w = 1 if t == " " else display_width(t)
        if cur and used + w > width:
            if t in CJK_CLOSERS and used + w <= width:
                # Hang the mark on the current line rather than start with it,
                # but only when it still fits: overhanging the cell by two
                # columns pushes the whole grid past the terminal width.
                cur.append(t)
                used += w
                continue
            moved = None
            while cur and cur[-1] in CJK_OPENERS:
                moved = cur.pop()
            lines.append("".join(cur).rstrip())
            cur, used = ([moved], display_width(moved)) if moved else ([], 0)
            if t == " ":
                continue
        if t == " " and not cur:
            continue
        cur.append(t)
        used += w
    if cur:
        lines.append("".join(cur).rstrip())
    return [ln for ln in lines if ln] or [""]


def _widow(lines: list[str], width: int) -> bool:
    """True when the last line is too short to stand on its own.

    "…關鍵技" / "巧" is technically balanced but reads like a typo, so a
    one- or two-character tail is treated as a defect worth rebalancing for.
    """
    return len(lines) >= 2 and display_width(lines[-1].strip()) < max(6, width // 4)


def wrap_title(text: str, width: int) -> list[str]:
    """Wrap a title to `width` columns, filling each line before breaking.

    Latin text breaks at spaces; CJK has none, so it breaks between characters,
    but never starting a line with a closing mark or ending one with an opener.

    Filling matters more than evenness: given 24 columns, a title should use
    all 24 rather than break at 22 to balance the two lines. Only a widow — a
    last line of one or two characters — is worth pulling the break earlier
    for, and then only as far as needed and no further.
    """
    base = _wrap_at(text, width)
    if not _widow(base, width):
        return base
    for target in range(width - 1, max(9, width // 2), -1):
        cand = _wrap_at(text, target)
        if len(cand) != len(base):
            break
        if not _widow(cand, width):
            return cand
    return base


# Fields before the title: flag(9) + 2 + month(7) + 2 + "Unit "(5) + unit(5) + 2.
LIST_PREFIX = 32
# Never squeeze a title below this, whatever the median says.
LIST_MIN_TITLE = 36
LIST_GAP = 3
# Two columns is the most this list ever uses. A third only helps if titles
# still fit on one line inside it, and at the widths a third column needs
# (~210+), two columns already fit every title whole: 134/134 versus 127/134
# at 236 columns. Fewer, wider columns read better than more, narrower ones.
LIST_MAX_COLS = 2


def cmd_list() -> int:
    if not DB_PATH.exists():
        print("No database yet. Run: python3 digest/digest_typing.py build", file=sys.stderr)
        return 1
    articles = load_articles()
    if not articles:
        print("Database is empty.", file=sys.stderr)
        return 1

    def prefix(a: dict) -> str:
        return (f"{a.get('flag',''):9}  {a.get('month',''):7}  "
                f"Unit {a.get('unit',''):5}  ")

    ordered = sorted(articles, key=lambda x: (x.get("month", ""),
                                              _unit_sort_key(x.get("unit", ""))))

    # Piped or redirected: one full row per line, nothing truncated, so the
    # output stays something a script can parse.
    if not sys.stdout.isatty():
        for a in ordered:
            print(prefix(a) + a.get("cn_title", ""))
        return 0

    width = terminal_width()

    # Narrow pane: flag and title only. Two full field groups plus a readable
    # title needs about 70 columns; below that the month is dropped because
    # the flag already encodes it (2604u01 = 2026-04, unit 01).
    if width < 70:
        pre = lambda a: f"{a.get('flag',''):9}  "
        pre_w = 11
    else:
        pre = prefix
        pre_w = LIST_PREFIX

    # A new column is worth adding only if nearly every title still fits on one
    # line inside it. The test is the 90th percentile, not the median: at 140
    # columns a second column would leave the cell just wide enough for half
    # the titles, so 48 of 134 entries wrapped, and 67 rows of wrapped text
    # read worse than 134 rows of whole ones. By the 90th percentile the layout
    # switches at about 155 columns, where 131 of 134 titles still fit whole.
    titles = sorted(display_width(a.get("cn_title", "")) for a in ordered)
    typical = titles[min(len(titles) - 1, int(len(titles) * 0.9))] if titles else 0
    need = max(LIST_MIN_TITLE, typical)

    # Titles are wrapped inside a cell rather than allowed to widen a column:
    # the widest here is 99 display columns, so packing on untruncated rows
    # would give one column on any normal terminal.
    ncols = 1
    for n in range(min(LIST_MAX_COLS, len(ordered)), 0, -1):
        cell = (width - LIST_GAP * (n - 1)) // n
        if cell - pre_w >= need:
            ncols = n
            break

    cell = (width - LIST_GAP * (ncols - 1)) // ncols
    cap = max(8, cell - pre_w)

    def cell_lines(a: dict) -> list[str]:
        """One entry as 1-2 lines: prefix, then the title wrapped under it.

        A long title is wrapped rather than cut, because "向地球借空間：芬蘭如
        何處置核廢料 吃辛奇…" truncated to 30 columns names nothing. Two lines
        is the cap: a third would make the grid ragged and cost more height
        than the extra words are worth.
        """
        title = a.get("cn_title", "")
        wrapped = wrap_title(title, cap)
        if len(wrapped) > 2:
            wrapped = [wrapped[0], truncate(" ".join(wrapped[1:]), cap)]
        wrapped = [truncate(line, cap) for line in wrapped]
        out = [pre(a) + wrapped[0]]
        out += [" " * pre_w + extra for extra in wrapped[1:]]
        return out

    cells = [cell_lines(a) for a in ordered]

    # Column-major, like `ls`: reading down a column keeps the chronological
    # order intact instead of interleaving months across the width. A visual
    # row is one cell from each column, and is as tall as its tallest cell, so
    # a two-line entry pushes its neighbours down but never sideways.
    nrows = -(-len(cells) // ncols)
    for r in range(nrows):
        here = [c * nrows + r for c in range(ncols) if c * nrows + r < len(cells)]
        height = max((len(cells[i]) for i in here), default=0)
        for ln in range(height):
            parts = []
            for i in here:
                seg = cells[i][ln] if ln < len(cells[i]) else ""
                # Pad to cell + gap so the columns are separated; the trailing
                # padding on the last column is removed by rstrip().
                parts.append(seg + " " * max(0, cell - display_width(seg))
                             + " " * LIST_GAP)
            print("".join(parts).rstrip())
    return 0


# --------------------------------------------------------------------------
# wrapping for the pager
# --------------------------------------------------------------------------

def char_width(ch: str) -> int:
    """Terminal columns one character occupies.

    CJK glyphs are double width; counting them as one, as textwrap does, makes
    a Chinese title wrap too late and a mixed line overflow by one column per
    wide character.
    """
    if unicodedata.combining(ch):
        return 0
    return 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1


def display_width(text: str) -> int:
    return sum(char_width(ch) for ch in text)


def wrap_line(text: str, width: int, first_prefix: str = "",
              rest_prefix: str = "") -> list[str]:
    """Break one paragraph at word boundaries to fit `width` columns.

    The pager is given already-wrapped lines so it never has to break a word at
    the window edge; that is what `less` does by default, and "hummingbir/d" is
    the result. A single token wider than the line (a long URL, say) is the one
    case that still has to be split, since there is no boundary to break at.
    """
    words = text.split()
    if not words:
        return []
    lines: list[str] = []
    prefix = first_prefix
    current: list[str] = []
    used = display_width(prefix)
    for word in words:
        w = display_width(word)
        if current and used + 1 + w > width:
            lines.append(prefix + " ".join(current))
            prefix = rest_prefix
            current, used = [word], display_width(prefix) + w
        else:
            if current:
                used += 1 + w
            else:
                used += w
            current.append(word)
    if current:
        lines.append(prefix + " ".join(current))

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
    """Print the typing buffer wrapped, so the pager never breaks a word.

    Reads the cache rather than the database: what you read is then exactly
    what you are about to type, punctuation folding included.

    Lines are indented by PAD on the left. `less` starts text hard against the
    window edge, which looks cramped on a wide pane; the width passed in is the
    full budget, so the text is wrapped to width - PAD and the padding fits
    inside it rather than pushing the right margin off the screen.
    """
    if not CACHE_PATH.exists():
        print("Nothing drawn yet. Draw an article first.", file=sys.stderr)
        return 1
    if not width or width < 10:
        width = 80
    inner = max(10, width - len(PAD))
    text = CACHE_PATH.read_text(encoding="utf-8")
    blocks = re.split(r"\n\s*\n", text.strip("\n"))
    for i, block in enumerate(blocks):
        if i:
            print()
        paragraph = " ".join(block.split())
        for line in wrap_line(paragraph, inner):
            print(PAD + line)
    return 0


HELP = """English Digest typing practice.

Usage:
  digest-practice [FLAG]   draw and type an article (random if FLAG is omitted)
  digest-practice -l       list every article with its flag
  digest-practice -h       show this help

After the draw, [r] reads the article before you type it; Enter starts typing.

Engine subcommands (the launcher calls these):
  next [FLAG]     draw an article and write the typing buffer
  wrap WIDTH      print the buffer wrapped to WIDTH columns
  cache-path      where the typing buffer lives
  build           rebuild the database from your PDFs
  list            every article with its flag

Flag format (from the PDF filename):
  YYMM + "u" + unit        single unit     e.g. 2604u07
  YYMM + unit + part       multi-part unit e.g. 2604081

Examples:
  2026年04月號 Unit 07   ...  ->  2604u07
  2026年04月號 Unit 08-1 ...  ->  2604081
"""


def cmd_help() -> int:
    print(HELP)
    return 0


def main() -> int:
    args = sys.argv[1:]
    if not args or args[0] in ("-h", "--help", "help"):
        print(HELP)
        return 0 if args else 2
    cmd = args[0]
    if cmd == "build":
        return cmd_build()
    if cmd in ("-l", "--list", "list"):
        return cmd_list()
    if cmd == "next":
        return cmd_next(args[1] if len(args) > 1 else None)
    if cmd == "wrap":
        try:
            width = int(args[1]) if len(args) > 1 else None
        except ValueError:
            width = None
        return cmd_wrap(width)
    if cmd in ("cache-path", "paths"):
        # The launcher asks for this instead of hardcoding a directory, so a
        # clone in any location works.
        print(CACHE_PATH)
        return 0
    print(HELP)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
