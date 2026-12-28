#!/bin/sh
# Resolve the compiler and its libraries together. No implicit downloads.
set -eu
cd "$(dirname "$0")/.."
root="$PWD"
tree="${BLOOD_SOURCE:-$root/.cache/blood}"
. "$root/tools/blood.sh"
rev=$blood_revision
cd "$tree"
git cat-file -e "$rev^{commit}" 2>/dev/null || {
    echo "Blood v$blood_version is missing from $tree. Run: make fetch" >&2
    exit 1
}
# workspace.blood names the libraries. bfd is an app there and a package here.
members=$(tr -s ' ,[]' '\n\n\n\n' <"$root/workspace.blood" | sed -n 's|^"pkg/\([a-z0-9/_-]*\)"$|\1|p')
[ -n "$members" ] || { echo "workspace.blood names no pkg members." >&2; exit 1; }
paths=
fresh=1
for member in $members; do
    [ -e "$root/pkg/$member/package.blood" ] || fresh=0
    case $member in bfd) paths="$paths apps/bfd" ;; *) paths="$paths pkg/$member" ;; esac
done
if [ "$fresh" = 0 ] || [ "$(cat "$root/pkg/.revision" 2>/dev/null || true)" != "$rev" ]; then
    mkdir -p "$root/.build"
    stage=$(mktemp -d "$root/.build/libs.XXXXXX")
    # shellcheck disable=SC2086
    git archive "$rev" $paths >"$stage/packages.tar"
    tar -xf "$stage/packages.tar" -C "$stage"
    mv "$stage/apps/bfd" "$stage/pkg/bfd"
    echo "$rev" >"$stage/pkg/.revision"
    if [ -d "$root/pkg" ]; then
        test -f "$root/pkg/.revision" || { echo "Refusing to replace an unmanaged pkg directory" >&2; exit 1; }
        mv "$root/pkg" "$stage/previous"
    fi
    mv "$stage/pkg" "$root/pkg"
    rm -rf "$stage"
fi
