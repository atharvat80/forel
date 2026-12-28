# The Blood release that builds Forel, for the scripts that source this file.
# README.md names the same version.
blood_version=0.0.25
blood_revision=427981f4d5a53da52eaa1f70b75170bd23c2de46
# SHA-256 of the release archive as it is downloaded, one per platform.
blood_digest_macos_arm64=d480f13c805a11a829297fd5dcc9cb0cef71fbcbbacae87725dd3edaabdbe566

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
