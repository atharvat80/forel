// A stand-in for `codex app-server`. It speaks enough of the same protocol for
// Forel to run a turn, but nothing is run. The replies are written out below,
// except for those to visitors' own messages when there is a model for them.

// Where worker/ is deployed, such as https://forel-replies.example.workers.dev.
// Without an address every reply comes from here, and no message leaves the page.
export const REPLIES = '';

// The reply to a conversation, piece by piece. It has ten seconds to begin.
async function* words(messages, stop) {
  const late = setTimeout(() => stop.abort(), 10000);
  try {
    // Plain text needs no permission first, which saves a request.
    const res = await fetch(REPLIES, { method: 'POST', body: JSON.stringify({ messages }), signal: stop.signal });
    if (!res.ok) throw new Error('replies: ' + res.status);
    for (const reader = res.body.pipeThrough(new TextDecoderStream()).getReader(); ;) {
      const { value, done } = await reader.read();
      if (done) return;
      clearTimeout(late);
      yield value;
    }
  } finally { clearTimeout(late); }
}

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
  'README.md': `# relay

A small event stream that remembers where it was.`,
};

const PATCH = `diff --git a/src/transport/retry.ts b/src/transport/retry.ts
--- a/src/transport/retry.ts
+++ b/src/transport/retry.ts
@@ -1,6 +1,7 @@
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
 # relay
 
-A small event stream.
+A small event stream that remembers where it was.`;

const HELLO = `I should come clean: **I’m not Codex.** I’m a small script on this page that speaks the same protocol. Everything around me is the real Forel.

Some things that get a reaction:

- \`fix the retry loop\` runs a command, and asks you first
- \`draw it\` replies with a diagram
- \`Shift-Tab\`, then any message, drafts a plan you can edit
- \`/side\` opens a second chat next to this one

Install the real thing and this seat goes to someone far more qualified.`;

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

const PLAN = `### Stop retrying forever

1. Give \`connect\` a limit of eight tries.
2. Throw a clear error when they run out.
3. Keep the cursor, so nobody sees an event twice.

### Acceptance

- [ ] The ninth try never happens
- [ ] A short outage still recovers`;

const DONE = `\`connect\` now gives up after eight tries, and says so. The cursor stays where it was, so a later call picks up without repeating an event.

Nothing was really changed, of course. Press \`Ctrl-X d\` to read the diff anyway, and \`c\` on a line to leave a comment.`;

// Conversations from before the page was opened, as pairs of a question and an answer.
const SAVED = {
  relay: ['Fix reconnect handling', 0, [
    ['The activity list sometimes duplicates a command when I wake my Mac. Can you reproduce that in the reconnect path?', 'The retry path reopened the stream at event **40** after the view had already rendered **41**. I moved the cursor outside the retry loop and added a guard before `publish`.'],
  ]],
  notes: ['Draft the release notes', 200, [
    ['Draft the release notes for 0.4', `### relay 0.4

- **Waking up no longer repeats itself.** A dropped stream picks up at the event after the last one you saw.
- **Quicker to come back.** The first retry now waits 100 ms.

Nothing else changes, so there is nothing to migrate.`],
    ['Less proud of ourselves, please', `### relay 0.4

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
    { id: 'gpt-5.4', model: 'gpt-5.4', displayName: 'gpt-5.4', description: 'As seen in the sample', isDefault: true, defaultReasoningEffort: 'medium', supportedReasoningEfforts: ['low', 'medium', 'high', 'xhigh'].map((reasoningEffort) => ({ reasoningEffort, description: '' })) },
    { id: 'gpt-5.4-mini', model: 'gpt-5.4-mini', displayName: 'gpt-5.4-mini', description: 'The smaller one', defaultReasoningEffort: 'medium', supportedReasoningEfforts: ['low', 'medium'].map((reasoningEffort) => ({ reasoningEffort, description: '' })) },
  ] }),
  'config/read': () => ({ config: { model_reasoning_summary: 'auto', projects: { '/work/relay': { trust_level: 'trusted' } } }, layers: [{ name: { type: 'user' }, version: 'v1' }] }),
  'config/value/write': () => ({ version: 'v1', status: 'ok' }),
  'config/batchWrite': () => ({ version: 'v1', status: 'ok' }),
  'modelProvider/list': () => ({ data: [{ id: 'openai', name: 'OpenAI' }] }),
  'skills/list': () => ({ data: [{ cwd: '/work/relay', skills: [{ name: 'release-notes', description: 'Write the release notes', path: '/work/relay/skills/release-notes/SKILL.md', enabled: true }] }] }),
  'thread/list': () => ({ data: [
    ...['notes', 'slow'].map((id) => ({ id, name: SAVED[id][0], cwd: '/work/relay', updatedAt: SAVED[id][1], createdAt: SAVED[id][1] - 100 })),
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
      { model: 'gpt-5.4', reasoningEffort: 'high', speed: 'standard', estimatedUsageCreditsMicros: 2900000, totalTokens: 12100 },
      { model: 'gpt-5.4', reasoningEffort: 'low', speed: 'fast', estimatedUsageCreditsMicros: 520000, totalTokens: 2626 },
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

export const file = (path) => REPO[path.replace('/work/relay/', '')] ?? '// This file only exists on your computer.';

export class Codex {
  // `lines` are the messages that the page itself writes.
  constructor(lines = new Set()) { Object.assign(this, { count: 0, waiting: new Map(), runs: new Map(), past: new Map(), lines }); }
  attach(terminal) { this.terminal = terminal; }
  tell(message) { this.terminal.receive(message); }
  pause(ms) { return this.terminal.rest(ms); }
  get busy() { return this.runs.size > 0; }
  read(kind) {
    if (kind === 'files') return Object.keys(REPO).join('\n');
    if (kind === 'diff') return TREE;
    return '';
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
      this.runs.get(p.threadId)?.added.push(p.input);
      this.note(p.threadId, p.expectedTurnId, 'item/completed', { item: { type: 'userMessage', id: 'steer' + ++this.count, clientId: p.clientUserMessageId, content: p.input } });
      return;
    }
    if (m.method === 'turn/interrupt') {
      const run = this.runs.get(p.threadId);
      ok({});
      if (run) {
        run.stopped = true;
        run.stop?.abort();
        if (this.waiting.delete(run.ask)) this.note(run.thread, run.id, 'serverRequest/resolved', { requestId: run.ask });
        this.finish(run, 'interrupted');
      }
      return;
    }
    if (/^thread\/(start|fork|resume|read)$/.test(m.method)) {
      const old = m.method === 'thread/resume' || m.method === 'thread/read', id = old ? p.threadId : 'thread-' + ++this.count;
      const past = p.threadId && !p.excludeTurns && p.includeTurns !== false ? turns(p.threadId) : [];
      const thread = { id, cwd: '/work/relay', name: old ? SAVED[id]?.[0] ?? null : null, turns: past, ephemeral: !!p.ephemeral, status: { type: 'idle' } };
      return ok({ thread, model: 'gpt-5.4', modelProvider: p.modelProvider || 'OpenAI', cwd: '/work/relay', approvalPolicy: 'on-request', approvalsReviewer: 'user', sandbox: { type: 'workspaceWrite' }, reasoningEffort: 'high' });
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
    const past = this.past.get(run.thread) ?? (SAVED[run.thread]?.[2] ?? []).slice(-1).flat().map((content, i) => ({ role: i ? 'assistant' : 'user', content }));
    this.past.set(run.thread, past);
    // The two take turns, also after a reply that never came.
    const keep = (role, content) => { if (past.at(-1)?.role === role) past.at(-1).content += '\n' + content; else past.push({ role, content }); };
    keep('user', said);
    // What visitors write themselves goes to the model, if there is one.
    const able = () => REPLIES && !this.resting && this.terminal.touched;
    let own = able() && !this.lines.has(said);
    const stream = async (method, itemId, words) => {
      const list = words.match(/\S+\s*|\s+/g);
      while (list.length && !run.stopped) {
        say(method, { itemId, delta: this.terminal.fast ? list.splice(0).join('') : list.shift() });
        await pause(22);
      }
    };
    const finished = (text) => {
      keep('assistant', text);
      say('item/completed', { item: { type: 'agentMessage', id: 'reply-' + n, text } });
    };
    const reply = async (words) => {
      await stream('item/agentMessage/delta', 'reply-' + n, words);
      finished(words);
    };
    const thought = (words) => say('item/completed', { item: { type: 'reasoning', id: 'why-' + n, summary: ['**Taking its pulse**\n\n' + words] } });
    // Answers whether the model had anything to say.
    const think = async () => {
      let text = '';
      run.stop = new AbortController();
      const recent = past.slice(-5).map(({ role, content }) => ({ role, content: content.slice(0, 600) }));
      if (recent[0].role === 'assistant') recent.shift();
      try {
        for await (const delta of words(recent, run.stop)) {
          if (!text) thought('A small model on Cloudflare is answering, not Codex.');
          text += delta;
          say('item/agentMessage/delta', { itemId: 'reply-' + n, delta });
        }
      } catch (error) {
        // Its free allowance is for a day, so there is no point in asking again soon.
        if (/503/.test(error.message)) this.resting = true;
      }
      if (text) finished(text);
      return !!text;
    };
    // What came in meanwhile gets a word too.
    const later = async () => {
      while (run.added.length && !run.stopped) {
        keep('user', run.added.splice(0).flat().map((part) => part.text ?? '').join('\n'));
        n = ++this.count;
        if (able()) say('item/started', { item: { type: 'reasoning', id: 'why-' + n } });
        if (!able() || !await think() && !run.stopped) await reply('I saw what you added while I was busy. The real Codex would work it in. I only know my lines.');
      }
      this.finish(run);
    };
    const run_command = async (command, output, commandActions) => {
      const item = { type: 'commandExecution', id: `cmd-${++this.count}`, command, commandActions, status: 'inProgress' };
      say('item/started', { item });
      await pause(700);
      say('item/completed', { item: { ...item, status: 'completed', aggregatedOutput: output, exitCode: 0 } });
    };

    say('item/started', { item: { type: 'reasoning', id: 'why-' + n } });
    const planning = p.collaborationMode?.mode === 'plan';
    // The script knows one bug and how to fix it. Questions about it are the model's.
    const known = /\b(fix|change|edit|implement|add|retry|test|run|plan|feedback)\b/.test(text);
    if (planning || known && /\b(retr|reconnect|feedback|comment)/.test(text) && !/\?\s*$|^(who|what|why|how|when|where|which|is|are|do|does|can|could|should|tell|explain)\b/.test(text)) own = false;
    if (own && (await think() || run.stopped)) return later();
    if (!own) await pause(900);
    thought(own ? 'The model that answers here is resting, so this was written in advance.' : 'This thought was written in advance.');

    if (planning) {
      await run_command('sed -n 1,9p src/transport/retry.ts', file('src/transport/retry.ts'), [{ type: 'read', name: 'retry.ts', path: '/work/relay/src/transport/retry.ts' }]);
      await stream('item/plan/delta', 'plan-' + n, PLAN);
      say('item/completed', { item: { type: 'plan', id: 'plan-' + n, text: PLAN } });
    } else if (/\b(draw|chart|diagram|flow)/.test(text)) {
      await reply(CHART());
    } else if (known) {
      await run_command("rg -n 'connect|cursor' src", 'src/client.ts:20:let cursor = 0\nsrc/transport/retry.ts:1:export async function connect(url: string, cursor = 0) {', [{ type: 'search', query: 'connect|cursor', path: 'src' }]);
      if (run.stopped) return;
      const ask = 'ask-' + n, answer = new Promise((r) => this.waiting.set(ask, r));
      const command = 'pnpm test reconnect';
      say('item/started', { item: { type: 'commandExecution', id: 'test-' + n, command, status: 'inProgress' } });
      this.tell({ id: ask, method: 'item/commandExecution/requestApproval', params: { threadId: run.thread, turnId: run.id, itemId: 'test-' + n, command, cwd: '/work/relay', reason: 'The tests open a local port, which the sandbox blocks.', startedAtMs: 0, availableDecisions: ['accept', 'acceptForSession', 'decline', 'cancel'] } });
      run.ask = ask;
      const { decision } = (await answer) ?? {};
      if (run.stopped) return;
      this.note(run.thread, run.id, 'serverRequest/resolved', { requestId: ask });
      if (!/^accept/.test(decision ?? '')) {
        say('item/completed', { item: { type: 'commandExecution', id: 'test-' + n, command, status: 'declined' } });
        if (decision === 'cancel') return this.finish(run, 'interrupted');
        await reply('Fair enough. Nothing was run, and nothing would have been anyway.');
        return this.finish(run);
      }
      await pause(900);
      say('item/completed', { item: { type: 'commandExecution', id: 'test-' + n, command, status: 'completed', exitCode: 0, aggregatedOutput: 'PASS reconnect.spec.ts\n  ✓ gives up after eight tries\n  ✓ drops duplicates after sleep\nTests: 2 passed, 2 total' } });
      const changes = [{ path: 'src/transport/retry.ts', kind: { type: 'update' }, diff: PATCH.split('\n').slice(3).join('\n') }];
      say('item/started', { item: { type: 'fileChange', id: 'edit-' + n, status: 'inProgress', changes } });
      await pause(1200);
      say('item/completed', { item: { type: 'fileChange', id: 'edit-' + n, status: 'completed', changes } });
      say('turn/diff/updated', { diff: PATCH });
      await reply(DONE);
    } else await reply(HELLO);
    return later();
  }
}
