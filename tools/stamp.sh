#!/bin/sh
# stamp.sh BLOOD FILE  Record which compiler and libraries a build uses.
# FILE only changes when they do, so Make can compare its age with a binary.
set -eu
tool=$(command -v "$1") || {
    echo "No Blood compiler at $1. See README.md." >&2
    exit 1
}
folder=$(cd "$(dirname "$tool")" && pwd)
now="$folder/$(basename "$tool")
$("$tool" --version)
$(cksum <"$tool")
$(cat pkg/.revision)"
if [ "$now" != "$(cat "$2" 2>/dev/null || true)" ]; then echo "$now" >"$2"; fi
