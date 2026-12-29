// A stand-in for `codex app-server`. It speaks enough of the same protocol for
// Forel to run a turn, but nothing is run and no message leaves the page. All
// it says is written out below.

// The sample conversation changed lines 42 to 46 and 86 of the first one.
const REPO = {
  'src/client.ts': `import { open } from "./transport/retry"
import { decode } from "./transport/parser"

/** One thing that happened, in the order it happened. */
export type Event = {
  id: number
  body: string
}

export type Options = {
  /** Where to pick up. Zero starts from the beginning. */
  cursor?: number
  /** Milliseconds without a beat before the stream counts as dead. */
  patience?: number
  signal?: AbortSignal
}

const PATIENCE = 15_000

let cursor = 0
let beats = 0
let last = 0

/** The last event that was published. */
export function position() {
  return cursor
}

/** Whether anything came in lately. */
export function alive(patience = PATIENCE) {
  return Date.now() - last < patience
}

function beat() {
  beats += 1
  last = Date.now()
}

export async function listen(url: string, publish: (e: Event) => void, options: Options = {}) {
  cursor = options.cursor ?? cursor
  beat()
  const stream = open(url, cursor)
  for await (const event of stream) {
    if (event.id <= cursor) continue
    cursor = event.id
    publish(event)
    beat()
    if (options.signal?.aborted) return
  }
  return resume(url, publish, options)
}

/** Reads what a frame holds, and skips what is only there to keep the line open. */
export function* events(frame: Uint8Array): Generator<Event> {
  for (const part of decode(frame)) {
    if (part.startsWith(":")) {
      beat()
      continue
    }
    const [id, ...body] = part.split("\\n")
    yield { id: Number(id), body: body.join("\\n") }
  }
}

export function stats() {
  return { beats, cursor, quiet: Date.now() - last }
}

export function reset() {
  cursor = 0
  beats = 0
  last = 0
}

async function reconnect(url: string, from: number) {
  const stream = await open(url, from)
  beat()
  return stream
}

/** Opens the stream again, unless somebody asked it to stop. */
async function resume(url: string, publish: (e: Event) => void, options: Options) {
  if (options.signal?.aborted) return
  // The cursor goes along, so the server does not start over.
  return reconnect(url, cursor)
}`,
  'src/transport/retry.ts': `export async function connect(url: string, cursor = 0) {
  for (let wait = 100; ; wait = Math.min(wait * 2, 5000)) {
    try {
      return await open(url, cursor)
    } catch {
      await sleep(wait)
    }
  }
}`,
  'src/transport/parser.ts': `export function* decode(frame: Uint8Array) {
  yield* new TextDecoder().decode(frame).split("\\n\\n")
}`,
  'test/reconnect.ts': `import { beforeEach, expect, test } from "vitest"
import { listen, reset } from "../src/client"
import { disconnectAfter, url } from "./server"

const ids: number[] = []
beforeEach(() => { ids.length = 0; reset() })

test("drops duplicates after sleep", async () => {
  const done = listen(url, (e) => ids.push(e.id), { cursor: 39 })

  await disconnectAfter(41)
  expect(ids).toEqual([40, 41, 42])
  await done
})`,
  'README.md': `# demo

A small event stream that remembers where it was.`,
};

const PATCH = `diff --git a/src/transport/retry.ts b/src/transport/retry.ts
--- a/src/transport/retry.ts
+++ b/src/transport/retry.ts
@@ -1,5 +1,6 @@
-export async function connect(url: string, cursor = 0) {
+export async function connect(url: string, cursor = 0, tries = 8) {
   for (let wait = 100; ; wait = Math.min(wait * 2, 5000)) {
+    if (tries-- === 0) throw new Error("Lost the pulse")
     try {
       return await open(url, cursor)
     } catch {`;

const TREE = `${PATCH}
diff --git a/README.md b/README.md
--- a/README.md
+++ b/README.md
@@ -1,3 +1,3 @@
 # demo
 
-A small event stream.
+A small event stream that remembers where it was.`;

// The tour is one conversation, about a page that a visitor makes with it.
const HI = 'Hi! This is a real terminal. Try saying something to me.';
const NICE = 'Nice. Let me take this opportunity to show you something cool.';
const ASK_NAME = 'First, what’s your name?';
const MET = (name) => `Good to meet you, ${name}! I’d like to make you a small welcome page.

Press **Next**, and I’ll draft a plan for it.`;
const LINES = 'I only know my lines. Press **Next** whenever you’re ready.';
const HELLO = `I should come clean: **I’m not Codex.** I’m a small script on this page that speaks the same protocol. Everything around me is the real Forel.

- \`fix the retry loop\` changes a file
- \`draw it\` replies with a diagram
- \`/side\` opens a second chat next to this one

Install the real thing and this seat goes to someone far more qualified.`;

// What visitors call themselves, without the sentence around it or any Markdown.
export function nameOf(text) {
  const line = text.trim().split('\n')[0].replace(/’/g, "'").replace(/^(hi|hello|hey)( there)?\b[\s,.!]*/i, '');
  const said = line.match(/\b(?:name is|name's|i am|i'm|call me)\s+(.+)/i)?.[1] ?? line.replace(/^(it's|this is)\s+/i, '');
  const bare = said.split(/[,!?;(]|(?<=\p{L}{3})\.\s/u)[0].replace(/\s+here$/i, '');
  return [...bare.replace(/[*_`#<>[\]|\\“”"]/g, '').replace(/[\s.]+$/, '').trim()].slice(0, 24).join('') || 'friend';
}

// The plan asks to be changed: by now the visitor is no stranger.
const STEPS = ['Open with “Hello, stranger”.', 'Say where it was made.', 'Sign it.'];
export const planFor = (name) => `### A welcome page for ${name === 'friend' ? 'you' : name}

${STEPS.map((step, i) => `${i + 1}. ${step}`).join('\n')}`;

// The page that a plan describes. What the script doesn't know goes in as it is.
export function pageFrom(plan, name) {
  // Added lines count with or without a number in front.
  const items = plan.split('\n').map((l) => l.trim().replace(/^(\d+[.)]|[-*])\s*/, '')).filter((l) => l && !l.startsWith('#'));
  const quoted = (item) => item.match(/[“"`]([^”"`]+)[”"`]/)?.[1];
  const bare = (item) => item.replace(/^(open|start|begin) with\s+/i, '').replace(/\.$/, '');
  // The greeting may have lost its quotes, or the words around it.
  const first = items.find((item) => /^((open|start|begin) with|hello|hi|hey|welcome)\b/i.test(item)) ?? (quoted(items[0] ?? '') ? items[0] : undefined);
  const title = first ? quoted(first) ?? bare(first) : `Hello, ${name}`;
  const place = items.find((item) => /^say (where )?it was made\b/i.test(item)), where = place?.match(/made\s+(.+?)\.?$/i)?.[1];
  const signed = items.find((item) => /^sign it\b/i.test(item)), by = signed?.match(/^sign it\s+(?:as |by |with |from )?(.+?)\.?$/i)?.[1];
  const more = items.filter((item) => ![first, place, signed].includes(item));
  const lines = [`# ${title}`, ''];
  if (place) lines.push(where ? `Made ${where}.` : 'Made in a real terminal, on a web page.');
  if (more.length) lines.push(...(lines.at(-1) ? [''] : []), ...more.map((item) => `- ${item}`));
  if (signed) lines.push(...(lines.at(-1) ? [''] : []), `— ${by ? quoted(by) ?? by : 'Forel'}`);
  while (!lines.at(-1)) lines.pop();
  return { title, more, text: lines.join('\n') };
}
const STUB = ['# Hello, world', '', 'Nothing here yet.'];
function pagePatch(text) {
  const now = text.split('\n'), rest = now.slice(1);
  // The empty line under the title stays, if there still is one.
  const kept = rest[0] === '';
  const body = kept ? [`-${STUB[0]}`, `+${now[0]}`, ' ', `-${STUB[2]}`, ...rest.slice(1).map((l) => '+' + l)] : [...STUB.map((l) => '-' + l), ...now.map((l) => '+' + l)];
  return `diff --git a/welcome.md b/welcome.md
--- a/welcome.md
+++ b/welcome.md
@@ -1,${STUB.length} +1,${now.length} @@
${body.join('\n')}`;
}

// What Forel sends for comments on that page: each with its line and what it says.
export const notesIn = (said) => /^Address the following code review feedback\./.test(said)
  ? [...said.matchAll(/^welcome\.md:(\d+) \((new|old)\)[^]*?\nFeedback: ([^]*?)(?=\n\nwelcome\.md:\d+ \(|\n\nAdditional instructions:|$(?![^]))/gm)].map(([, line, side, body]) => ({ at: side === 'new' ? line - 1 : -1, body: body.trim() })) : [];
// Words in quotes take the place of the line, and a line can go. The script
// understands nothing else, so it puts that on the page as it is.
export function revise(text, notes, name) {
  const lines = text.split('\n'), did = [], more = [];
  for (const { at, body } of notes) {
    const words = body.match(/[“"`]([^”"`]+)[”"`]/)?.[1].trim(), mark = lines[at]?.match(/^(#+ |- |— )?/)[0];
    if (words && lines[at]?.trim() && lines[at] !== mark + words) {
      lines[at] = mark + words;
      did.push(`Line ${at + 1} now says “${words}”.`);
    } else if (lines[at]?.trim() && /^(please )?(delete|remove|drop|cut|lose|get rid of)\b/i.test(body)) {
      lines[at] = null;
      did.push(`Line ${at + 1} is gone.`);
    } else more.push(body.replace(/\s+/g, ' '));
  }
  if (more.length) {
    lines.push('', ...more.map((said) => `Reviewed by ${name === 'friend' ? 'a friend' : name}: “${said}”`));
    did.push(`I’m only a script, so I quoted you on the page: “${more[0]}”`);
  }
  return { text: lines.filter((l) => l !== null).join('\n'), did: did.join(' ') };
}
// The whole page as one patch, line by line.
export function patchOf(path, before, after) {
  const a = before.split('\n'), b = after.split('\n'), same = Array.from({ length: a.length + 1 }, () => Array(b.length + 1).fill(0));
  for (let i = a.length - 1; i >= 0; i--) for (let j = b.length - 1; j >= 0; j--) same[i][j] = a[i] === b[j] ? same[i + 1][j + 1] + 1 : Math.max(same[i + 1][j], same[i][j + 1]);
  const out = [];
  for (let i = 0, j = 0; i < a.length || j < b.length;) {
    if (i < a.length && j < b.length && a[i] === b[j]) { out.push(' ' + a[i++]); j++; }
    else if (i < a.length && (j === b.length || same[i + 1][j] >= same[i][j + 1])) out.push('-' + a[i++]);
    else out.push('+' + b[j++]);
  }
  return `diff --git a/${path} b/${path}\n--- a/${path}\n+++ b/${path}\n@@ -1,${a.length} +1,${b.length} @@\n${out.join('\n')}`;
}

// Forel turns these into pictures. A phone gets the one that is taller than wide.
const CHART = () => `Here is a dropped stream, start to finish:

\`\`\`mermaid
${innerWidth < 900 ? `flowchart TD
  A[Stream drops] --> B{Tries left?}
  B -->|yes| C[Reopen]
  B -->|no| D[Flatline]` : `flowchart LR
  A[Stream drops] --> B{Tries left?}
  B -->|yes| C[Wait]
  C --> D[Reopen at the cursor]
  D -->|refused| B
  D -->|open| E([Pulse restored])
  B -->|no| F([Flatline])`}
\`\`\`

Press \`Ctrl-X m\` for a closer look, then \`+\` to zoom in.`;

const DONE = `\`connect\` now gives up after eight tries, and says so. The cursor stays where it was, so a later call picks up without repeating an event.

Nothing was really changed, of course. Press \`Ctrl-X d\` to read the diff anyway.`;

// Conversations from before the page was opened, as pairs of a question and an answer.
const SAVED = {
  relay: ['Fix reconnect handling', 0, [
    ['The activity list sometimes duplicates a command when I wake my Mac. Can you reproduce that in the reconnect path?', 'The retry path reopened the stream at event **40** after the view had already rendered **41**. I moved the cursor outside the retry loop and added a guard before `publish`.'],
  ]],
  notes: ['Draft the release notes', 200, [
    ['Draft the release notes for 0.4', `### demo 0.4

- **Waking up no longer repeats itself.** A dropped stream picks up at the event after the last one you saw.
- **Quicker to come back.** The first retry now waits 100 ms.

Nothing else changes, so there is nothing to migrate.`],
    ['Less proud of ourselves, please', `### demo 0.4

- Fixed duplicate events after sleep.
- The first retry waits 100 ms.`],
  ]],
  slow: ['Find the slow query', 150, [
    ['Something in the history endpoint takes two seconds. Find it?', `It reads every event to find the newest one:

\`\`\`sql
select * from events order by id
\`\`\`

Only the last row is used. With \`order by id desc limit 1\` it can walk the index backwards and stop at once.`],
  ]],
};
const turns = (id) => (SAVED[id]?.[2] ?? []).map(([question, answer], i) => ({
  id: `${id}-${i}`, status: 'completed', error: null, items: [
    { type: 'userMessage', id: `${id}-${i}-q`, content: [{ type: 'text', text: question }] },
    { type: 'agentMessage', id: `${id}-${i}-a`, text: answer },
  ],
}));

// What the agents in the sample conversation were asked, did and found.
const ran = (command, aggregatedOutput, exitCode = 0) => ({ type: 'commandExecution', command, commandActions: [], status: exitCode ? 'failed' : 'completed', aggregatedOutput, exitCode });
const AGENTS = {
  atlas: ['Find every place that moves the event cursor, and say which one runs after a reconnect.', [
    ran("rg -n 'cursor =' src", 'src/client.ts:20:let cursor = 0\nsrc/client.ts:38:  cursor = options.cursor ?? cursor\nsrc/client.ts:43:    cursor = event.id'),
    'Three places so far. Line 38 is the one that runs after a reconnect. I’m checking who calls it without a cursor.',
  ]],
  nova: ['Write a regression test for duplicates after sleep, then run the reconnect tests three times.', [
    { type: 'fileChange', status: 'completed', changes: [{ path: 'test/reconnect.ts', kind: { type: 'update' }, diff: '@@ -9,3 +9,5 @@\n   const done = listen(url, (e) => ids.push(e.id), { cursor: 39 })\n \n+  await disconnectAfter(41)\n+  expect(ids).toEqual([40, 41, 42])\n   await done' }] },
    ran('pnpm test reconnect --repeat 3', 'PASS test/reconnect.ts\n  ✓ drops duplicates after sleep\n  ✓ resumes at the cursor\n  ✓ gives up when told to\nTests: 3 passed, 3 total'),
    '**All three regression tests passed**, three times in a row.\n\n- Event `41` is published once, even when the stream drops right after it.\n- The new test fails without the guard in `client.ts`, so it does catch the bug.',
  ]],
  vega: ['Run the websocket suite against the change.', [
    ran('pnpm test websocket', 'Error: listen EADDRINUSE: address already in use :::4173', 1),
    'The websocket suite needs a free port. Something else is using **4173**, so nothing was tested yet.',
  ]],
};
const work = ([question, items], id) => [
  { type: 'userMessage', id: id + '-q', content: [{ type: 'text', text: question }] },
  ...items.map((item, i) => ({ id: `${id}-${i}`, ...(typeof item === 'string' ? { type: 'agentMessage', text: item } : item) })),
].map((item) => ({ turnId: id, item }));
const sorted = (list, p) => p.sortDirection === 'desc' ? list.reverse() : list;

const ANSWERS = {
  'model/list': () => ({ data: [
    { id: 'gpt-scripted-dummy', model: 'gpt-scripted-dummy', displayName: 'gpt-scripted-dummy', description: 'A small script on this page', isDefault: true, defaultReasoningEffort: 'medium', supportedReasoningEfforts: ['low', 'medium', 'high', 'xhigh'].map((reasoningEffort) => ({ reasoningEffort, description: '' })) },
    { id: 'gpt-scripted-dummy-mini', model: 'gpt-scripted-dummy-mini', displayName: 'gpt-scripted-dummy-mini', description: 'The smaller one', defaultReasoningEffort: 'medium', supportedReasoningEfforts: ['low', 'medium'].map((reasoningEffort) => ({ reasoningEffort, description: '' })) },
  ] }),
  'config/read': () => ({ config: { model_reasoning_summary: 'auto', projects: { '/work/demo': { trust_level: 'trusted' } } }, layers: [{ name: { type: 'user' }, version: 'v1' }] }),
  'config/value/write': () => ({ version: 'v1', status: 'ok' }),
  'config/batchWrite': () => ({ version: 'v1', status: 'ok' }),
  'modelProvider/list': () => ({ data: [{ id: 'openai', name: 'OpenAI' }] }),
  'skills/list': () => ({ data: [{ cwd: '/work/demo', skills: [{ name: 'release-notes', description: 'Write the release notes', path: '/work/demo/skills/release-notes/SKILL.md', enabled: true }] }] }),
  'thread/list': () => ({ data: [
    ...['notes', 'slow'].map((id) => ({ id, name: SAVED[id][0], cwd: '/work/demo', updatedAt: SAVED[id][1], createdAt: SAVED[id][1] - 100 })),
  ] }),
  'account/read': () => ({ account: { type: 'chatgpt', planType: 'business' } }),
  'account/rateLimits/read': () => ({ rateLimits: {
    primary: { usedPercent: 42, windowDurationMins: 300, resetsAt: 5700 },
    secondary: { usedPercent: 63, windowDurationMins: 10080, resetsAt: 260000 },
    credits: { balance: '1,240' },
  } }),
  // One thread, or everything so far.
  'account/usage/read': (p) => p.threadId ? { threadUsage: {
    threadId: p.threadId, estimatedUsageCreditsMicros: 3420000, estimatedUsageUsdMicros: 140000,
    groups: [
      { model: 'gpt-scripted-dummy', reasoningEffort: 'high', speed: 'standard', estimatedUsageCreditsMicros: 2900000, totalTokens: 12100 },
      { model: 'gpt-scripted-dummy', reasoningEffort: 'low', speed: 'fast', estimatedUsageCreditsMicros: 520000, totalTokens: 2626 },
    ],
  } } : {
    summary: { lifetimeTokens: 152000000, peakDailyTokens: 1900000, longestRunningTurnSec: 5460, currentStreakDays: 5, longestStreakDays: 19 },
    dailyUsageBuckets: Array.from({ length: 300 }, (_, i) => ({ startDate: new Date(Date.UTC(2026, 7, 17 + i - 299)).toISOString().slice(0, 10), tokens: ((i * 7919) % 97) * (4000 + i * 60) })),
  },
  'mcpServerStatus/list': () => ({ data: [] }),
  'plugin/installed': () => ({ marketplaces: [] }),
  'plugin/list': () => ({ marketplaces: [] }),
  'app/list': () => ({ data: [] }),
  'hooks/list': () => ({ data: [] }),
  'thread/loaded/list': () => ({ data: [] }),
  'thread/backgroundTerminals/list': () => ({ data: [] }),
  'thread/turns/list': (p) => ({ data: sorted(turns(p.threadId), p) }),
  'thread/items/list': (p) => ({ data: sorted(AGENTS[p.threadId] ? work(AGENTS[p.threadId], p.threadId) : turns(p.threadId).flatMap((t) => t.items.map((item) => ({ turnId: t.id, item }))), p) }),
  'thread/goal/get': () => ({ goal: null }),
};

const local = (path) => path.replace('/work/demo/', '');
const file = (path) => REPO[path] ?? '// This file only exists on your computer.';

export class Codex {
  // `story` is what the visitor made of the tour so far, and `free` is whether
  // this is its last step.
  constructor({ story = {}, free = false, onstory = () => {} } = {}) {
    Object.assign(this, { count: 0, waiting: new Map(), runs: new Map(), story: { ...story }, free, onstory });
  }
  attach(terminal) { this.terminal = terminal; }
  tell(message) { this.terminal.receive(message); }
  pause(ms) { return this.terminal.rest(ms); }
  get busy() { return this.runs.size > 0; }
  read(kind) {
    if (kind === 'files') return ['welcome.md', ...Object.keys(REPO)].join('\n');
    if (kind === 'diff') return this.page ? pagePatch(this.page.text) : TREE;
    return '';
  }
  file(path) { return local(path) === 'welcome.md' ? this.page?.text ?? STUB.join('\n') : file(local(path)); }
  // What only a visitor can add to the story. Scripts repeat what is there.
  learn(what) {
    Object.assign(this.story, what);
    if (this.terminal.touched) this.onstory(what);
  }
  // Codex speaks first, in a turn that nobody asked for.
  async greet() {
    if (!this.home) return;
    const run = { thread: this.home, id: 'turn-' + ++this.count, added: [] };
    this.runs.set(run.thread, run);
    this.note(run.thread, run.id, 'turn/started', { turn: { id: run.id, status: 'inProgress', error: null } });
    await this.pause(500);
    await this.speak(run, 'reply-hi', HI);
    this.greeted = true;
    this.finish(run);
  }
  // Word by word, as a model would.
  async stream(run, method, itemId, words) {
    const list = words.match(/\S+\s*|\s+/g);
    while (list.length && !run.stopped) {
      this.note(run.thread, run.id, method, { itemId, delta: this.terminal.fast ? list.splice(0).join('') : list.shift() });
      await this.pause(22);
    }
  }
  async speak(run, id, text) {
    await this.stream(run, 'item/agentMessage/delta', id, text);
    if (!run.stopped) this.note(run.thread, run.id, 'item/completed', { item: { type: 'agentMessage', id, text } });
  }
  // Puts a question on screen and waits for what is typed there. A message that
  // comes in instead is as good.
  async question(run, id, question) {
    const ask = 'ask-' + ++this.count, answer = new Promise((r) => this.waiting.set(ask, r));
    run.ask = ask;
    this.asking = true;
    this.expecting = false;
    this.asked = performance.now();
    this.tell({ id: ask, method: 'item/tool/requestUserInput', params: { threadId: run.thread, turnId: run.id, itemId: ask, questions: [{ id, question }] } });
    const result = await answer;
    this.asking = false;
    run.ask = null;
    return typeof result === 'string' ? result : result?.answers?.[id]?.answers?.join(' ') ?? '';
  }

  hear(m) {
    if (!m.method) { this.waiting.get(m.id)?.(m.result); this.waiting.delete(m.id); return; }
    if (m.id === undefined) return;
    // Forel sends a request and goes on, so an answer never comes in the same breath.
    this.pause(20).then(() => this.answer(m));
  }
  answer(m) {
    const p = m.params ?? {}, ok = (result) => this.tell({ id: m.id, result });
    if (m.method === 'turn/start') return this.turn(m.id, p);
    if (m.method === 'turn/steer') {
      ok({ turnId: p.expectedTurnId });
      const run = this.runs.get(p.threadId), reply = this.asking && run?.ask && this.waiting.get(run.ask);
      if (!reply) run?.added.push(p.input);
      this.note(p.threadId, p.expectedTurnId, 'item/completed', { item: { type: 'userMessage', id: 'steer' + ++this.count, clientId: p.clientUserMessageId, content: p.input } });
      if (reply) {
        this.waiting.delete(run.ask);
        this.note(run.thread, run.id, 'serverRequest/resolved', { requestId: run.ask });
        reply(p.input.map((part) => part.text ?? '').join(' '));
      }
      return;
    }
    if (m.method === 'turn/interrupt') {
      const run = this.runs.get(p.threadId);
      ok({});
      if (run) {
        run.stopped = true;
        this.asking = false;
        if (this.waiting.delete(run.ask)) this.note(run.thread, run.id, 'serverRequest/resolved', { requestId: run.ask });
        this.finish(run, 'interrupted');
      }
      return;
    }
    if (/^thread\/(start|fork|resume|read)$/.test(m.method)) {
      const old = m.method === 'thread/resume' || m.method === 'thread/read', id = old ? p.threadId : 'thread-' + ++this.count;
      // Whoever starts over before they have met does so in the new thread.
      if (m.method === 'thread/start' && !p.ephemeral && (!this.home || this.greeted && !this.met)) this.home = id;
      const past = p.threadId && !p.excludeTurns && p.includeTurns !== false ? turns(p.threadId) : [];
      const thread = { id, cwd: '/work/demo', name: old ? SAVED[id]?.[0] ?? null : id === this.home ? 'Welcome' : null, turns: past, ephemeral: !!p.ephemeral, status: { type: 'idle' } };
      return ok({ thread, model: 'gpt-scripted-dummy', modelProvider: p.modelProvider || 'OpenAI', cwd: '/work/demo', approvalPolicy: 'on-request', approvalsReviewer: 'user', sandbox: { type: 'workspaceWrite' }, reasoningEffort: 'high' });
    }
    const known = ANSWERS[m.method];
    if (known) return ok(known(p));
    if (/^thread\/(name|unsubscribe|archive|settings|delete|inject_items)/.test(m.method)) return ok({});
    this.tell({ id: m.id, error: { code: -32601, message: 'This page has no Codex to ask' } });
  }

  note(threadId, turnId, method, params) { this.tell({ method, params: { threadId, turnId, ...params } }); }
  finish(run, status = 'completed') {
    if (run.done) return;
    run.done = true;
    this.runs.delete(run.thread);
    this.note(run.thread, run.id, 'turn/completed', { turn: { id: run.id, status, error: null } });
  }

  async turn(id, p) {
    let n = ++this.count;
    const run = { thread: p.threadId, id: 'turn-' + n, added: [] };
    const pause = (ms) => this.pause(ms);
    const say = (method, params) => { if (!run.stopped) this.note(run.thread, run.id, method, params); };
    const turn = { id: run.id, status: 'inProgress', error: null };
    this.runs.set(run.thread, run);
    this.tell({ id, result: { turn } });
    say('turn/started', { turn });
    say('item/completed', { item: { type: 'userMessage', id: 'user-' + n, clientId: p.clientUserMessageId, content: p.input } });
    const said = (p.input ?? []).map((part) => part.text ?? '').join(' '), text = said.toLowerCase();
    const planning = p.collaborationMode?.mode === 'plan', plan = said.match(/^Implement the following plan:\n+([^]+)/)?.[1];
    const notes = this.page ? notesIn(said) : [];
    const stream = (method, itemId, words) => this.stream(run, method, itemId, words);
    const reply = async (words) => {
      await stream('item/agentMessage/delta', 'reply-' + n, words);
      say('item/completed', { item: { type: 'agentMessage', id: 'reply-' + n, text: words } });
    };
    const thought = (words) => say('item/completed', { item: { type: 'reasoning', id: 'why-' + n, summary: ['**Taking its pulse**\n\n' + words] } });
    // What came in meanwhile gets a word too.
    const later = async () => {
      while (run.added.length && !run.stopped) {
        run.added = [];
        n = ++this.count;
        await reply('I saw what you added while I was busy. The real Codex would work it in.');
      }
      this.finish(run);
    };
    const run_command = async (command, output, commandActions = []) => {
      const item = { type: 'commandExecution', id: `cmd-${++this.count}`, command, commandActions, status: 'inProgress' };
      say('item/started', { item });
      await pause(700);
      say('item/completed', { item: { ...item, status: 'completed', aggregatedOutput: output, exitCode: 0 } });
    };

    const edit = async (path, diff) => {
      const changes = [{ path, kind: { type: 'update' }, diff: diff.split('\n').slice(3).join('\n') }];
      say('item/started', { item: { type: 'fileChange', id: 'edit-' + n, status: 'inProgress', changes } });
      await pause(900);
      say('item/completed', { item: { type: 'fileChange', id: 'edit-' + n, status: 'completed', changes } });
      say('turn/diff/updated', { diff });
    };

    // The first thing that anybody says gets the same answer, so it comes at once.
    if (this.greeted && !this.met && run.thread === this.home) {
      this.learn({ said });
      await pause(300);
      await reply(NICE);
      if (run.stopped) return;
      // What is typed from here on is the answer.
      this.expecting = true;
      await pause(400);
      if (run.stopped) { this.expecting = false; return; }
      const name = nameOf(await this.question(run, 'name', ASK_NAME));
      if (run.stopped) return;
      this.met = true;
      this.learn({ name });
      n = ++this.count;
      await pause(300);
      await reply(MET(name));
      return this.finish(run);
    }
    const name = this.story.name ?? 'friend';
    say('item/started', { item: { type: 'reasoning', id: 'why-' + n } });
    // The script knows one bug and how to fix it. Questions are not about that.
    const known = /\b(fix|change|edit|implement|add|retry|test|run|plan|feedback)\b/.test(text) && !/\?\s*$|^(who|what|why|how|when|where|which|is|are|do|does|can|could|should|tell|explain)\b/.test(text);
    await pause(700);
    thought('This thought was written in advance.');

    if (planning) {
      const words = this.story.plan ?? planFor(name);
      await stream('item/plan/delta', 'plan-' + n, words);
      say('item/completed', { item: { type: 'plan', id: 'plan-' + n, text: words } });
    } else if (plan) {
      const changed = plan.trim() !== planFor(name).trim();
      const page = pageFrom(plan, name), { title, more } = page;
      await run_command('cat welcome.md', STUB.join('\n'), [{ type: 'read', name: 'welcome.md', path: '/work/demo/welcome.md' }]);
      if (run.stopped) return;
      await edit('welcome.md', pagePatch(page.text));
      // A turn that was stopped changes nothing, so what it did counts only now.
      if (run.stopped) return;
      this.page = page;
      this.built = true;
      // Comments were about the page that an older plan made.
      if (plan !== this.story.plan) this.learn({ plan, note: undefined, page: undefined });
      await reply(`Done${changed ? ', your way' : ''}. The page opens with “${title}”${more.length ? ` and has what you added: “${more[0]}”` : ''}.${this.free ? '' : `

Press **Next** to see what changed.`}`);
    } else if (notes.length) {
      const before = this.page.text, now = revise(before, notes, name);
      // A later step tells it again, with the first comment for all of them.
      const told = this.story.page && !this.terminal.touched;
      if (told) now.text = this.story.page;
      await run_command('cat welcome.md', before, [{ type: 'read', name: 'welcome.md', path: '/work/demo/welcome.md' }]);
      if (run.stopped) return;
      await edit('welcome.md', patchOf('welcome.md', before, now.text));
      if (run.stopped) return;
      this.page = { ...this.page, text: now.text };
      if (!told) this.learn({ note: notes[0].body, page: now.text });
      this.reviewed = (this.reviewed ?? 0) + 1;
      await reply(`Done. ${now.did}${this.free ? '' : `

Press **Next**, and I’ll draw you something.`}`);
    } else if (/\b(draw|chart|diagram|flow)/.test(text)) {
      await reply(CHART());
    } else if (known && this.free) {
      await run_command("rg -n 'connect|cursor' src", 'src/client.ts:20:let cursor = 0\nsrc/transport/retry.ts:1:export async function connect(url: string, cursor = 0) {', [{ type: 'search', query: 'connect|cursor', path: 'src' }]);
      if (run.stopped) return;
      await edit('src/transport/retry.ts', PATCH);
      await run_command('pnpm test reconnect', 'PASS test/reconnect.ts\n  ✓ gives up after eight tries\n  ✓ drops duplicates after sleep\nTests: 2 passed, 2 total');
      await reply(DONE);
    } else await reply(this.free ? HELLO : LINES);
    return later();
  }
}
