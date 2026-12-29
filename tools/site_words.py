"""Write site/words.txt, the list that the website checks spelling with.

English comes from SCOWL and developer terms from packages/terminal/words.
Groups are separated by an empty line. The most common words come first, and
the last group has the developer terms.
"""

import hashlib
import io
import json
import re
import tarfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCOWL = "https://registry.npmjs.org/wordlist-english/-/wordlist-english-1.2.1.tgz"
SHA256 = "478eb732b831172d8212d26628fab33df08585b821fcfffa871760e060c76432"
LEVELS = [[10], [20], [35], [40, 50], [55, 60]]
# Words, but far more often a missing apostrophe.
UNLIKELY = {"cant", "wont"}


def english(archive):
    for levels in LEVELS:
        words = set()
        for level in levels:
            for kind in ("english", "american", "british"):
                file = archive.extractfile(f"package/{kind}-words-{level}.json")
                words |= {word.lower() for word in json.load(file)}
        yield words - UNLIKELY


def terms():
    """The same reading of these files as add_terms in packages/terminal."""
    words = set()
    for path in (ROOT / "packages/terminal/words").glob("*.txt"):
        for line in path.read_text().splitlines():
            for raw in line.split("#")[0].split():
                if raw[0] in "!~":
                    continue
                parts = re.sub(r"[*+]", "", raw).split("-")
                words |= {p.lower() for p in parts if re.fullmatch(r"[A-Za-z]{3,40}", p)}
    return words


def main():
    with urllib.request.urlopen(SCOWL, timeout=30) as reply:
        data = reply.read()
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise SystemExit("wordlist-english is not the file it used to be")
    seen, groups = set(), []
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        for words in [*english(archive), terms()]:
            groups.append("\n".join(sorted(words - seen)))
            seen |= words
        scowl = archive.extractfile("package/Copyright").read().decode()
    (ROOT / "site/words.txt").write_text("\n\n".join(groups) + "\n")
    cspell = (ROOT / "packages/terminal/words/LICENSE").read_text()
    cspell = cspell.replace("The word lists in this directory come", "The developer terms in words.txt come")
    cspell = cspell.replace(", unmodified.", ", merged and in lower case.")
    note = (
        "The English words in words.txt come from SCOWL, by way of the npm package\nwordlist-english. Its notice:\n\n"
    )
    (ROOT / "site/words-license.txt").write_text(note + scowl.strip() + "\n\n----\n\n" + cspell)
    print(f"{len(seen)} words")


if __name__ == "__main__":
    main()
