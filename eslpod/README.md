# eslpod

Practice typing ESL Podcast episodes. Draw one at random, read the episode
number and title, then type the dialogue and story.

The database is built on your own machine from Learning Guide PDFs you own. It
is **not** published: the dialogue text is copyrighted, so it never enters the
repository. See `.gitignore` and the note in the root README.

```
eslpod-practice                 # draw a random episode
eslpod-practice 0019            # draw that episode
```

## Install

From the repository root:

```sh
./install.sh
```

That links `bin/eslpod-practice` into `~/.local/bin`. Then build the database
once, from your own guides:

```sh
python3 eslpod/eslpod_typing.py build
```

A fresh clone cannot draw anything until this has run once.

## Building the database

`build` reads every `*.pdf` in the source directory and writes one JSON object
per episode to `data/eslpod_articles.jsonl`.

The source directory has no default — point at your own collection either in
`local_config.py` (`ESLPOD_SRC = "..."`) or per run:

```sh
ESLPOD_SRC="/path/to/ESL Podcast Learning Guide" python3 eslpod/eslpod_typing.py build
```

Extraction is the fiddly part: the guides lay out an audio index, a slow
dialogue, explanations and a fast dialogue on the same pages, and the
timestamps drift in shape between issues (a colon can go missing, a timestamp
can be glued to the first line of the story). The parser keys on the
`Audio Index` / `Slow Dialog` / `Fast Dialog` headings, repairs the known
timestamp damage, and takes the story from the first heading to the last block
of dialogue. The build prints how many PDFs it found and how many articles it
saved.

The flag is the 4-digit episode number, taken from the PDF filename —
`0019` for episode 19, `1169` for episode 1169.

## Drawing

```
ESL Podcast 0602
Calling for an Ambulance

practised 41 / 1077

Press Enter to start typing...
```

Drawing is **uniformly random with repeats possible**. `practised N / M` is
coverage — how many distinct episodes you have typed at least once — not a
countdown. The ledger that produces it never steers the draw, so deleting it
changes nothing about what comes up next.

Episode text goes to the typing buffer with typographic punctuation folded to
ASCII, so quotes and dashes can actually be typed from the keyboard.

There is no list flag: with 1,077 episodes the list is not something you scan,
and every flag is just a number. Draw at random, or name an episode directly.

## Files

| piece | location |
|---|---|
| database | `data/eslpod_articles.jsonl` — local only, built from your PDFs |
| coverage ledger | `$XDG_STATE_HOME/eslpod-practice/.eslpod_typing_state.json` |
| typing buffer | `$XDG_CACHE_HOME/eslpod-practice/typetest_eslpod.txt` |

`local_config.py` beside the engine pins any of these on one machine; it is
git-ignored, so a clone elsewhere falls back to the XDG directories.

`build` deletes the coverage ledger, because a rebuilt episode set invalidates
the count. Your history of what you typed is not kept anywhere else, so rebuild
only when the source PDFs actually changed.

## Licence and copyright

The engine is part of this repository. The episode text it types is not: it is
extracted from the ESL Podcast Learning Guides, commercial publications, for
personal practice on your own machine. Do not commit the database, publish it,
or share it.
