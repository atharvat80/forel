#!/bin/sh
# Install the compiler and its matching std-store without touching the user's PATH.
# The pinned revision is a release, so its archive is used as is. BLOOD_SEED builds from source.
set -eu
cd "$(dirname "$0")/.."
root=$PWD
sh tools/prepare.sh
. "$root/tools/blood.sh"
version=$blood_version
tree=${BLOOD_SOURCE:-$root/.cache/blood}
rev=$(cat pkg/.revision)
target="$root/.build/toolchain"
if [ -x "$target/blood" ] && [ -s "$target/std-store/sysroot.k2" ] &&
   [ "$(cat "$target/.revision" 2>/dev/null || true)" = "$rev" ] && blood_matches "$target/blood"; then
    exit 0
fi
export BLOOD_TOOLCHAIN=local BLOOD_TOOLCHAIN_AUTO=0
mkdir -p "$root/.build"
stage=$(mktemp -d "$root/.build/bootstrap.XXXXXXXX")
mkdir "$stage/toolchain"
if [ -n "${BLOOD_SEED:-}" ]; then
    seed=$(cd "$(dirname "$BLOOD_SEED")" && pwd)/$(basename "$BLOOD_SEED")
    blood_matches "$seed" || { echo "BLOOD_SEED is not Blood $version." >&2; exit 1; }
    export BLOOD_STD_STORE=0 BLOOD_JOBS="${BLOOD_JOBS:-3}"
    mkdir "$stage/tree"
    git -C "$tree" archive "$rev" > "$stage/tree.tar"
    tar -xf "$stage/tree.tar" -C "$stage/tree"
    sh "$stage/tree/tools/stage-bootstrap-ws.sh" "$stage/ws" "$stage/tree"
    cd "$stage/ws"
    "$seed" build blood.drive.main -o ../toolchain/blood
    ../toolchain/blood build --std-store ../toolchain/std-store
    unset BLOOD_STD_STORE
    cd "$root"
else
    archive=${BLOOD_ARCHIVE:-$root/.cache/blood-$version-macos-arm64.tar.gz}
    if [ "$(uname -sm)" != "Darwin arm64" ]; then
        echo "Forel downloads a compiler only for macOS on Apple Silicon, and this is $(uname -sm). Set BLOOD_SEED to a trusted Blood $version compiler for this host to build it from $tree. See README.md." >&2
        rm -rf "$stage"
        exit 1
    fi
    if [ ! -f "$archive" ]; then
        echo "No Blood $version archive at $archive. Run: make fetch" >&2
        rm -rf "$stage"
        exit 1
    fi
    actual=$(shasum -a 256 "$archive" | awk '{print $1}')
    [ "$actual" = "$blood_digest_macos_arm64" ] || { echo 'Unexpected Blood archive. See README.md.' >&2; rm -rf "$stage"; exit 1; }
    tar -xzf "$archive" -C "$stage/toolchain"
    codesign --verify --strict "$stage/toolchain/blood"
fi
blood_matches "$stage/toolchain/blood" || { echo "The new compiler is not Blood $version." >&2; exit 1; }
echo "$rev" > "$stage/toolchain/.revision"
if [ -e "$target" ]; then mv "$target" "$stage/old-toolchain"; fi
mv "$stage/toolchain" "$target"
# An installed std-store may be read-only.
chmod -R u+rwX "$stage"
rm -rf "$stage"
