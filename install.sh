#!/bin/sh
# Install Forel from source:
#     curl -fsSL https://raw.githubusercontent.com/atharvat80/forel/main/install.sh | sh
# Remove it again, and with --purge its settings, saved plans and caches too:
#     curl -fsSL https://raw.githubusercontent.com/atharvat80/forel/main/install.sh | sh -s -- --uninstall
#     curl -fsSL https://raw.githubusercontent.com/atharvat80/forel/main/install.sh | sh -s -- --uninstall --purge
#
# It clones, builds and cleans up in a temporary folder, and writes only
# PREFIX/lib/forel and the link PREFIX/bin/forel, making PREFIX, lib and bin
# if they are missing. No shell startup file is touched.
#     FOREL_PREFIX  where to install, normally ~/.local
#     FOREL_REPO    the repository to clone, and FOREL_REF the branch or tag
set -eu

# Everything runs from the last line, so half a download runs nothing.
main() {
    [ -n "${HOME:-}" ] || [ -n "${FOREL_PREFIX:-}" ] || die "HOME is not set. Set FOREL_PREFIX."
    prefix=${FOREL_PREFIX:-$HOME/.local}
    case $prefix in /*) ;; *) die "FOREL_PREFIX must be an absolute path." ;; esac
    prefix=${prefix%/}
    # Make and the shell both read the prefix on its way to the install step.
    case $prefix in *[\"\$\`\\]* | *"
"*) die "FOREL_PREFIX must not contain double quotes, backticks, dollar signs, backslashes or line breaks." ;; esac
    remove=0
    settings=0
    for arg in "$@"; do
        case $arg in
            --uninstall) remove=1 ;;
            --purge) remove=1; settings=1 ;;
            -h | --help) usage; exit 0 ;;
            *) usage >&2; exit 2 ;;
        esac
    done
    if [ "$remove" = 0 ]; then install; return; fi
    uninstall
    if [ "$settings" = 1 ]; then purge; fi
}

usage() {
    echo "usage: install.sh [--uninstall [--purge]]"
    echo "  --uninstall   remove the installed files"
    echo "  --purge       remove them and the settings, saved plans and caches"
    echo "  FOREL_PREFIX  where to install, normally ~/.local"
}

die() {
    echo "forel: $*" >&2
    exit 1
}

need() {
    command -v "$1" >/dev/null 2>&1 || die "$1 is missing. $2"
}

install() {
    [ "$(uname -sm)" = "Darwin arm64" ] ||
        die "this installer supports macOS on Apple Silicon, and this is $(uname -sm). See the README to build from source."
    tools="Install the Xcode Command Line Tools: xcode-select --install"
    # Without them git, make and cc are there, but only offer to install them.
    xcode-select -p >/dev/null 2>&1 || die "the Xcode Command Line Tools are missing. Run: xcode-select --install"
    need git "$tools"
    need make "$tools"
    need cc "$tools"
    need codesign "$tools"
    need curl "It comes with macOS."
    need shasum "It comes with macOS."
    need mktemp "It comes with macOS."
    # Better to learn this now than after the build.
    above=$prefix
    while [ ! -e "$above" ] && [ -n "$above" ]; do above=${above%/*}; done
    for folder in "${above:-/}" "$prefix/lib" "$prefix/bin"; do
        if [ -e "$folder" ] && { [ ! -d "$folder" ] || [ ! -w "$folder" ]; }; then
            die "cannot write to $folder. Set FOREL_PREFIX to a folder of your own."
        fi
    done
    repo=${FOREL_REPO:-https://github.com/atharvat80/forel}
    ref=${FOREL_REF:-main}

    tmp=${TMPDIR:-/tmp}
    case $tmp in /*) ;; *) tmp=/tmp ;; esac
    work=$(mktemp -d "${tmp%/}/forel-install.XXXXXX")
    # An installed std-store may be read-only.
    trap 'chmod -R u+rwX "$work" 2>/dev/null || true; rm -rf "$work"' EXIT
    trap 'exit 130' INT
    trap 'exit 143' TERM HUP
    log=$work/install.log
    # The compiler's caches would otherwise go under the home folder, and its
    # locks stay in the temporary folder.
    mkdir "$work/tmp"
    export TMPDIR="$work/tmp" BLOOD_CACHE_DIR="$work/cache" BLOOD_PKG_CACHE="$work/cache/pkgs"
    export GIT_TERMINAL_PROMPT=0
    unset MAKEFLAGS MAKELEVEL MFLAGS BLOOD BLOOD_SEED

    echo "Installing Forel to $prefix"
    step "Fetching Forel" git clone --depth 1 --branch "$ref" "$repo" "$work/forel"
    cd "$work/forel"
    step "Fetching the Blood compiler, about 185 MB" make fetch
    step "Preparing the compiler" make bootstrap
    step "Building, which takes about two minutes" make build
    step "Installing" make install PREFIX="$prefix" DESTDIR=
    cd /

    echo "Installed $prefix/bin/forel"
    case ":${PATH:-}:" in
        *":$prefix/bin:"*) ;;
        *) echo "$prefix/bin is not on your PATH. Add it in your shell's startup file:"
           echo "    export PATH=\"$prefix/bin:\$PATH\"" ;;
    esac
    command -v codex >/dev/null 2>&1 ||
        echo "Forel runs the Codex CLI, which is not on your PATH. See https://github.com/openai/codex"
}

# step TITLE COMMAND...  Its output is shown only when it fails.
step() {
    echo "  $1"
    shift
    if ! "$@" </dev/null >>"$log" 2>&1; then
        echo "forel: \`$*\` failed. The end of its output:" >&2
        tail -n 40 "$log" >&2
        exit 1
    fi
}

# What `make shipped` lists on any host. Nothing else is removed, and neither
# is a folder that still holds something.
uninstall() {
    lib=$prefix/lib/forel
    link=$prefix/bin/forel
    found=0
    if [ -L "$link" ]; then
        case $(readlink "$link") in
            ../lib/forel/forel | "$lib/forel") drop "$link" ;;
            *) echo "Left $link, which links elsewhere" ;;
        esac
    elif [ -e "$link" ]; then
        echo "Left $link, which is not a link to $lib/forel"
    fi
    for file in forel forel-finder forel-spell forel-guard forel-words forel-pets; do
        if [ -e "$lib/$file" ] || [ -L "$lib/$file" ]; then drop "$lib/$file"; fi
    done
    if [ -d "$lib" ]; then
        if rmdir "$lib" 2>/dev/null; then echo "Removed $lib"; found=1; else echo "Left $lib, which holds other files"; fi
    fi
    [ "$found" = 1 ] || echo "Forel is not installed in $prefix"
}

# Settings, saved plans and downloaded word lists, where XDG puts them.
purge() {
    case ${HOME:-} in /*) ;; *) die "HOME is not an absolute path, so there is nothing to look for." ;; esac
    place "${XDG_CONFIG_HOME:-}" .config
    place "${XDG_STATE_HOME:-}" .local/state
    place "${XDG_CACHE_HOME:-}" .cache
}

# place NAMED USUAL  As the app does, a folder from the environment counts
# only as an absolute path.
place() {
    case $1 in /*) folder=${1%/}/forel ;; *) folder=$HOME/$2/forel ;; esac
    if [ -e "$folder" ] || [ -L "$folder" ]; then drop "$folder"; fi
}

drop() {
    rm -rf "$1"
    echo "Removed $1"
    found=1
}

main "$@"
