# digest

Practice typing English Digest articles. Draw one at random, read the title,
then type the article body at a comfortable font.

The database is built on your own machine from PDFs you own. It is **not**
published: the article text is copyrighted, so it never enters the repository.
See `.gitignore` and the note in the root README.

```
digest-practice                 # draw a random article
digest-practice 2604u07         # draw that article by flag
digest-practice -l              # every article with its flag
```

## Install

From the repository root:

```sh
./install.sh
```

That links `bin/digest-practice` into `~/.local/bin`. Then build the database
once, from your own PDFs:

```sh
python3 digest/digest_typing.py build
```

A fresh clone cannot draw anything until this has run once.

## Building the database

`build` reads every `*.pdf` in the source directory, extracts the article from
each, and writes one JSON object per article to
`data/english_digest_articles.jsonl`.

The source directory has no default — point at your own collection either in
`local_config.py` (`DIGEST_SRC = "..."`) or per run:

```sh
DIGEST_SRC="/path/to/English Digest" python3 digest/digest_typing.py build
```

The PDFs are named for the issue and unit, and the flag is derived from the
filename:

| PDF name | flag | meaning |
|---|---|---|
| `2026年04月號 Unit 07` | `2604u07` | 2026-04, unit 07 |
| `2026年04月號 Unit 08-1` | `2604081` | 2026-04, unit 08 part 1 |

So a flag is `YYMM` followed by either `u` + unit, or the unit number with its
part appended. `-l` prints the flag, month, unit and headlines, so you never
have to construct one by hand.

`-l` lays the list out to the width of the terminal: one column of full rows
below about 155 columns, two above that, and never more than two — a third
column only fits if the cell stops holding a whole title, and at those widths
two columns already fit all 134 of them. A title too long for its cell is
wrapped onto a second line rather than cut, since a truncated Chinese headline
names nothing. Each line is filled to the cell before breaking — a title gets
all 24 of 24 columns, not 22 to look even. Chinese has no spaces, so the wrap
breaks between characters, but never starting a line with `，` or `。`, never
ending one with `「` or `《`, and never leaving a one-character tail like `巧` on
its own line.

A second column appears only when the 90th-percentile title still fits whole,
not the median. At 140 columns a second column left the cell wide enough for
half the titles, so 48 of 134 entries wrapped — no better than one column. The
boundary that rule produces, around 155 columns, is where 131 of 134 fit whole.

```
2604u01    2026-04  Unit 01     植物界的 Cosplay：這些花超會裝！       2609022    2026-09  Unit 02-2   為什麼 100 個讚，也
                                                                                         抵不過一個酸民留言？
```

Piped or redirected, the list is one full row per line with nothing wrapped or
cut, so `digest-practice -l | grep 2604` behaves as you would expect.

The build reports how many PDFs it found, how many articles it saved, and which
files it skipped or failed on; a PDF without a recognisable article section is
skipped rather than guessed at.

## Drawing

```
2026-07 · Unit 05
flag: 2607u05
穿得涼也穿得美　古希臘式的夏日美學
As the July sun beats down on Taiwan, the heat inevitably pushes us toward...

practised 27 / 134

[r] read the article   Enter: start typing   >
```

Press `r` then Enter to read the whole article before typing it, paged with
`bat`/`less`; leave the pager and the same prompt returns, so you can read it
again or start. Enter on its own goes straight into typing. The text you read is
the typing buffer itself, so it is exactly what you are about to type.

The article is wrapped to the terminal width **before** it reaches the pager, so
no word is split across two lines. Left to itself, `less` breaks at the window
edge mid-word — the screenshot-worthy `hummingbir` / `d` — which makes the text
much harder to read. Lines carry a two-column left indent and the same margin on
the right, because `less` otherwise starts text hard against the window edge.
CJK characters are counted as two columns, so a Chinese
title wraps at the right place rather than one glyph late. The one thing that
still has to be split is a single token wider than the whole line, such as a
long URL, because there is no boundary to break at.

Drawing is **uniformly random with repeats possible**. `practised N / M` is
coverage — how many distinct articles you have typed at least once — not a
countdown. The ledger that produces it never steers the draw, so deleting it
changes nothing about what comes up next.

Article text goes to the typing buffer with typographic punctuation folded to
ASCII, so quotes, dashes and ellipses can actually be typed from the keyboard.

## Files

| piece | location |
|---|---|
| database | `data/english_digest_articles.jsonl` — local only, built from your PDFs |
| coverage ledger | `$XDG_STATE_HOME/digest-practice/.digest_typing_state.json` |
| typing buffer | `$XDG_CACHE_HOME/digest-practice/typetest.txt` |

`local_config.py` beside the engine pins any of these on one machine; it is
git-ignored, so a clone elsewhere falls back to the XDG directories.

`build` deletes the coverage ledger, because a rebuilt article set invalidates
the count. Your history of what you typed is not kept anywhere else, so rebuild
only when the source PDFs actually changed.

## Licence and copyright

The engine is part of this repository. The article text it types is not: it is
extracted from English Digest, a commercial publication, for personal practice
on your own machine. Do not commit the database, publish it, or share it.
