// Checks writing in Forel's place. Forel uses the Mac's own checker, which a
// page can't reach: this knows a list of words and a few rules. Which text to
// check, the marks and the list of fixes are Forel's. It runs in a worker, since
// a search takes longer than a frame.

const enc = new TextEncoder();
const SHORT = `don't doesn't didn't isn't aren't wasn't weren't hasn't haven't hadn't won't wouldn't can't couldn't
  shouldn't mustn't needn't i'm i'll i've i'd you're you'll you've we're we've we'll they're they've they'll it's
  that's there's what's who's let's he's she's`.split(/\s+/);
const NAMES = `monday tuesday wednesday thursday friday saturday sunday january february march april may june july
  august september october november december english american british european codex openai github forel ghostty`.split(/\s+/);

let ranks;
// The search for a word goes through the whole list, so it happens once.
const guessed = new Map();
async function load() {
  // The same version as this file.
  const res = await fetch(new URL('words.txt' + new URL(import.meta.url).search, import.meta.url));
  if (!res.ok) throw new Error('words.txt: ' + res.status);
  const known = new Map();
  (await res.text()).trim().split('\n\n').forEach((group, rank) => { for (const word of group.split('\n')) known.set(word, rank); });
  for (const word of SHORT) known.set(word, 0);
  for (const word of NAMES) if (!known.has(word)) known.set(word, 3);
  return known;
}

// Edits between two words, where swapped neighbours count as one. Anything
// above `most` is as good as infinite.
function distance(a, b, most) {
  let before = [], last = Array.from({ length: b.length + 1 }, (_, j) => j);
  for (let i = 1; i <= a.length; i++) {
    const row = [i];
    let least = i;
    for (let j = 1; j <= b.length; j++) {
      const same = a[i - 1] === b[j - 1];
      let n = Math.min(last[j] + 1, row[j - 1] + 1, last[j - 1] + (same ? 0 : 1));
      if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) n = Math.min(n, before[j - 2] + 1);
      row[j] = n;
      least = Math.min(least, n);
    }
    if (least > most) return Infinity;
    before = last;
    last = row;
  }
  return last[b.length];
}
const sorted = (word) => [...word].sort().join('');
const bare = (word) => word.replace(/(.)\1/g, '$1');

function guess(word) {
  let found = guessed.get(word);
  if (!found) {
    if (guessed.size >= 2000) guessed.clear();
    guessed.set(word, found = search(word));
  }
  return [...found];
}
function search(word) {
  const low = word.toLowerCase().replace('’', "'"), most = low.length < 5 ? 1 : 2, letters = sorted(low), found = [];
  for (const [other, rank] of ranks) {
    if (Math.abs(other.length - low.length) > most || other.length < 2) continue;
    const n = distance(low, other, most);
    if (n > most) continue;
    // Slips of the fingers come before other words that happen to be close.
    const slip = letters === sorted(other) || bare(low) === bare(other) || low === other.replace("'", '');
    found.push([n * 3 + rank * 0.8 + (low[0] === other[0] ? 0 : 2) - (slip ? 2 : 0), other]);
  }
  // Two words that lost their space.
  for (let i = 1; i < low.length; i++) {
    const a = low.slice(0, i), b = low.slice(i);
    if ((a.length > 1 || a === 'a') && b.length > 2 && ranks.get(a) <= 1 && ranks.get(b) <= 1) found.push([3.4, `${a} ${b}`]);
  }
  const upper = /^\p{Lu}/u.test(word);
  return found.sort((a, b) => a[0] - b[0]).slice(0, 5).map(([, w]) => w.replace(/^i(?=')/, 'I')).map((w) => upper ? w[0].toUpperCase() + w.slice(1) : w);
}

const has = (word) => {
  const low = word.toLowerCase().replace('’', "'");
  return ranks.has(low) || low.endsWith("'s") && has(low.slice(0, -2)) || low.length > 4 && low.endsWith('s') && ranks.get(low.slice(0, -1)) === 5;
};

// Each rule: what it looks for, what it says about it and what to put there.
const RULES = [
  [/\b(\p{L}+)[ \t]+\1\b/giu, 'This word is here twice', (m) => !/^(that|had|bye|very|no)$/i.test(m[1]) && [m[1]]],
  [/\b(could|should|would|must|might) of\b/gi, 'Did you mean “have”?', (m) => [`${m[1]} have`]],
  [/\bi\b(?!\.)/g, 'The word “I” is a capital', () => ['I']],
  [/\ba ([aeio]\p{L}+)/giu, 'Use “an” before a vowel sound', (m) => !/^(one|once|eu|use)/i.test(m[1]) && [`${m[0][0]}n ${m[1]}`]],
  [/\ban ([bcdfgjklmnpqrstvwyz]\p{Ll}+)/giu, 'Use “a” before a consonant sound', (m) => ranks.get(m[1].toLowerCase()) < 5 && [`${m[0][0]} ${m[1]}`]],
  [/\b(its) (a|an|the|not|been|going|too)\b/gi, 'Did you mean “it is”?', (m) => [`${m[1].slice(0, 2)}'s ${m[2]}`]],
];

export async function answer({ op, text, language }) {
  if (language && !language.startsWith('en')) return { source: 'Unavailable' };
  try { ranks ??= await load(); } catch (error) { console.error(error); return { source: 'Unavailable' }; }
  if (op === 'suggest') return { source: 'Page', issues: [{ word: text, offset: 0, guesses: guess(text), ready: true }] };
  // Forel counts in bytes.
  const at = (i) => enc.encode(text.slice(0, i)).length;
  const issues = [];
  for (const m of text.matchAll(/\p{L}+(?:['’]\p{L}+)*/gu)) {
    const [word] = m;
    if (word.length < 3 || word.length > 26 || /[^a-z'’]/i.test(word) || has(word)) continue;
    // A capital in the middle of a sentence is a name. At its start it could be both.
    if (/^[A-Z]/.test(word)) {
      const [near] = /(^|[.!?:\n]\s*)$/.test(text.slice(0, m.index)) ? guess(word) : [];
      if (!near || word === word.toUpperCase() || ranks.get(near.toLowerCase()) > 1) continue;
    }
    issues.push({ from: m.index, word });
  }
  const wrong = [...issues];
  for (const [pattern, message, fix] of RULES) for (const m of text.matchAll(pattern)) {
    const guesses = fix(m), from = m.index, to = from + m[0].length;
    if (guesses && !wrong.some((w) => w.from < to && from < w.from + w.word.length)) issues.push({ from, word: m[0], grammar: true, message, guesses, ready: true });
  }
  issues.sort((a, b) => a.from - b.from);
  let end = 0;
  const apart = issues.filter((one) => one.from >= end && (end = one.from + one.word.length));
  return { source: 'Page', issues: apart.slice(0, 64).map(({ from, ...one }) => ({ ...one, offset: at(from) })) };
}

if (globalThis.WorkerGlobalScope && globalThis instanceof WorkerGlobalScope) {
  addEventListener('message', async ({ data: { id, request } }) => {
    postMessage({ id, result: await answer(request).catch(() => ({ source: 'Unavailable' })) });
  });
}
