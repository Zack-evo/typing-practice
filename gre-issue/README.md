# gre-issue

Practice typing GRE "Analyze an Issue" essays. Draw a topic from the official
ETS pool, read the statement, pick a stance, then type the model essay at a
comfortable font while the clock runs.

The point is not to write essays — it is to build writing fluency by typing
finished prose, and to keep a record of which topics you have covered.

```
gre-issue-practice              # draw a random topic
gre-issue-practice 116          # draw topic 116
gre-issue-practice 000          # the demo: straight into typing, no menu
```

## Install

From the repository root:

```sh
./install.sh
```

That links `bin/gre-issue-practice` into `~/.local/bin`. Nothing is copied, so
editing the file in the repository is what you are editing.

The engine is usable straight from a clone: both databases ship with it.

## Daily use

Drawing prints the statement, the instruction and a note, then the stance menu.

```
GRE Issue #116  [statement]  (for)

No field of study can advance significantly unless it incorporates knowledge
and experience from outside that field.

Write a response in which you discuss the extent to which you agree or disagree...

Note (for): A 'porous fields advance' thesis: the great advances have come from
imports, and a field that has exhausted its own tools cannot find new ones.

practised 22 / 159

Which essay?  [1] for   [2] against   [3] balanced   Enter: start typing   (loaded: for)
>
```

![A drawn GRE topic: statement, instruction, note, practised count and the stance menu](../images/gre-draw.png)

| key | what it does |
|---|---|
| `1` / `2` / `3` | preview that stance's essay; the choice is remembered |
| `Enter` | start typing whatever is loaded |
| `Ctrl-C` | abandon the draw, nothing is recorded |

The preview is paged with `bat`/`less`, wrapped to the terminal width **before**
it gets there, so no word is split across two lines. `bat` on its own breaks at
character level, which turns "availability" into "availab" / "ility" at the
window edge — unreadable, and the reason the wrapping exists. Lines carry a
two-column left indent and the same margin on the right, since `less` otherwise
starts text hard against the window edge. The note under the preview heading is
wrapped and indented the same way, so the two line up.

![The balanced essay paged in the terminal, one whole word per break](../images/gre-preview.png)

Enter alternates the default stance between for and against, so pressing Enter
blindly does not keep loading the same pole. Only stances that exist for a topic
are offered; every one of the 159 topics has both for and against.

`practised N / M` is coverage, not a countdown: it counts distinct topics you
have drawn at least once. Draws are **uniformly random with repeats possible** —
there is no deck and no queue, so the same topic can come up twice in a row.

### The demo

`gre-issue-practice 000` skips everything — no statement, no note, no menu — and
drops you straight into typing two short sentences. It is recorded under the
user `demo`, whoever runs it, so it never mixes with real practice and never
counts toward coverage.

## Flags

```
-l              every topic: flag, type, stances available, statement
-c              check that every paragraph fits one 18 pt screen
-s              how many topics have for/against pairs
-r              rewrite this user's practice report and print its path
-h              this help
```

`-c` is worth running after editing an essay: a paragraph that overflows the
screen wraps badly in `tt` and ruins the typing line.

`-s` distinguishes topics that have all three stances from those missing one,
which is what limits the menu above.

## Per-user history and reports

```sh
gre-issue-practice -u alice 116     # practise as alice
GRE_USER=alice gre-issue-practice   # same, via the environment
```

Without either, the login name is used. Each user gets a separate history and a
separate report, so two people can share one machine.

`-r` writes two files per user:

```
<reports>/<user>/
    report.md      coverage, stance mix, time spent, what is left
    history.jsonl  one line per draw and per stance preview
```

The report is rewritten after every draw, so it is always current. Typing time,
word count and wpm are recorded per session; accuracy and the per-word mistake
list are not, because `tt` only exposes those by drawing them on screen, and
that display overflows narrow terminals.

## Files

| piece | location |
|---|---|
| topic pool | `data/gre_issue_pool.jsonl` — 159 topics, published |
| model essays | `data/gre_issue_essays.jsonl` — 478 essays, CC BY 4.0 |
| history, sessions | `$XDG_STATE_HOME/gre-issue-practice/` |
| typing buffer | `$XDG_CACHE_HOME/gre-issue-practice/typetest_gre.txt` |
| reports | `$XDG_DATA_HOME/gre-issue-practice/reports/` |

`local_config.py` beside the engine pins any of these on one machine; it is
git-ignored, so a clone elsewhere falls back to the XDG directories.

## Rebuilding the databases

`build` parses the official ETS Issue Topic Pool PDF (`GRE_PDF`, default
`issue-pool.pdf` in the module's data directory) into `data/gre_issue_pool.jsonl`:

```sh
python3 gre-issue/gre_issue_practice.py build
```

The essays are not generated — they are written by hand (and by model) and
committed, one JSON object per line. Adding a topic means adding both a pool
entry and at least one essay keyed by its flag and stance.

## Licence

The topic statements come from ETS's publicly published pool; see `NOTICE` at
the repository root. The model essays are original work under CC BY 4.0; see
`LICENSE-ESSAYS`.
