#!/bin/sh
# install.sh PREFIX FILE...  Copy a build from .build into PREFIX/lib/forel and
# link PREFIX/bin/forel to it. The folder is replaced as a whole, so an upgrade
# leaves nothing of the copy before it and a failure leaves that copy alone.
set -eu
cd "$(dirname "$0")/.."
prefix=$1
shift
case $prefix in /*) ;; *) echo "PREFIX must be an absolute path." >&2; exit 1 ;; esac
for file in "$@"; do
    [ -e ".build/$file" ] || { echo "No .build/$file. Run: make build" >&2; exit 1; }
done
lib=$prefix/lib/forel
link=$prefix/bin/forel
# Only a link of ours is replaced, and nothing changes unless both folders can be written.
if [ -L "$link" ]; then
    case $(readlink "$link") in
        ../lib/forel/forel | "$lib/forel") ;;
        *) echo "$link links elsewhere. Remove it first." >&2; exit 1 ;;
    esac
elif [ -e "$link" ]; then
    echo "$link is not a link to Forel. Remove it first." >&2
    exit 1
fi
mkdir -p "$prefix/lib" "$prefix/bin"
for folder in "$prefix/lib" "$prefix/bin"; do
    [ -w "$folder" ] || { echo "Cannot write to $folder." >&2; exit 1; }
done
stage=$(mktemp -d "$prefix/lib/forel.XXXXXX")
trap 'rm -rf "$stage"' EXIT
trap 'exit 1' INT TERM HUP
mkdir "$stage/new"
for file in "$@"; do cp -R ".build/$file" "$stage/new/$file"; done
chmod -R u+rwX,go+rX,go-w "$stage/new"
if [ -e "$lib" ] || [ -L "$lib" ]; then mv "$lib" "$stage/old"; fi
mv "$stage/new" "$lib"
# The app resolves the link, and so finds the files beside it.
rm -f "$link"
ln -s ../lib/forel/forel "$link"
