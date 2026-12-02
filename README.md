# Typing practice engines

Three small Python scripts that turn reading material into typing practice. Each
draws a passage, writes it to a cache file, and prints its title; you then type
it with `tt` and log the result.

| Script | Draws from | Flag |
|---|---|---|
| `gre_issue_practice.py` | ETS "Analyze an Issue" pool — 159 topics, 478 essays | 3-digit topic number, `000` is a demo |
| `digest_typing.py` | English Digest PDFs — 134 articles | source filename stem |
| `eslpod_typing.py` | ESL Podcast Learning Guides — 1,077 episodes | 4-digit episode number |

## Layout

```
typing-practice/
  gre_issue_practice.py   the three engines
  digest_typing.py
  eslpod_typing.py
  bin/                    launchers, symlinked onto PATH
    gre-issue-practice
    digest-practice
    eslpod-practice
  data/                   databases, ignored by git
    gre_issue_pool.jsonl
    gre_issue_essays.jsonl
    english_digest_articles.jsonl
    eslpod_articles.jsonl
```

The launchers in `bin/` are the canonical copies and are tracked. They are
symlinked into `~/.local/bin`, which is on `PATH`:

```sh
ln -sfn ~/Projects/typing-practice/bin/gre-issue-practice ~/.local/bin/gre-issue-practice
ln -sfn ~/Projects/typing-practice/bin/digest-practice    ~/.local/bin/digest-practice
ln -sfn ~/Projects/typing-practice/bin/eslpod-practice    ~/.local/bin/eslpod-practice
```

Each launcher resolves its own location with `readlink -f`, so the repository
can be moved and the symlinks will still work — a symlink is followed before
the engine path is computed.

## Code here, data here, state there

Scripts and launchers live in this repository, and so do the databases — in
`data/`, ignored by git because they are rebuilt from the source PDFs.

The engines compute `DATA_DIR` from their own file location, so nothing is
hardcoded to a home directory and the whole project is relocatable.

Per-user deck state and typing caches stay in `~/Documents/zsh_refer/`, because
the shell aliases read them there and they are runtime artifacts rather than
content:

- `.gre_issue_state.<user>.json`, `.gre_issue_session.<user>.json`
- `.digest_typing_state.json`, `.eslpod_typing_state.json`
- `typetest_gre.txt`, `typetest.txt`, `typetest_eslpod.txt`
- `tt_history.csv`, `usmap.txt` (read by aliases in `~/.zshrc`)

If you move those, edit the `STATE_PATH` / `CACHE_PATH` constants at the top of
the engines and the cache paths in `bin/`.

## Usage

```sh
python3 gre_issue_practice.py help      # subcommands and flags
python3 gre_issue_practice.py           # draw a random topic
python3 gre_issue_practice.py 116       # draw a specific topic
python3 gre_issue_practice.py -l        # list every topic
python3 gre_issue_practice.py -r        # rebuild this user's report

python3 digest_typing.py -l             # list articles
python3 eslpod_typing.py 0019           # draw episode 19
```

Or through the launchers, which also set the typing font and pipe the drawn
passage into `tt`:

```sh
gre-issue-practice 116
digest-practice
eslpod-practice 0019
```

Each script also takes a `build` subcommand that rebuilds its database from the
source PDFs. That needs `pdftotext` (poppler-utils). Normal use does not — it
reads the existing `.jsonl`.

### Per-user decks

`gre_issue_practice.py` accepts `-u NAME` / `--user NAME` (or `GRE_USER`) to
keep a separate queue and report per person. Without it the login name is used,
so single-user behaviour is unchanged. State files are named
`.gre_issue_state.<user>.json` beside the data.

`000` is a built-in two-paragraph demonstration that skips the statement and
the stance menu and drops straight into typing.

## Dependencies

- `python3` — standard library only, no third-party packages
- `pdftotext` — only for `build`
- `tt` — the typing tutor itself, invoked outside these scripts

## Related documents

Notes for each tool, including the alias setup and history format, live in the
Obsidian vault under `Linux/My shell script/`.
