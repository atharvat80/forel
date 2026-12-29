// The website's own scripts with its own forel.wasm, and stand-ins for what only
// a browser has. Run `make site` first: node tests/site_bridge.mjs [forel.wasm]
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';

const site = new URL('../site/', import.meta.url);
const bundle = process.argv[2] ?? new URL('forel.wasm', site);

class Watcher { observe() {} disconnect() {} }
const painter = () => new Proxy({}, { get: (own, key) => own[key] ?? (() => {}), set: (own, key, value) => { own[key] = value; return true; } });
const element = () => ({
  style: {}, clientWidth: 800, addEventListener() {}, blur() {}, focus() {}, getAnimations: () => [], animate() {},
  classList: { add() {}, remove() {} }, getContext: painter,
});
Object.assign(globalThis, {
  matchMedia: () => ({ matches: true }), devicePixelRatio: 1, innerWidth: 1200, window: globalThis,
  IntersectionObserver: Watcher, addEventListener() {}, Image: class { addEventListener() {} },
  requestAnimationFrame: (run) => setTimeout(() => run(performance.now())), cancelAnimationFrame: clearTimeout,
  document: { fonts: { load: async () => {} }, activeElement: null },
});
const online = globalThis.fetch;
globalThis.fetch = async (url, ...more) => new URL(url).protocol === 'file:' ? new Response(await readFile(new URL(new URL(url).pathname, 'file://'))) : online(url, ...more);
globalThis.forelModule = Promise.resolve(new Response(await readFile(bundle)));

const { load, Terminal } = await import(new URL('terminal.js', site));
const { Codex, planFor } = await import(new URL('codex.js', site));
const spelling = await import(new URL('spelling.js', site));

const ESC = '\x1b[27u';
const paste = (text) => `\x1b[200~${text}\x1b[201~`;
const sees = (words) => (s) => words.test(s.text());
const READY = sees(/(Ask Codex or type|What are we building)/);

function terminal(wide = 860, room = 520) {
  const parts = { canvas: element(), '.ghost': element(), textarea: element(), 'pre.aloud': element() };
  const box = { ...element(), querySelector: (name) => parts[name] };
  return new Terminal(box, { size: 11.5, room: () => room, wide: () => wide, spell: async () => ({ source: 'Unavailable' }) });
}
// A new conversation with a Codex that writes down what it was asked.
async function open(view) {
  const codex = new Codex({ free: true }), heard = [], reads = [], hear = codex.hear, read = codex.read;
  codex.hear = function (m) { heard.push(m); return hear.call(this, m); };
  codex.read = function (kind) { reads.push(kind); return read.call(this, kind); };
  const s = view.open(codex);
  view.show(s);
  s.set('panes', 'Chat only');
  s.fast = true;
  assert(await s.play(['/new\r', READY]), 'A new conversation opens');
  return Object.assign(s, { heard, reads });
}
const wait = async (s, done, what) => assert(await s.play([done]), `${what}\n${s.text()}`);
const asked = (s, method) => s.heard.filter((m) => m.method === method);

// Codex alone, with a clock that waits for the test.
function stage(story) {
  const told = [], rests = [];
  const codex = new Codex({ story });
  codex.attach({ fast: true, touched: true, receive: (m) => told.push(m), rest: () => new Promise((go) => rests.push(go)) });
  const settle = () => new Promise((go) => setImmediate(go));
  const pass = async () => { await settle(); for (const go of rests.splice(0)) go(); await settle(); };
  let id = 0;
  const start = (text) => codex.answer({ id: ++id, method: 'turn/start', params: { threadId: 't', input: [{ type: 'text', text }] } });
  const finish = async () => { for (let left = 200; codex.busy && left; left--) await pass(); assert(!codex.busy); };
  const stop = () => codex.answer({ id: ++id, method: 'turn/interrupt', params: { threadId: 't' } });
  return { codex, told, start, pass, finish, stop };
}

const TESTS = {
  async 'a stopped turn changes nothing'() {
    const plan = planFor('Ada').replace('stranger', 'Ada');
    // At the start, while it reads, and while it edits.
    for (let steps = 0; steps < 3; steps++) {
      const { codex, told, start, pass, finish, stop } = stage({ name: 'Ada' });
      start(`Implement the following plan:\n\n${plan}`);
      for (let i = 0; i < steps; i++) await pass();
      stop();
      for (let i = 0; i < 10; i++) await pass();
      assert(!codex.built && !codex.page && !codex.story.plan, `Stopped after ${steps} waits`);
      assert(told.some((m) => m.params?.turn?.status === 'interrupted') && !told.some((m) => m.method === 'turn/diff/updated'));

      start(`Implement the following plan:\n\n${plan}`);
      await finish();
      assert(codex.built && codex.page.text.startsWith('# Hello, Ada') && codex.story.plan);

      const before = codex.page.text;
      const feedback = 'Address the following code review feedback.\n\nwelcome.md:1 (new)\nFeedback: Make it “Hello again”';
      start(feedback);
      await pass();
      stop();
      for (let i = 0; i < 10; i++) await pass();
      assert(codex.page.text === before && !codex.reviewed && !codex.story.page);
      start(feedback);
      await finish();
      assert(codex.reviewed === 1 && codex.page.text.startsWith('# Hello again') && codex.story.page === codex.page.text);
    }
  },
  async 'a side chat gets the diff it asked for'() {
    const s = await open(terminal());
    // A side chat starts from a conversation.
    await s.play(['draw it\r', (s) => asked(s, 'turn/start').length && !s.codex.busy, '/side\r']);
    await wait(s, sees(/Ask on the side|Hide +Close/), 'The side chat opens');
    await s.play(['/diff\r']);
    await wait(s, () => s.reads.includes('diff'), 'It asks for the diff');
    await wait(s, (s) => /Working tree diff/.test(s.text()) && !/Loading working tree/.test(s.text()), 'The diff arrives');
    const reads = s.reads.length;
    await s.play([500, 500, 500, () => true]);
    assert.equal(s.reads.length, reads, 'It asks only once');
  },
  async 'a very large message gets through, and so does what follows'() {
    const s = await open(terminal()), half = 'word '.repeat(120000);
    // One paste has a limit of its own.
    await s.play([paste(half), 200, paste(half), 200, '\r']);
    await wait(s, () => asked(s, 'turn/start').length === 1, 'The large message is sent');
    assert(JSON.stringify(asked(s, 'turn/start')[0]).length > 1 << 20);
    await wait(s, () => !s.codex.busy, 'It is answered');
    await s.play([paste('and then?'), 100, '\r']);
    await wait(s, () => asked(s, 'turn/start').length === 2, 'The next one is sent');
    assert.match(JSON.stringify(asked(s, 'turn/start')[1]), /and then\?/);
  },
  async 'characters made of several stay whole'() {
    const s = await open(terminal()), words = 'e\u0301 \u{1f1f3}\u{1f1f1} \u{1f469}\u200d\u{1f4bb} plain';
    await s.play([paste(words)]);
    await wait(s, (s) => s.text().includes(words), 'They are all there');
    const { view } = s, numbers = () => [...view.shot()].filter((n, i) => i % 4 === 0 && n >= 0x80000000).join();
    const before = numbers();
    assert.equal(new Set(before.split(',')).size, 3);
    s.frame();
    assert.equal(numbers(), before, 'The same cells keep the same numbers');
    await s.play([' ', ESC]);
    assert(s.text().includes(words));
  },
  async 'a very narrow window still has room'() {
    for (const wide of [150, 200, 240]) {
      const view = terminal(wide);
      assert(view.cols >= 36 && parseFloat(view.canvas.style.width) <= wide, `${wide}px`);
      assert(!/Resize to/.test((await open(view)).text()));
    }
    let wide = 200;
    const view = terminal();
    view.wide = () => wide;
    assert.equal(view.fit(), true);
    assert.equal(view.fit(), false);
    wide = 860;
    assert(view.fit() && view.cols > 100);
  },
  async 'a word is only looked up once'() {
    const check = (text) => spelling.answer({ op: 'check', text, language: 'en' });
    await check('ready');
    const { issues } = await check('Foreel. ');
    const from = performance.now(), many = await check('Foreel. '.repeat(75));
    assert(performance.now() - from < 200);
    assert.equal(many.issues.length, 64 * issues.length);
  },
};

await load();
let failed = 0;
for (const [name, run] of Object.entries(TESTS)) {
  try { await run(); console.log('PASS ', name); }
  catch (error) { failed++; console.log('FAIL ', name); console.log(error); }
}
process.exit(failed ? 1 : 0);
