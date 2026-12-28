#!/bin/sh
# Download what a build needs and nothing else does: the Blood sources at the
# pinned release, and its compiler for Apple Silicon. Does nothing when both
# are here. bootstrap.sh checks the archive again before using it.
set -eu
cd "$(dirname "$0")/.."
root=$PWD
. "$root/tools/blood.sh"
version=$blood_version
url=https://github.com/anomalyco/blood
tree=${BLOOD_SOURCE:-$root/.cache/blood}
archive=${BLOOD_ARCHIVE:-$root/.cache/blood-$version-macos-arm64.tar.gz}

if [ ! -e "$tree" ]; then
    mkdir -p "$(dirname "$tree")"
    echo "Fetching the Blood $version sources"
    # The builds read it with git archive, so no files are checked out.
    git clone -q --depth 1 --no-checkout --branch "v$version" "$url" "$tree"
elif ! git -C "$tree" cat-file -e "$blood_revision^{commit}" 2>/dev/null; then
    echo "Fetching the Blood $version sources"
    # A full clone stays full.
    if [ "$(git -C "$tree" rev-parse --is-shallow-repository)" = true ]; then
        git -C "$tree" fetch -q --depth 1 "$url" tag "v$version" --no-tags
    else
        git -C "$tree" fetch -q "$url" tag "v$version" --no-tags
    fi
fi
git -C "$tree" cat-file -e "$blood_revision^{commit}" 2>/dev/null || {
    echo "$tree has no Blood v$version at $blood_revision." >&2
    exit 1
}

# Other hosts build the compiler from the sources. See bootstrap.sh.
if [ "$(uname -sm)" = "Darwin arm64" ] && [ ! -f "$archive" ]; then
    mkdir -p "$(dirname "$archive")"
    part=$(mktemp "$archive.XXXXXX")
    trap 'rm -f "$part"' EXIT
    trap 'exit 1' INT TERM HUP
    echo "Fetching the Blood $version compiler, about 130 MB"
    curl -fsSL -o "$part" "$url/releases/download/v$version/blood-$version-macos-arm64.tar.gz"
    actual=$(shasum -a 256 "$part" | awk '{print $1}')
    [ "$actual" = "$blood_digest_macos_arm64" ] || { echo 'Unexpected Blood archive.' >&2; exit 1; }
    mv "$part" "$archive"
fi
