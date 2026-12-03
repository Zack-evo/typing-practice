#!/usr/bin/env bash
set -euo pipefail

# Link the launchers into ~/.local/bin (or $1).
#
# Each module is self-contained: gre-issue/, digest/ and eslpod/ hold their
# engine, their own paths.py and local_config.py, and their data; the flashcard
# deck lives in word-practice/. A launcher in <module>/bin/ resolves its own
# location with readlink -f, so these are symlinks rather than copies: editing
# the file in the repository is what you are editing, and git keeps tracking it.
#
# Usage: ./install.sh [BIN_DIR]

root="$(cd -P "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
bin="${1:-$HOME/.local/bin}"

# Recognise a module by its engine, not its data: the databases built from
# copyrighted PDFs may legitimately be absent on a fresh clone.
for m in gre-issue digest eslpod; do
  if [ ! -f "$root/$m/paths.py" ]; then
    echo "install.sh: run this from the repository root" >&2
    echo "  missing $m/paths.py" >&2
    exit 1
  fi
done

# The GRE tool is usable straight from a clone because its databases ship with
# it. The other two need `build` first, so their databases are only a warning.
for f in "$root/gre-issue/data/gre_issue_pool.jsonl" \
         "$root/gre-issue/data/gre_issue_essays.jsonl"; do
  if [ ! -f "$f" ]; then
    echo "install.sh: missing ${f#"$root"/}" >&2
    echo "  The GRE practice set is incomplete without it." >&2
    exit 1
  fi
done
[ -f "$root/digest/data/english_digest_articles.jsonl" ] || \
  echo "note: digest/data/english_digest_articles.jsonl absent (run: python3 digest/digest_typing.py build)" >&2
[ -f "$root/eslpod/data/eslpod_articles.jsonl" ] || \
  echo "note: eslpod/data/eslpod_articles.jsonl absent (run: python3 eslpod/eslpod_typing.py build)" >&2

mkdir -p "$bin"

link() {
  chmod +x "$1"
  ln -sf "$1" "$bin/$(basename "$1")"
  echo "Linked: $bin/$(basename "$1") -> $1"
}

# The three typing engines, then the flashcard subproject.
link "$root/gre-issue/bin/gre-issue-practice"
link "$root/digest/bin/digest-practice"
link "$root/eslpod/bin/eslpod-practice"
link "$root/word-practice/bin/word-practice"

case ":$PATH:" in
  *":$bin:"*) ;;
  *)
    echo
    echo "$bin is not on your PATH. Add it to your shell profile:"
    echo "  export PATH=\"$bin:\$PATH\""
    ;;
esac
