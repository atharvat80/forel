#!/bin/sh
# stage.sh SOURCE TARGET  Make TARGET an exact copy of the folder SOURCE.
# It is replaced as a whole, so it never misses or keeps a single file. The
# copy it replaces moves to .build/replaced, which keeps the latest of each.
set -eu
if diff -r "$1" "$2" >/dev/null 2>&1; then exit 0; fi
mkdir -p .build/replaced
kept=.build/replaced/$(basename "$2")
next=$(mktemp -d .build/replaced/XXXXXX)
cp -R "$1" "$next/new"
if [ -e "$2" ]; then
    rm -rf "$kept"
    mv "$2" "$kept"
fi
mv "$next/new" "$2"
rmdir "$next"
