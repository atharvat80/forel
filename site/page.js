import { load, palette, Terminal } from './terminal.js?v=dev';
import { Codex } from './codex.js?v=dev';
import { dye, Pool, Pour } from './blood.js?v=dev';

const $ = (id) => document.getElementById(id);
const still = matchMedia('(prefers-reduced-motion: reduce)');
const root = document.documentElement;
const THEMES = ['Blood', 'Monokai', 'Midnight', 'Umber', 'Rose', 'Harbor', 'Linen', 'Paper'];
const ESC = '\x1b[27u', X = '\x18', DOWN = '\x1b[B', SHIFT_TAB = '\x1b[9;2u';
const mix = (a, b, t) => a + (b - a) * Math.min(1, Math.max(0, t));

const pin = $('pin'), panels = [...$('copy').children], dock = $('dock');
for (const p of panels) p.querySelector('h1, h2').tabIndex = -1;

const pour = new Pour($('pour')), pool = new Pool($('pool'));

let copied;
$('copy-cmd').addEventListener('click', async (e) => {
  clearTimeout(copied);
  try { await navigator.clipboard.writeText($('cmd').textContent); e.target.textContent = 'Copied'; }
  catch { getSelection().selectAllChildren($('cmd')); e.target.textContent = 'Press ⌘C'; }
  copied = setTimeout(() => (e.target.textContent = 'Copy'), 2000);
});

// The words get what they need, the terminal gets the rest of the screen. On the
// opening screen that is less, so it has fewer rows there.
let terminal, step = -1, small = true, line = 400, room = 420, wide = 860, tall = 1;
function layout() {
  const bar = $('nav').offsetHeight, [hero, ...rest] = panels, head = $('term').querySelector('.bar').offsetHeight + 2;
  const top = bar + Math.max(...rest.map((p) => p.offsetHeight)), first = bar + hero.offsetHeight + 8;
  const low = dock.offsetHeight ? dock.offsetHeight + 16 : 12;
  line = first + 28;
  root.style.setProperty('--top', top + 'px');
  root.style.setProperty('--first', first + 'px');
  root.style.setProperty('--foot', low + 'px');
  // On a very small screen the tour is taller than the window instead of on top of the words.
  root.style.setProperty('--tall', (step > 0 ? top + 203 : first + 184) + head + low + 'px');
  tall = pin.clientHeight;
  room = tall - low - head - (small ? first : top);
  // The opening screen has less to show, so it is narrower as well.
  wide = (innerWidth > 640 ? dock.offsetWidth : pin.clientWidth - 16) - 2;
  if (small) wide = Math.min(wide, 858);
  if (terminal?.fit()) retry();
  pour.set(far, line);
}

// The blood runs off once, as the tour begins, and comes back with the opening screen.
let far = 0, running;
// The bar is dark on red only while there is red behind it.
const soak = () => {
  $('nav').classList.toggle('wet', pour.wet && scrollY < line - 40);
  $('nav').classList.toggle('over', scrollY > 4);
};
addEventListener('scroll', soak, { passive: true });
function flood(goal) {
  cancelAnimationFrame(running);
  const from = far, start = performance.now(), time = still.matches ? 0 : goal ? 1700 : 1100;
  const run = (now) => {
    const t = time ? Math.min(1, Math.max(0, (now - start) / time)) : 1;
    far = from + (goal - from) * (goal ? t : 1 - (1 - t) ** 2);
    pour.set(far, line);
    panels[0].style.opacity = Math.max(0, 1 - far * 3.2);
    soak();
    if (t < 1) running = requestAnimationFrame(run);
  };
  run(start);
}

// Nothing here moves on by itself. The words change first, then the terminal.
const links = [...dock.querySelectorAll('a')];
// Without the script's class there is no tour, only words. See index.html.
const touring = () => root.classList.contains('js');
let moving, shown = -1, typing = false;
// Where there is a keyboard to type on without covering the page.
const roomy = matchMedia('(hover: hover)');
function go(to) {
  const i = Math.min(panels.length - 1, Math.max(0, to)), from = step, held = document.activeElement;
  if (i === from || !touring()) return;
  step = i;
  panels.forEach((p, n) => { p.classList.toggle('now', n === i); p.classList.toggle('past', n < i); p.inert = n !== i; });
  links.forEach((a, n) => n === i ? a.setAttribute('aria-current', 'step') : a.removeAttribute('aria-current'));
  pin.classList.toggle('open', !i);
  pin.classList.toggle('fresh', from === 0);
  if (from >= 0) history.replaceState(null, '', i ? links[i].hash : location.pathname + location.search);
  if (!i !== !from || from < 0) flood(i ? 1 : 0);
  // It grows before the picture changes, and shrinks after.
  if (i ? small : from > 0) { if (i) small = false; layout(); }
  if (from >= 0 && scrollY && pin.getBoundingClientRect().bottom > 0) scrollTo({ top: 0 });
  active = performance.now();
  asked = last = '';
  offer(null);
  terminal?.input.blur();
  // What had the keyboard may be gone now. Whoever is in the terminal stays there.
  typing = !!terminal && held === terminal.input && roomy.matches;
  if (from >= 0 && held?.closest('[inert], [hidden]')) panels[i].querySelector('h1, h2').focus({ preventScroll: true });
  clearTimeout(moving);
  moving = setTimeout(perform, from < 0 || still.matches ? 0 : !i ? 800 : from === 0 ? 650 : 260);
}
const onward = () => go(step + 1);
addEventListener('keydown', (e) => {
  const way = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
  if (!way || !touring() || e.metaKey || e.ctrlKey || e.altKey || e.shiftKey || e.defaultPrevented) return;
  // In the terminal the arrows are Forel's, and code scrolls with them.
  if (e.target.closest?.('textarea, input, pre') || pin.getBoundingClientRect().bottom < tall * 0.4) return;
  e.preventDefault();
  go(step + way);
});
// Whoever starts to type without a click means the terminal.
addEventListener('keydown', (e) => {
  if (e.key.length !== 1 || e.key === ' ' || !touring() || !terminal?.scene || e.metaKey || e.ctrlKey || e.altKey || e.defaultPrevented) return;
  if (e.target.closest?.('textarea, input, .more, .drops, .nav') || pin.getBoundingClientRect().bottom < tall * 0.6) return;
  terminal.input.focus({ preventScroll: true });
});
let touch;
$('copy').addEventListener('touchstart', (e) => { touch = e.touches.length > 1 ? null : e.touches[0]; }, { passive: true });
$('copy').addEventListener('touchend', (e) => {
  if (!touch) return;
  const x = e.changedTouches[0].clientX - touch.clientX, y = e.changedTouches[0].clientY - touch.clientY;
  if (Math.abs(x) > 45 && Math.abs(x) > 2 * Math.abs(y)) go(step - Math.sign(x));
});
// Whoever reaches for the terminal gets the step they are looking at.
for (const type of ['pointerdown', 'focusin']) $('term').addEventListener(type, () => { if (terminal && moving) perform(); }, true);

const named = (hash) => touring() ? links.findIndex((a) => a.hash === hash) : -1;
document.addEventListener('click', (e) => {
  const link = e.target.closest('a[href^="#"]'), i = link ? named(link.hash) : -1;
  if (i < 0 || e.metaKey || e.ctrlKey || e.shiftKey) return;
  e.preventDefault();
  scrollTo({ top: 0 });
  go(i);
});
addEventListener('hashchange', () => { const i = named(location.hash); if (i >= 0) { scrollTo({ top: 0 }); go(i); } });
new ResizeObserver(layout).observe(pin);
// A phone's keyboard covers the page, so the terminal moves up to stay above it.
function lift() {
  const term = $('term'), { offsetTop, height, scale } = visualViewport;
  term.style.translate = '';
  const over = term.getBoundingClientRect().bottom - offsetTop - height;
  if (term.classList.contains('on') && over > 60 && scale < 1.05) term.style.translate = `0 ${-over - 6}px`;
}
if (window.visualViewport) {
  for (const type of ['resize', 'scroll']) visualViewport.addEventListener(type, lift);
  $('term').addEventListener('focusout', () => ($('term').style.translate = ''));
}
document.fonts.ready.then(layout);

let theme = 'Blood';
function wear(name, from) {
  if (name === theme) return;
  theme = name;
  if (THEMES.includes(name)) {
    const colors = palette(name);
    for (const [key, value] of Object.entries(colors)) root.style.setProperty('--' + key, value);
    root.style.colorScheme = name === 'Paper' || name === 'Linen' ? 'light' : 'dark';
    document.querySelector('meta[name=theme-color]').content = colors.accent;
    dye(colors.accent, colors.base);
    pour.draw();
    pool.draw();
    $('type').textContent = name;
  }
  for (const b of $('drops').children) b.setAttribute('aria-pressed', b.dataset.theme === name);
  for (const s of terminal.scenes) if (s !== from) s.set('theme', name);
}

// What a script waits for.
const SENT = (s) => s.codex.busy;
const DONE = (s) => !s.codex.busy;
const sees = (words) => (s) => words.test(s.text());
const ready = sees(/(Ask Codex or type|What are we building)/);
// Leaves whatever is open, as a person would.
const CLOSED = (s) => { if (!/Esc (Close|Back|Cancel)|‹ Back/.test(s.text())) return true; s.send(ESC); };
// A side chat would get what is typed next.
const ALONE = (s) => { if (!/Ask on the side|Hide +Close/.test(s.text())) return true; s.send(X); s.send('h'); };
const panes = (name, side) => (s) => { terminal.wipe(s, side, () => s.set('panes', name)); return true; };
const ask = (text) => [...text, 400, '\r', SENT];

// A question leaves the keyboard alone while there is a message below it.
const WAITS = /Ctrl-X q to answer/;
const answers = (s) => { if (!WAITS.test(s.text())) return true; s.send(X); s.send('q'); };
const EDITS = /Ctrl-S Save|What should the plan/, SAVE = '\x1b[115;5u';
// Waits like the others, but not for long.
const soon = (done) => { let left = 40; return (s) => done(s) || !left--; };
// A comment on the diff: being written, still empty, and ready to go.
const WRITING = /↵ Save/, BLANK = /What should change here/, SENDS = /Ctrl-↵ Send (\d|comment)/, SEND = '\x1b[13;5u';
// A question or a list over what is being written, and the chat beside a page
// with the keyboard. Keys for the page would go there instead.
const ASKS = /Keep editing|↵ Fix +Tab Skip/;
const chatting = (text) => /c (Add c|C)omment/.test(text) && /› ?(Ask Codex|Or type)|Ctrl-P commands|[^-]↵ Send/.test(text);
const back = (s) => { const text = s.text(); if (!ASKS.test(text) && !chatting(text)) return true; s.send(ASKS.test(text) ? ESC : '\t'); };
const astray = (text, page) => /Ask on the side|Hide +Close/.test(text) ? { say: 'Your turn', key: 'Ctrl-X h', label: 'Hide the side chat', keys: [X, 'h'] }
  : chatting(text) && { say: 'Your turn', key: 'Tab', label: `Back to the ${page}`, keys: ['\t'] };
const aim = (line) => { let left = 12; return (s) => line.test(s.text()) || !left-- || s.send(DOWN); };
const remark = (s) => { if (BLANK.test(s.text())) s.send(paste(story.note ?? `We’ve met. Make it “Hello again, ${story.name ?? 'friend'}”`)); return true; };
// What visitors added so far: what they said, their name, their plan, and their
// comment with the page it led to.
const story = {};
const paste = (text) => `\x1b[200~${text.slice(0, 2000)}\x1b[201~`;
// The tour is one conversation that grows. `play` is what a step shows, and `on`
// is how the story gets to the next step from there, with stand-ins for what the
// visitor left out. `hint` is what to do now: nothing while there is something to
// watch, and true once the step is done. `turn` is an extra that can be skipped.
// `keep` hands in what a visitor began and left with Next: a name without Enter,
// a plan that nobody started, or comments that were not sent. `again` says that
// the story has this step's part already, so it is shown.
const STEPS = [
  { play: () => [300, (s) => s.codex.home, 300, (s) => { s.codex.greet(); return true; }, DONE],
    hint: (s) => s.codex.met || (s.codex.asking ? performance.now() > s.codex.asked + 1500 && WAITS.test(s.text()) ? { say: 'Your turn', key: 'Ctrl-X q', label: 'Say your name', keys: [X, 'q'] } : { say: 'Type your name, then', key: 'Enter' } : !s.codex.busy && { say: 'Say something, then', key: 'Enter' }),
    on: () => [paste(story.said ?? 'Hello!'), 300, '\r', (s) => s.codex.asking, sees(/what’s your name/), 1200, answers, paste(story.name ?? 'friend'), 100, '\r', (s) => s.codex.met, DONE],
    keep: (s) => s.codex.asking ? [1200, answers, (s) => { for (const key of s.early ?? []) s.send(key); s.early = null; return true; }, 100, '\r', soon((s) => s.codex.met)] : [] },
  { play: () => [400, SHIFT_TAB, 300, ...ask('Okay, show me'), DONE, 600, X, 'p', sees(/e Edit/), 300, DOWN, DOWN],
    hint(s) {
      if (s.codex.built) return true;
      const text = s.text(), edits = EDITS.test(text);
      s.edited ||= edits;
      if (ASKS.test(text)) return;
      // A phone has no Ctrl key, and its keyboard opens with a tap on the text.
      if (edits) return roomy.matches ? { say: 'Fix the greeting, then', key: 'Ctrl-S', label: 'Save', keys: [back, SAVE] } : { say: 'Tap the greeting and fix it, then', key: 'Save', keys: [back, SAVE] };
      if (!s.codex.busy && astray(text)) return astray(text, 'plan');
      return s.edited ? { say: 'Now', key: 'Ctrl-X Enter', label: 'Start the work', keys: [X, '\r'] } : { say: 'Your turn', key: 'e', label: 'Edit the plan', keys: ['e'] };
    },
    on: () => ['\x1b[6~', X, '\r', (s) => s.codex.built, DONE],
    keep(s) {
      if (s.codex.built) return [];
      const edits = EDITS.test(s.text()), started = s.codex.busy || !edits && !s.edited;
      return [...(started ? [] : [...(edits ? [SAVE, 200] : []), '\x1b[6~', X, '\r', 100]), ...(s.codex.busy || !started ? [soon((s) => s.codex.built)] : [])];
    } },
  { play: () => [500, X, 'd', sees(/Turn diff/), 500, aim(/› +1 \+ /)],
    again: () => story.page,
    hint(s) {
      const text = s.text();
      if (s.codex.busy || ASKS.test(text)) return;
      if (WRITING.test(text)) return { say: 'Write a comment, then', key: roomy.matches ? 'Ctrl-Enter' : 'Send', keys: () => [remark, 600, SEND] };
      if (SENDS.test(text)) return { say: 'Add another, or', key: roomy.matches ? 'Ctrl-Enter' : '', label: 'Send', keys: () => [back, SEND] };
      if (s.codex.reviewed) return true;
      if (astray(text)) return astray(text, 'diff');
      return /‹ Back +(Turn|Working tree) diff/.test(text) ? { say: 'Your turn', key: 'c', label: 'Comment on a line', keys: () => [aim(/› +\d+ /), 'c'] } : { say: 'Your turn', key: 'Ctrl-X d', label: 'Open the diff', keys: () => [X, 'd'] };
    },
    on: () => ['c', sees(WRITING), remark, 100, SEND, (s) => s.codex.reviewed, DONE],
    keep(s) {
      const text = s.text(), wrote = WRITING.test(text) && !BLANK.test(text), before = s.codex.reviewed ?? 0;
      const sent = soon((s) => s.codex.reviewed > before);
      return s.codex.busy ? [sent] : wrote || SENDS.test(text) ? [SEND, sent] : [];
    } },
  { play: () => [700, ...ask('draw it'), DONE], turn: ['Ctrl-X m', 'Look closer', [X, 'm']], on: () => [] },
  { play: () => [500, panes('Sessions', 'left'), 1500, X, 'b', sees(/Draft the/), 500], turn: ['Enter', 'Switch threads', ['\r']], on: () => ['\r', sees(/agents? still working/)] },
  { play: () => [500, panes('Both', 'right'), 1500, X, 'i', 400, DOWN, 400], turn: ['Enter', 'Open the details', ['\r']], on: () => [CLOSED, ESC] },
  { play: () => [700, X, 'g', 1100, DOWN, 700], turn: ['Enter', 'Step inside', ['\r']], on: () => [ESC] },
  { play: () => [], on: () => [] },
];
const LAST = STEPS.length - 1;
const scenes = [];
// Every step has a Forel of its own, which has lived through the ones before it.
// So any step can come first, and going back finds it as it was left.
function prepare(i) {
  if (scenes[i]) return scenes[i];
  const mine = scenes[i] = (async () => {
    // One that never got there is no use, and may do better in another size.
    try { return await make(i, () => scenes[i] === mine, () => lost.add(mine)); }
    catch (error) { lost.add(mine); throw error; }
  })();
  return mine;
}
async function make(i, current, fail) {
  await handed;
  const s = terminal.open(new Codex({ story, free: i === LAST, onstory: (now) => learn(i, now, current()) }));
  if (theme !== 'Blood') s.set('theme', theme);
  s.set('panes', 'Chat only');
  s.fast = true;
  const done = await s.play(['/new\r', ready, ...STEPS.slice(0, i).flatMap(({ play, on }) => [...play(), ...on()])]);
  s.fast = false;
  if (!done && !s.closed) fail();
  return s;
}
// Steps that could not be made. A window of another size gives them another try,
// unless a visitor has done something with what there is.
const lost = new Set();
async function retry() {
  const again = [...lost];
  lost.clear();
  for (const old of again) {
    const s = await old.catch(() => null), i = scenes.indexOf(old);
    if (i < 0 || !terminal || s?.touched) continue;
    delete scenes[i];
    if (s) terminal.close(s);
    if (shown === i || step === i) { shown = -1; perform(); }
  }
}
// The steps after this one were made from an older story. What a visitor began
// in them becomes part of it before they are made again.
let handed = Promise.resolve();
function learn(i, now, current) {
  Object.assign(story, now);
  if (!current) return;
  const old = scenes.splice(i + 1);
  if (old.length) handed = handed.then(async () => {
    for (let k = 0; k < old.length; k++) {
      const s = await old[k];
      if (!s) continue;
      await hand(s, i + 1 + k);
      terminal.close(s);
    }
  }).catch(console.error);
  // The one on screen may be among them.
  if (shown > i) { shown = -1; perform(); }
}
// Going on hands in what is still open, so nothing a visitor wrote gets lost.
const settle = async (i) => hand(await scenes[i], i);
async function hand(s, i) {
  if (!s || s.closed || !STEPS[i].keep || !s.touched && !s.early) return;
  if (ASKS.test(s.text()) || chatting(s.text())) await s.play([back], 20);
  const script = STEPS[i].keep(s);
  if (!script.length) return;
  s.touched = true;
  s.hurry();
  await s.play(script, 20);
  s.fast = false;
}
async function perform() {
  clearTimeout(moving);
  moving = 0;
  if (!terminal) return;
  const i = step;
  if (shown >= 0 && shown < i) await settle(shown);
  if (i !== step) return;
  const s = await prepare(i);
  if (i !== step || !terminal) return;
  if (s.closed) return perform();
  if (!i && !small) { small = true; layout(); }
  terminal.show(s);
  if (typing) terminal.input.focus({ preventScroll: true });
  typing = false;
  if (shown !== i) leave(shown);
  shown = i;
  active = performance.now();
  if (!s.began) {
    s.opening = true;
    s.began = s.play([...STEPS[i].play(), ...(STEPS[i].again?.() ? STEPS[i].on() : [])], 60).then((done) => { s.opening = false; s.ready = done; });
  }
  await s.began;
  if (i !== step) return;
  active = performance.now();
  guide();
  if (i < LAST) prepare(i + 1);
}
// A step that was left early gets to its end behind the scenes.
async function leave(i) {
  const s = await scenes[i];
  if (!s?.began || s.touched || s.left) return;
  s.left = true;
  s.hurry();
  await s.began;
  if (s.ready && STEPS[i].turn) { s.ready = false; await s.play([...STEPS[i].turn[2], 200, DONE]); }
  s.fast = false;
}

// One button above the terminal says what to do now, and once that is done it
// leads to the next step. A click always gets on with it. Whoever does nothing
// is offered the next step as well: soon, or later where a click would do it.
const SOON = 8000, LATER = 20000;
let active = 0, offered = '', asked = '', way = false, turned = 0, done = false;
const further = () => step < LAST && ({ way: true, say: 'Next: ' + links[step + 1].textContent, key: idle() && (document.activeElement === terminal.input || loose()) ? '↵' : '' });
function guide() {
  const { hint, turn } = STEPS[step] ?? {}, s = terminal.scene;
  const now = !s || moving || shown !== step || s.opening || !s.began ? null : hint ? hint(s) : true;
  if (now === true && !done && step < LAST) prepare(step + 1);
  done = now === true;
  const what = !done ? now || null : turn && s.ready ? { say: 'Try it', key: turn[0], label: turn[1], keys: turn[2] } : s.codex.busy ? null : further();
  offer(performance.now() - active > (!done && what?.keys ? LATER : SOON) ? further() : what);
}
setInterval(() => { if (terminal?.seen) guide(); }, 200);
function offer(what) {
  const now = what ? [what.say, what.key, what.label].join() : '';
  if (now === offered) return;
  offered = now;
  const box = $('turn');
  box.hidden = !what;
  if (!what) return;
  // It has just become another button, so a click may have been for the old one.
  if (way !== !!what.way) { way = !way; turned = performance.now(); }
  box.classList.toggle('way', way);
  box.replaceChildren(what.say, ...(what.key ? [' ', Object.assign(document.createElement('kbd'), { textContent: what.key })] : []), what.label ? ' ' + what.label : '');
  const aloud = way ? what.say : box.textContent;
  if (aloud !== $('told').textContent) $('told').textContent = aloud;
  box.onclick = () => {
    if (performance.now() - turned < 400) return;
    if (what.way) return onward();
    const s = terminal.scene;
    taken();
    s.touched = true;
    // Without keys to press for them, visitors have something to type. Asking
    // twice means they would rather go on.
    if (!what.keys && asked === offered) { active = -LATER; return guide(); }
    asked = offered;
    if (roomy.matches || !what.keys) terminal.input.focus({ preventScroll: true });
    if (what.keys) s.play(typeof what.keys === 'function' ? what.keys() : what.keys, 60).then(guide);
  };
}
function taken(kind = '') {
  // The letter after Ctrl-X is no text.
  last = kind === 'text' && last === 'chord' ? 'key' : kind;
  active = performance.now();
  if (terminal.scene) terminal.scene.ready = false;
}
// Enter does what the button says, where it has nothing else to do: it sends what
// was just typed, and opens what the arrows just chose.
let last = '';
function idle() {
  const s = terminal?.scene, { hint, turn } = STEPS[step] ?? {};
  if (!s || !done || step >= LAST || s.codex.busy) return false;
  const text = s.text();
  return hint ? /› ?Ask Codex or type/.test(text) && ![WRITING, EDITS, ASKS].some((r) => r.test(text)) : last !== 'text' && !(last === 'move' && turn[0] === 'Enter');
}
function enter() {
  const box = $('turn');
  if (box.hidden || !idle() || performance.now() - turned < 400) return false;
  if (!way && STEPS[step].turn[0] === 'Enter') return false;
  box.click();
  return true;
}
// With the keyboard nowhere in particular, Enter means the button too.
const loose = () => roomy.matches && [document.body, null, ...panels.map((p) => p.querySelector('h1, h2'))].includes(document.activeElement);
addEventListener('keydown', (e) => {
  if (e.key !== 'Enter' || e.repeat || e.metaKey || e.ctrlKey || e.altKey || e.shiftKey || e.defaultPrevented) return;
  if (!touring() || !terminal || $('turn').hidden || !loose() || pin.getBoundingClientRect().bottom < tall * 0.6) return;
  e.preventDefault();
  $('turn').click();
});
// It arrives at once, and the check can start right away.
const MISTAKES = ['\x1b[200~teh patient dosen’t need the the tour\x1b[201~', '\x07'];

// One pet at a time, by a composer as in Forel. Each mood is a row of its sheet,
// from a frame.
const PETS = ['Codex', 'Dewey', 'Fireball', 'Rocky', 'Seedy', 'Stacky', 'BSOD', 'Null Signal', 'Boba', 'Luma', 'Poppy'];
const MOODS = [
  ['Thinking', 0, 4, 4, 'Taking its pulse'], ['Searching', 3, 4, 4, 'Searching for “cursor”'], ['Reading', 8, 0, 8, 'Reading src/client.ts'],
  ['Editing', 1, 0, 8, 'Editing src/client.ts'], ['Waiting for you', 6, 0, 8, 'Wants to run pnpm test'], ['Done', 4, 0, 4, 'Worked for 9s'],
];
let mood = 0, beat = 0, who = 1, chosen = false, ticking, near = false;
const pose = () => {
  const [, row, from, count] = MOODS[mood];
  $('pet').style.backgroundPosition = `${((from + (beat % count)) / 7) * 100}% ${(row / 8) * 100}%`;
};
const press = (box, n) => [...box.children].forEach((b, i) => b.setAttribute('aria-pressed', i === n));
const feel = (n) => { mood = n; press($('moods'), n); $('doing').textContent = MOODS[n][4]; $('doing').classList.toggle('needs', n === 4); pose(); };
const adopt = (n) => {
  who = n;
  press($('names'), n);
  if (near) $('pet').style.backgroundImage = `url(pets/${PETS[n].toLowerCase().replace(' ', '-')}.webp)`;
};
const choices = (box, list, pick) => box.append(...list.map((label, i) => {
  const b = Object.assign(document.createElement('button'), { type: 'button', textContent: label });
  b.onclick = () => pick(i);
  return b;
}));
choices($('moods'), MOODS.map(([label]) => label), (i) => { chosen = true; feel(i); });
choices($('names'), PETS, adopt);
feel(0);
adopt(who);
new IntersectionObserver((l) => {
  clearInterval(ticking);
  if (!l.at(-1).isIntersecting) return;
  near = true;
  adopt(who);
  if (!still.matches) ticking = setInterval(() => { beat++; if (!chosen && beat % 16 === 0) feel((mood + 1) % MOODS.length); else pose(); }, 190);
}, { rootMargin: '200px' }).observe($('pet'));

// One pet, as coloured blocks on the left and as pixels on the right.
{
  const canvas = $('pixels'), ctx = canvas.getContext('2d'), img = new Image();
  const small = Object.assign(document.createElement('canvas'), { width: 24, height: 26 });
  let split = 0.5;
  const draw = () => {
    const { width: w, height: h } = canvas, x = Math.round(split * 24) * (w / 24);
    const cut = (from, to, paint) => { ctx.save(); ctx.beginPath(); ctx.rect(from, 0, to - from, h); ctx.clip(); paint(); ctx.restore(); };
    ctx.clearRect(0, 0, w, h);
    ctx.imageSmoothingEnabled = false;
    cut(0, x, () => ctx.drawImage(small, 0, 0, w, h));
    cut(x, w, () => ctx.drawImage(img, 96, 416, 96, 104, 0, 0, w, h));
  };
  img.onload = () => { small.getContext('2d').drawImage(img, 96, 416, 96, 104, 0, 0, 24, 26); draw(); };
  new IntersectionObserver((l, o) => { if (l.at(-1).isIntersecting) { img.src = 'pets/fireball.webp'; o.disconnect(); } }, { rootMargin: '300px' }).observe(canvas);
  canvas.parentElement.addEventListener('pointermove', (e) => {
    const r = canvas.getBoundingClientRect();
    split = mix(0, 1, (e.clientX - r.left) / r.width);
    draw();
  });
}

new IntersectionObserver((l, o) => { if (l.at(-1).isIntersecting) { l[0].target.classList.add('beat'); o.disconnect(); } }, { threshold: 0.6 }).observe(document.querySelector('.trace'));

layout();
go(Math.max(0, named(location.hash)));

// Checks writing in a worker. Its words take a moment to load, so it stays.
let checker, checks = 0;
const checking = new Map();
function forget() {
  for (const done of checking.values()) done({ source: 'Unavailable' });
  checking.clear();
  checker?.terminate();
  checker = null;
}
async function spell(request) {
  if (!checker) {
    checker = new Worker(new URL('./spelling.js?v=dev', import.meta.url), { type: 'module' });
    checker.onmessage = ({ data: { id, result } }) => { checking.get(id)?.(result); checking.delete(id); };
    checker.onerror = forget;
  }
  const id = ++checks;
  return new Promise((done) => { checking.set(id, done); checker.postMessage({ id, request }); });
}

try {
  const wait = document.querySelector('.wait');
  await load((n) => { wait.textContent = `Drawing blood… ${(n / 1e6).toFixed(1)} MB`; });
  wait.remove();
  terminal = new Terminal($('term'), {
    size: 11.5,
    room: () => room,
    wide: () => wide,
    spell,
    onwish(wish, from) { if (wish.theme) wear(wish.theme, from); },
    onkey: taken,
    onenter: enter,
  });
  window.forel = terminal;
  $('term').classList.add('live');
  perform();

  $('drops').append(...THEMES.map((name) => {
    const b = document.createElement('button'), c = palette(name);
    b.type = 'button';
    b.dataset.theme = b.title = name;
    b.setAttribute('aria-label', name);
    b.setAttribute('aria-pressed', name === theme);
    b.style.cssText = `--ink:${c.accent};--paper:${c.base}`;
    b.onclick = () => wear(name);
    return b;
  }));
  $('proof').onclick = async () => {
    scrollTo({ top: 0 });
    go(LAST);
    // This step may still be on its way.
    if (moving) perform();
    const s = await prepare(LAST);
    if (step !== LAST) return;
    s.touched = true;
    // Leave whatever is open first, as a person would. If somebody types
    // meanwhile, that wins.
    if (!await s.play([CLOSED]) || !await s.play([ALONE])) return;
    // Ctrl-C clears a draft. With none it would ask to quit.
    if (/› .*\S/.test(s.text()) && !/› (Ask Codex|Answer above|Esc to write|Or type|Tab to reply)/.test(s.text()) && !await s.play(['\x03'], 120)) return;
    if (roomy.matches) terminal.input.focus({ preventScroll: true });
    s.play(MISTAKES, 38);
  };
  layout();
  // Its words take a moment to load, so they are here before anybody asks.
  const words = () => spell({ op: 'check', text: 'ready' }).catch(() => {});
  new IntersectionObserver((l, o) => { if (l.at(-1).isIntersecting) { o.disconnect(); words(); } }, { rootMargin: '600px' }).observe($('proof'));
  // What to do with it, next to the pointer.
  $('term').addEventListener('pointermove', (e) => {
    const box = $('term').getBoundingClientRect();
    $('tag').style.translate = `${Math.min(e.clientX - box.left + 14, box.width - 120)}px ${Math.min(e.clientY - box.top + 18, box.height - 34)}px`;
  });

  // How long a frame takes here, now that the code is warm.
  new IntersectionObserver(([e], watch) => {
    if (!e.isIntersecting) return;
    watch.disconnect();
    const times = [];
    const beat = () => {
      if (!terminal.scene) return requestAnimationFrame(beat);
      times.push(terminal.scene.time());
      if (times.length < 30) return requestAnimationFrame(beat);
      $('pulse').textContent = `${Math.max(0.01, times.sort((a, b) => a - b)[15]).toFixed(2)} ms`;
    };
    beat();
  }).observe($('pulse'));
} catch (error) {
  // index.html takes it from here.
  terminal = null;
  clearTimeout(moving);
  cancelAnimationFrame(running);
  throw error;
}
