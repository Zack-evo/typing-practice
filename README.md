# Typing practice engines

Three small Python scripts that turn reading material into typing practice. Each
draws a passage, writes it to a cache file, and prints its title; you then type
it with `tt` and log the result.

| Script | Draws from | Flag |
|---|---|---|
| `gre_issue_practice.py` | ETS "Analyze an Issue" pool — 159 topics, three model essays each | 3-digit topic number, `000` is a demo |
| `digest_typing.py` | English Digest PDFs — 134 articles | source filename stem |
| `eslpod_typing.py` | ESL Podcast Learning Guides — 1,077 episodes | 4-digit episode number |

## Code here, data there

The scripts live in this repository. Their databases, per-user deck state and
typing caches stay in `~/Documents/zsh_refer/`, because:

- all three hardcode absolute paths to that folder at the top of the file
  (`STATE_DIR`, `DB_PATH`, `CACHE_PATH` and friends);
- the shell aliases in `~/.zshrc` read files from there (`tt_history.csv`,
  `typetest.txt`, `usmap.txt`).

So moving the scripts does not move the data, and the data does not need to be
version-controlled. If you ever relocate the data, edit those constants.

`.gitignore` excludes data patterns defensively — nothing here should ever
produce a tracked `.jsonl`.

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
