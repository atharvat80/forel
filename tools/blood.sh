# The Blood release that builds Forel, for the scripts that source this file.
# README.md names the same version.
blood_version=0.0.30
blood_revision=c28f09053cb2fdabfd3bd6ee6aa8222ad3614309
# SHA-256 of the release archive as it is downloaded, one per platform.
blood_digest_macos_arm64=302e8fa1c7cdf15822870f8c4577eb7fd1f4796f06beedba6f545f2ac55007ed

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
