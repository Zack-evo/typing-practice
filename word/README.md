# word-practice

Draw a random card from a flashcard deck, look at it in the terminal, then type
its example sentences.

The decks live in `flashcards/` — the **collection**. Each `*.pdf` in it is one
**deck** (`card01`, `card02`, `gre`, ...), one card per page, pages in wordlist
order. The PDFs are **not tracked** (the repository ignores `*.pdf`); put your
own copies there, or point `WORD_DECK_DIR` at a collection elsewhere. The engine
indexes each deck once (page N is its N-th word), draws a deck at random when
no `-c` is given and then a card from it, renders the page to PNG and hands it
to kitty's `icat`; press Enter and the examples load into `tt`.

Deck names are just filenames, so name them for what they are: `card01` and
`card02` are body-text wordlists from books, `gre` is a GRE vocabulary deck.
`word-practice -l` asks the collection itself what it holds.

[![A terminal recording: list card02, draw the word 'rote', then type its sentence](../images/demo-poster.jpg)](../images/demo.mp4)

Eighteen seconds end to end: list the deck, draw one word, type its example
sentence. Click the frame for the MP4 — GitHub plays it in its own viewer.

![A card in kitty: gunnery, its pronunciation, two senses, five example sentences beside a picture, and the prompt to start typing](../images/word-card.png)

## Requirements

- `python3` (standard library only)
- `poppler-utils` — `pdftotext`, `pdfinfo`, `pdftoppm`
- `kitty` — the card is drawn with `kitty +kitten icat`; outside kitty the word
  and page number are printed instead
- `tt` and `bat` — the typing tutor and the pipe that feeds it

## Install

From the repository root:

```sh
./install.sh
```

This links `bin/word-practice` into `~/.local/bin`. Nothing is copied: editing
the file in the repository is what you are editing.

## Usage

Three words, used the way flashcard software uses them:

| term | here |
|---|---|
| **collection** | the folder of decks, `flashcards/` |
| **deck** | one PDF in it — `card01.pdf`, `card02.pdf`, `gre.pdf`, ... |
| **card** | one page of a deck, i.e. one word |

A deck is any `*.pdf` in `flashcards/`; the name is its filename stem. Adding
`card03.pdf` is all it takes to join the collection.

```sh
word-practice                        # pick a deck at random, then draw a card in it
word-practice -c gre                 # draw a GRE vocabulary card
word-practice -c card02              # draw a card from card02
word-practice -c card02 -w conjugate # practise that word
word-practice -w conjugate           # same, searching every deck
word-practice … 58                   # a page number works too, when unambiguous

word-practice -l                     # the decks in the collection
word-practice -c card02 -wl          # every word in card02
word-practice -c card02 -L           # table: page, word, pronunciation
word-practice -s                     # progress per deck, plus a total
word-practice build                  # re-index every deck (-c DECK for one)
word-practice -h                     # help
```

`-l` and `-wl` differ only when no deck is named: `-l` alone lists the decks,
while `-wl` always names words. With `-c` the two are synonyms, so
`-c card02 -l` lists card02's words.

Multi-word entries keep their spaces; quote them on the command line
(`word-practice -w 'draw to a close'`). Word lists are laid out in columns on
a terminal, but fall back to one word per line when piped or captured, so
`shuf -n1` and `$(word-practice -c card01 -wl)` keep working.

![Two decks' word lists: card02 and the 1000-word gre deck, laid out in columns](../images/word-wordlist.png)

Each deck walks its own shuffled order and remembers its own position, so
switching decks resumes each one where you left it and no card repeats until
that deck is exhausted. The first run indexes each deck into `data/index/`.
Drawing prints the word, its NAmE pronunciation and which deck it came from:

```
focal  [ˈfoʊkəl]
card 58/135  ·  card01

(picture drawn here in kitty)

Press Enter to start typing focal...
```

Enter clears the screen, prints the word and its pronunciation, and starts `tt`
with the example sentences, one paragraph each. When `tt` exits the attempt is recorded
(`~/.local/state/word-practice/history.jsonl`), the font size is restored, and
the card is drawn again with a one-line summary, so it stays on screen for
review.

## How it works

| piece | location |
|---|---|
| collection | `flashcards/*.pdf`, one deck per file (not committed) |
| card index | `data/index/<deck>.json`, built from that deck's text |
| deck pointers, history | `$XDG_STATE_HOME/word-practice/` |
| typing buffer, card image | `$XDG_CACHE_HOME/word-practice/` |

- **Indexing** — `pdftotext -layout` once, then split on page breaks. The first
  line of a page is the headword, a bracketed line is the pronunciation, and the
  bullets after `Example Sentences:` are the typing text. A wrapped bullet is
  joined back together; captions and diagram fragments between bullets are
  dropped.
- **Drawing** — the state file holds a shuffled page order and a position, so a
  full pass shows every card once before repeating. `build` regenerates the
  index; a changed deck order is detected and reshuffled.
- **Showing** — `pdftoppm -singlefile -r 150` renders just that page to
  `card.png`; `icat --place` gets a rectangle equal to the picture's native
  footprint in cells (icat never scales up), so the card is centred in the frame
  instead of anchored to the top of an oversized box. Outside kitty the picture
  is skipped and the page number is printed.
- **Typing** — the examples go into a cache file (one paragraph each) and
  `bat | tt -notheme -w N` runs the tutor at an 18 pt kitty font, restored on
  exit. N is the terminal width minus a 4-cell gutter, measured after the font
  change, so the text uses the frame instead of wrapping early.

## Changing or adding a deck

Drop a new PDF in `flashcards/` as `card03.pdf`, or replace an existing one,
then:

```sh
word-practice build            # every deck
word-practice -c card03 build  # just one
```

Cards are identified by page, so a deck with a different word order is picked up
automatically; that deck's pointer also resets when its page set changes. Other
decks are untouched.

## Limitations

- The text comes from the PDF, not from the LaTeX source. Cards with inline math
  lose their radical glyphs (`√` is drawn above the line, so `1/(√5−2)` arrives
  as `1/( 5 − 2)`). The sentence is still typeable; the card shows the correct
  form.
- Accented letters are folded to ASCII for typing (`façade` → `facade`), so the
  exercise stays typeable on a plain keyboard.
- The deck PDF is copyrighted study material, so it is git-ignored
  (`*.pdf` in the repository root), as is the generated index in `data/`.
