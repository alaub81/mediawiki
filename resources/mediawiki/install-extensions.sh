#!/bin/sh
# Install only the explicitly selected branch, release tag or commit.
set -eu
if [ "$#" -lt 4 ]; then
  echo "Usage: install-extensions.sh MANIFEST DIRECTORY RECEIPT EXTENSION [...]" >&2
  exit 2
fi
manifest=$1
directory=$2
receipt=$3
shift 3
: > "$receipt"
for extension in "$@"; do
  case "$extension" in
    ''|*[!A-Za-z0-9_]*) echo "Invalid extension: $extension" >&2; exit 1 ;;
  esac
  row=$(awk -v name="$extension" '$1 == name { print; count++ } END { if (count != 1) exit 1 }' "$manifest") || {
    echo "Expected exactly one source for $extension" >&2
    exit 1
  }
  read -r name repository strategy ref commit <<EOF
$row
EOF
  case "$strategy" in
    branch) target="refs/heads/$ref" ;;
    tag) target="refs/tags/$ref" ;;
    commit)
      case "$commit" in
        ''|*[!a-f0-9]*) echo "Invalid commit for $name" >&2; exit 1 ;;
      esac
      [ "${#commit}" -eq 40 ] || { echo "Expected full commit for $name" >&2; exit 1; }
      target=$commit
      ;;
    *) echo "Unknown source strategy for $name: $strategy" >&2; exit 1 ;;
  esac
  destination="$directory/$name"
  mkdir -p "$destination"
  git init -q "$destination"
  git -C "$destination" fetch --quiet --depth=1 "$repository" "$target"
  git -C "$destination" checkout --detach --quiet FETCH_HEAD
  actual=$(git -C "$destination" rev-parse HEAD)
  if [ "$strategy" = commit ] && [ "$actual" != "$commit" ]; then
    echo "Commit mismatch for $name" >&2
    exit 1
  fi
  printf '%s %s\n' "$name" "$actual" >> "$receipt"
  printf 'Installed %s: %s %s at %s\n' "$name" "$strategy" "$ref" "$actual"
done
