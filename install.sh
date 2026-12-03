#!/usr/bin/env bash
set -euo pipefail

# Link the launchers into ~/.local/bin (or $1).
#
# The launchers live in bin/ and resolve their own location with readlink -f,
# so these are symlinks rather than copies: editing the file in the repository
# is what you are editing, and git keeps tracking it.
#
# Usage: ./install.sh [BIN_DIR]

root="$(cd -P "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
bin="${1:-$HOME/.local/bin}"

if [ ! -f "$root/paths.py" ]; then
  echo "install.sh: run this from the repository root" >&2
  exit 1
fi

# The GRE tool is usable straight from a clone because its databases ship with
# it. The other two need `build` first, so their databases are only a warning.
for f in "$root/data/gre_issue_pool.jsonl" "$root/data/gre_issue_essays.jsonl"; do
  if [ ! -f "$f" ]; then
    echo "install.sh: missing ${f#"$root"/}" >&2
    echo "  The GRE practice set is incomplete without it." >&2
    exit 1
  fi
done
[ -f "$root/data/english_digest_articles.jsonl" ] || \
  echo "note: data/english_digest_articles.jsonl absent (run: python3 digest_typing.py build)" >&2
[ -f "$root/data/eslpod_articles.jsonl" ] || \
  echo "note: data/eslpod_articles.jsonl absent (run: python3 eslpod_typing.py build)" >&2

mkdir -p "$bin"
for launcher in gre-issue-practice digest-practice eslpod-practice; do
  chmod +x "$root/bin/$launcher"
  ln -sf "$root/bin/$launcher" "$bin/$launcher"
  echo "Linked: $bin/$launcher -> $root/bin/$launcher"
done

# word-practice is a subproject: its launcher lives beside its deck and engine.
chmod +x "$root/word-practice/bin/word-practice"
ln -sf "$root/word-practice/bin/word-practice" "$bin/word-practice"
echo "Linked: $bin/word-practice -> $root/word-practice/bin/word-practice"

case ":$PATH:" in
  *":$bin:"*) ;;
  *)
    echo
    echo "$bin is not on your PATH. Add it to your shell profile:"
    echo "  export PATH=\"$bin:\$PATH\""
    ;;
esac
