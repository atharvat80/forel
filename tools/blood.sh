# The Blood release that builds Forel, for the scripts that source this file.
# README.md names the same version.
blood_version=0.0.26
blood_revision=5e39bf1df33b6f948a10ad29dc8060682bf0233d
# SHA-256 of the release archive as it is downloaded, one per platform.
blood_digest_macos_arm64=d057a989731a975d68da322a5cee546b72dff5a0553ae9a7df0bf3cdbe2bf028

# Whether a compiler is exactly this version. Prints what it says it is.
blood_matches() {
    said=$("$1" --version) || return 1
    echo "$said"
    case "$said" in *"
"*) return 1 ;; esac
    [ "${said%% *}" = blood ] || return 1
    said=${said#blood }
    [ "${said%% *}" = "$blood_version" ]
}
