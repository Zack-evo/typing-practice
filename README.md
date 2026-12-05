# Typing practice engines

Four small Python programs that turn reading material into typing practice. Each
draws a passage, writes it to a cache file and prints its title; you then type
it with a terminal typing tutor and log the result.

| command | module | draws from | README |
|---|---|---|---|
| `gre-issue-practice` | `gre-issue/` | ETS "Analyze an Issue" pool — 159 topics, 477 model essays | [gre-issue](gre-issue/README.md) |
| `digest-practice` | `digest/` | English Digest articles, built from your PDFs (134 here) | [digest](digest/README.md) |
| `eslpod-practice` | `eslpod/` | ESL Podcast Learning Guides, built from your PDFs (1,077 here) | [eslpod](eslpod/README.md) |
| `word-practice` | `word/` | Flashcard decks — one PDF per deck, one word per card | [word](word/README.md) |

Only `gre-issue` works straight from a clone: its databases ship with it. The
other two typing engines extract text from copyrighted publications you supply
yourself, so their databases are **deliberately not published** — build them
locally from your own copies. `word-practice` needs your deck PDFs for the same
reason.

> **Two databases are published, two are not.**
>
> | file | published? | why |
> |---|---|---|
> | `gre-issue/data/gre_issue_pool.jsonl` | yes | ETS's publicly published topic pool; attributed in [NOTICE](NOTICE) |
> | `gre-issue/data/gre_issue_essays.jsonl` | yes | 477 essays written for this project, CC BY 4.0 |
> | `digest/data/english_digest_articles.jsonl` | **no** | article text from English Digest, a copyrighted commercial publication |
> | `eslpod/data/eslpod_articles.jsonl` | **no** | dialogue text from the ESL Podcast Learning Guides, a copyrighted commercial publication |
>
> The two excluded files are listed in `.gitignore`. Redistributing their
> contents would infringe copyright, so they never enter this repository — not
> in a commit, not in a release. Build them on your own machine; the engines
> read them from their module's `data/` like any other file.

## See it in action

![A terminal recording: word-practice -c card02 -l lists the deck, then -c card02 -w rote draws that card, then the sentence is typed](images/demo.gif)

Eighteen seconds of `word-practice`, start to finish: list the deck, draw one
word from it, then type that word's example sentence.

The GIF above plays by itself. For the full 1080p version, [download the
recording](images/demo.mp4) — GitHub opens MP4s in its own player rather than
inline, which is why the loop is a GIF.

## Install

```sh
git clone https://github.com/Zack-evo/typing-practice.git
cd typing-practice
./install.sh
```

`install.sh` symlinks the four launchers into `~/.local/bin`, which is usually
already on `PATH`. Nothing is copied: editing the file in the repository is what
you are editing, and git keeps tracking it. Pass a directory as the first
argument to link somewhere else.

## Layout

Every module is self-contained: its engine, its own copy of `paths.py`, its own
git-ignored `local_config.py`, its launcher, its databases and its README all
sit together. Moving or removing one module never touches another.

```
typing-practice/
  gre-issue/              GRE "Analyze an Issue"
    gre_issue_practice.py   the engine
    paths.py                portable path resolution for this module
    local_config.py         optional, git-ignored, per machine
    bin/gre-issue-practice  launcher, linked onto PATH by install.sh
    README.md
    data/
      gre_issue_pool.jsonl      published
      gre_issue_essays.jsonl    published (CC BY 4.0)
  digest/                 English Digest articles
    digest_typing.py
    paths.py
    local_config.py
    bin/digest-practice
    README.md
    data/english_digest_articles.jsonl   local only, built from your PDFs
  eslpod/                 ESL Podcast Learning Guides
    eslpod_typing.py
    paths.py
    local_config.py
    bin/eslpod-practice
    README.md
    data/eslpod_articles.jsonl           local only, built from your PDFs
  word/                   flashcards
    word_practice.py
    bin/word-practice
    README.md
    flashcards/           the collection: one PDF per deck, git-ignored
    data/index/           one card index per deck, git-ignored
  images/                 screenshots and a short recording, used by this README
                          and the module READMEs
```

`paths.py` is duplicated per module on purpose: that is what makes a module
self-contained. If you change the resolution rules, change all three copies.

## Where files live

Nothing is hardcoded to a home directory, so the repository can be cloned
anywhere. `paths.py` resolves three directories:

| | order of preference |
|---|---|
| data | `local_config.py`, then `$<APP>_DATA`, then the module's `data/`, then `$XDG_DATA_HOME/<app>` |
| state | `local_config.py`, then `$XDG_STATE_HOME/<app>` (default `~/.local/state/<app>`) |
| cache | `local_config.py`, then `$XDG_CACHE_HOME/<app>` (default `~/.cache/<app>`) |

`<app>` is the command name (`gre-issue-practice`, `digest-practice`,
`eslpod-practice`), so the three keep separate state.

State and caches are disposable: deleting them costs you the coverage count and
the scratch file, nothing else. GRE reports are the exception — they live under
`$XDG_DATA_HOME/gre-issue-practice/reports/<user>/`.

To pin any of these on one machine without touching tracked code, create
`local_config.py` beside that module's `paths.py` — `gre-issue/local_config.py`,
`digest/local_config.py` or `eslpod/local_config.py`. Each file holds only that
module's settings:

```python
# gre-issue/local_config.py
STATE_DIR = "/some/where/state"
CACHE_DIR = "/some/where/cache"
REPORT_DIR = "/some/where/reports"
GRE_PDF = "/path/to/issue-pool.pdf"

# digest/local_config.py            # eslpod/local_config.py
STATE_DIR = "..."                  STATE_DIR = "..."
CACHE_DIR = "..."                  CACHE_DIR = "..."
DIGEST_SRC = "..."                 ESLPOD_SRC = "..."
```

It is git-ignored, so the published code stays portable while your machine keeps
its own arrangement.

## Usage

```sh
gre-issue-practice              # draw a random topic
gre-issue-practice 116          # draw a specific topic by flag
gre-issue-practice 000          # the demo: straight into typing, no menu
gre-issue-practice -l           # list every topic (F=for A=against B=balanced)
gre-issue-practice -c           # check every paragraph fits one 18 pt screen
gre-issue-practice -s           # how many topics have for/against pairs
gre-issue-practice -r           # rebuild this user's practice report
gre-issue-practice -u alice     # keep a separate history and report

digest-practice                 # draw an article
digest-practice 2604u01         # draw a specific article
digest-practice -l              # every article with its flag

eslpod-practice                 # draw an episode
eslpod-practice 0019            # draw episode 19

word-practice                   # draw a deck at random, then a flashcard in it
word-practice -c gre            # draw from the GRE vocabulary deck
word-practice -c card02 -w focal # practise that word
word-practice -l                # list the decks; -c DECK -wl lists its words
```

Each module's README covers its own flags, output and file layout in full.

### How a draw works

The three typing engines draw **uniformly at random** from the whole pool, and
nothing is consumed: the same topic can come up twice in a row. A run therefore
depends on nothing you did before it. Deleting the state file never changes what
comes up next.

The line under the text, `practised 27 / 159`, is coverage, not a countdown. It
records how many distinct items you have typed at least once — for the GRE tool
this comes from `history.jsonl`; for the other two a small ledger keeps the
flags. That ledger is display only: it never steers the draw.

`word-practice` works differently on purpose: it walks each deck in a shuffled
order and does not repeat a card until that deck has been seen. Several decks
may share `flashcards/`; with no flag it picks a deck at random first, then a
card from it.

### What it looks like

Drawing a topic prints the statement, the instruction and the note for the
loaded stance, then the menu. Here the default stance is `against` and `3` has
just been chosen:

![A drawn GRE topic: statement, instruction, note, practised count and the stance menu, with 3 chosen](images/gre-draw.png)

Choosing a stance pages that essay so you can read it before typing. The text is
wrapped at word boundaries first, so nothing is cut mid-word at the window edge:

![The balanced essay paged in the terminal, wrapped whole words per line](images/gre-preview.png)

Enter starts typing whatever is loaded, at the larger 18 pt font:

![The typing screen at 18 pt, with the first words already typed](images/gre-typing.png)

A `word-practice` card is different: the deck page is rendered to PNG and drawn
into kitty, with the prompt waiting below it.

![A word-practice card showing gunnery, its pronunciation, two senses, five example sentences and a picture, with 'Press Enter to start typing' below](images/word-card.png)

To see what a deck holds before drawing from it, `-c DECK -l` lays its words out
in columns — `card02` here, then the 1,000-word `gre` deck:

![Two word lists: card02's 79 words and gre's 1000 words laid out in terminal-width columns](images/word-wordlist.png)

### The interactive menu

```
Which essay?  [1] for   [2] against   [3] balanced   Enter: start typing   (loaded: for)
```

```
1  preview the FOR essay        (commits to the statement)
2  preview the AGAINST essay    (commits against it)
3  preview the BALANCED essay   (concedes both, lands qualified)
```

Previewing writes that essay to the typing cache, so you can read one, then the
other, then decide. Enter at any point starts typing whatever is loaded. Only
the stances that exist for that topic are offered, so some topics show three
choices and some fewer.

The `000` demo skips the statement, the instruction and the menu entirely and
drops straight into a two-paragraph typing test. It is recorded under the
`demo` account, so it never counts toward your coverage.

Or call the engines directly, which is what the launchers do:

```sh
python3 gre-issue/gre_issue_practice.py help
python3 digest/digest_typing.py -l
python3 eslpod/eslpod_typing.py cache-path    # where the draw writes its text
python3 word/word_practice.py decks
```

## Building the databases

`build` re-parses the source PDFs. It needs `pdftotext` from poppler-utils.
Only `gre-issue` ships usable data; the other two need one build before their
first draw.

```sh
python3 gre-issue/gre_issue_practice.py build  # topics from the ETS PDF
python3 digest/digest_typing.py build          # from your English Digest PDFs
python3 eslpod/eslpod_typing.py build          # from your Learning Guide PDFs
word-practice build                            # index every flashcard deck
```

The digest and eslpod engines need to know where your PDFs are, since they
cannot be shipped:

```sh
DIGEST_SRC="/path/to/English Digest" python3 digest/digest_typing.py build
ESLPOD_SRC="/path/to/ESL Podcast Learning Guide" python3 eslpod/eslpod_typing.py build
```

or set `DIGEST_SRC` / `ESLPOD_SRC` in `local_config.py`. Without one you get a
message naming the variable rather than a stack trace.

## Dependencies

- `python3` — standard library only, no third-party packages
- `pdftotext` — only for `build`
- a terminal typing tutor (`tt` / ttyper), invoked by the launchers
- `bat` and `kitty` — used by the launchers for display and font size

## Data and licensing

- **Code** — MIT, see [LICENSE](LICENSE).
- **`gre-issue/data/gre_issue_essays.jsonl`** — 477 model essays written for
  this project, licensed CC BY 4.0. See [LICENSE-ESSAYS](LICENSE-ESSAYS).
- **`gre-issue/data/gre_issue_pool.jsonl`** — the 159 topic statements from
  ETS's publicly published issue pool. See [NOTICE](NOTICE) for attribution and
  the statement that ETS does not endorse this project.
- **`digest/data/english_digest_articles.jsonl`** — **not published.** Contains
  article text extracted from English Digest, which is a copyrighted
  commercial publication. Including it here would be copyright infringement,
  so the file is git-ignored by name and built only on the user's own machine
  from PDFs they already own.
- **`eslpod/data/eslpod_articles.jsonl`** — **not published**, for the same
  reason: the ESL Podcast Learning Guides are a copyrighted commercial
  publication. Dialogue text extracted from them stays local.
- **`word/flashcards/*.pdf`** — **not published.** Your own deck PDFs, ignored
  by extension.

If you clone this repository, you get the code and the two GRE databases. To
use the English Digest, ESL Podcast or flashcard engines you must supply your
own source PDFs and run `build`; the resulting files remain yours and are never
committed.

## Terminal width

The GRE engine wraps the statement and the instruction to the width of your
terminal, with an indented continuation, so a 357-character instruction reads as
a paragraph rather than running off the edge or breaking mid-word. The launcher
exports `COLUMNS` before drawing, because the draw happens inside `$(...)` and
the engine cannot measure a pipe.

If you parse the output with a script and want the stored text untouched:

```sh
GRE_RAW=1 gre-issue-practice 116
```

## Known issues

- The launchers assume `bat`, `tt`, and (optionally) `kitty`. Outside kitty the
  font-size calls are silently skipped, which is intended.
- `digest_typing.py` and `eslpod_typing.py` scrape text with regular
  expressions tuned to the current PDF layout. A change in the publishers'
  formatting can silently drop articles; `build` reports how many it skipped.
- `digest-practice` and `eslpod-practice` do not pass a width to `tt`, unlike
  the GRE and word launchers. `tt` does follow `COLUMNS` — measured at 20, 40
  and 78 text columns for 30-, 50- and 90-column panes — and it wraps at word
  boundaries, so this is a cosmetic inconsistency rather than a bug.
- `eslpod-practice` has no list flag, unlike the other three. With 1,077
  episodes a list is not something you scan, but the asymmetry is real.
