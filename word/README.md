# word-practice

Draw a random card from a flashcard deck, look at it in the terminal, then type
its example sentences.

The deck is `flashcards/20261111flashcard.pdf` — one card per page, one word per
card, pages in wordlist order. The PDF is **not tracked** (the repository ignores
`*.pdf`); put your own copy at that path, or point `WORD_DECK` at one elsewhere. The engine indexes it once (page N is the N-th
word), draws without repeating until the deck is exhausted, renders the page to
PNG and hands it to kitty's `icat`; press Enter and the examples load into `tt`.

![A card in kitty: bonesetting, its pronunciation, meaning and five example sentences, and the prompt to start typing](../images/word-card.png)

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

```sh
word-practice            # draw a random card (deck order is shuffled, no repeats)
word-practice 58         # draw card 58 (the PDF page number)
word-practice focal      # draw by word
word-practice -l         # every word in a terminal-width grid (one per line when piped)
word-practice -L         # table: page, word, pronunciation
word-practice -w WORD    # draw by word, even if it collides with a command name
word-practice -s         # how much of the deck has been drawn
word-practice build      # re-index after replacing the PDF
word-practice -h         # help
```

Multi-word entries keep their spaces in the list; quote them on the command
line (`word-practice 'draw to a close'`). `-l` lays the list out in columns on
a terminal, but falls back to one word per line when its output is piped or
captured, so `shuf -n1` and `$(word-practice -l)` keep working.

The first run indexes the PDF automatically (`data/words.json`). Drawing prints
the word and its NAmE pronunciation, shows the card, then waits:

```
focal  [ˈfoʊkəl]
card 58/79  ·  20261111flashcard.pdf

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
| deck | `flashcards/20261111flashcard.pdf` (not committed) |
| card index | `data/words.json`, built from the PDF text |
| deck pointer, history | `$XDG_STATE_HOME/word-practice/` |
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

## Changing the deck

Replace `flashcards/20261111flashcard.pdf`, then:

```sh
word-practice build
```

Cards are identified by page, so a deck with a different word order is picked up
automatically; the deck pointer also resets when the page set changes.

## Limitations

- The text comes from the PDF, not from the LaTeX source. Cards with inline math
  lose their radical glyphs (`√` is drawn above the line, so `1/(√5−2)` arrives
  as `1/( 5 − 2)`). The sentence is still typeable; the card shows the correct
  form.
- Accented letters are folded to ASCII for typing (`façade` → `facade`), so the
  exercise stays typeable on a plain keyboard.
- The deck PDF is copyrighted study material, so it is git-ignored
  (`*.pdf` in the repository root), as is the generated index in `data/`.
