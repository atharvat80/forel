import { load, palette, Terminal } from './terminal.js?v=dev';
import { Codex, file, REPLIES } from './codex.js?v=dev';
import { dye, Pool, Pour } from './blood.js?v=dev';

const $ = (id) => document.getElementById(id);
const still = matchMedia('(prefers-reduced-motion: reduce)');
const root = document.documentElement;
const THEMES = ['Blood', 'Monokai', 'Midnight', 'Umber', 'Rose', 'Harbor', 'Linen', 'Paper'];
const ESC = '\x1b[27u', X = '\x18', DOWN = '\x1b[B', SHIFT_TAB = '\x1b[9;2u';
// The messages that the page types, which get their scripted replies.
const lines = new Set();
const typed = (text) => { lines.add(text.replace(/^\/\w+ /, '')); return [...text]; };
const mix = (a, b, t) => a + (b - a) * Math.min(1, Math.max(0, t));

const pin = $('pin'), panels = [...$('copy').children], dock = $('dock');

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
let terminal, step = -1, small = true, line = 400, room = 420, tall = 1;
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
  terminal?.fit();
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
let moving, shown = -1;
function go(to) {
  const i = Math.min(panels.length - 1, Math.max(0, to)), from = step;
  if (i === from || !touring()) return;
  step = i;
  panels.forEach((p, n) => { p.classList.toggle('now', n === i); p.classList.toggle('past', n < i); p.inert = n !== i; });
  links.forEach((a, n) => n === i ? a.setAttribute('aria-current', 'step') : a.removeAttribute('aria-current'));
  $('count').textContent = `${i + 1} of ${panels.length}`;
  for (const [key, to, word] of [['prev', links[i - 1], 'Back'], ['next', links[i + 1], 'Next']]) {
    $(key).disabled = !to;
    $(key).title = to ? `${word}: ${to.textContent}` : '';
    $(key).setAttribute('aria-label', $(key).title || word);
  }
  pin.classList.toggle('open', !i);
  pin.classList.toggle('fresh', from === 0);
  if (from >= 0) history.replaceState(null, '', i ? links[i].hash : location.pathname + location.search);
  if (!i !== !from || from < 0) flood(i ? 1 : 0);
  // It grows before the picture changes, and shrinks after.
  if (i ? small : from > 0) { if (i) small = false; layout(); }
  if (from >= 0 && scrollY && pin.getBoundingClientRect().bottom > 0) scrollTo({ top: 0 });
  offer(null);
  terminal?.input.blur();
  clearTimeout(moving);
  moving = setTimeout(perform, from < 0 || still.matches ? 0 : !i ? 800 : from === 0 ? 650 : 260);
}
$('prev').addEventListener('click', () => go(step - 1));
$('next').addEventListener('click', () => go(step + 1));
$('down').addEventListener('click', () => $('more').scrollIntoView());
addEventListener('keydown', (e) => {
  const way = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
  if (!way || !touring() || e.metaKey || e.ctrlKey || e.altKey || e.shiftKey || e.defaultPrevented) return;
  // In the terminal the arrows are Forel's, and code scrolls with them.
  if (e.target.closest?.('textarea, input, pre') || pin.getBoundingClientRect().bottom < tall * 0.4) return;
  e.preventDefault();
  go(step + way);
});
// The keys on the page go down with the real ones.
for (const type of ['keydown', 'keyup', 'blur']) addEventListener(type, (e) => {
  for (const b of dock.querySelectorAll('.keys button')) if (type !== 'keydown' || b.dataset.key === e.key && document.activeElement !== terminal?.input) b.classList.toggle('down', type === 'keydown');
});
let touch;
$('copy').addEventListener('touchstart', (e) => { touch = e.target.closest('.try') || e.touches.length > 1 ? null : e.touches[0]; }, { passive: true });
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
// Forel takes no yes before all of the request has been on screen.
const READ = (s) => { if (!/PgDn Read more/.test(s.text())) return true; s.send('\x1b[6~'); };
const panes = (name, side) => (s) => { terminal.wipe(s, side, () => s.set('panes', name)); return true; };
const ask = (text) => [...typed(text), 400, '\r', SENT];

// The tour is one conversation that grows. `play` is what a step shows, `turn` is
// what it leaves to the visitor, and `on` is how the story gets to the next step
// from there.
const STEPS = [
  { play: [900, ...ask('who are you?'), DONE], turn: ['/', 'See every command', ['/']], on: [] },
  { play: [700, ...ask('fix the retry loop'), sees(/Run command\?/), 1100], turn: ['y', 'Allow it once', [READ, 'y']], on: [READ, 'y', DONE] },
  { play: [700, X, 'd', sees(/Turn diff/), 600, 'j', 'j', 'j', 300], turn: ['c', 'Comment on this line', ['c']], on: [CLOSED] },
  { play: [700, SHIFT_TAB, 500, ...ask('put a limit on the retries'), DONE, 700, X, 'p', sees(/e Edit/), 400], turn: ['e', 'Edit the plan', ['e']], on: [CLOSED, SHIFT_TAB] },
  { play: [700, ...ask('draw it'), DONE], turn: ['Ctrl-X m', 'Look closer', [X, 'm']], on: [] },
  { play: [500, panes('Sessions', 'left'), 1500, X, 'b', sees(/Draft the/), 500], turn: ['Enter', 'Switch threads', ['\r']], on: ['\r', sees(/agents? still working/)] },
  { play: [500, panes('Both', 'right'), 1500, X, 'i', 400, DOWN, 400], turn: ['Enter', 'Open the details', ['\r']], on: [CLOSED, ESC] },
  { play: [700, X, 'g', 1100, DOWN, 700], turn: ['Enter', 'Step inside', ['\r']], on: [ESC] },
  { play: [], on: [] },
  { play: [], on: [] },
];
const scenes = [];
// Every step has a Forel of its own, which has lived through the ones before it.
// So any step can come first, and going back finds it as it was left.
function prepare(i) {
  return scenes[i] ??= (async () => {
    const s = terminal.open(new Codex(lines));
    if (theme !== 'Blood') s.set('theme', theme);
    s.set('panes', 'Chat only');
    s.fast = true;
    await s.play(['/new\r', ready, ...STEPS.slice(0, i).flatMap(({ play, on }) => [...play, ...on])]);
    s.fast = false;
    return s;
  })();
}
async function perform() {
  clearTimeout(moving);
  moving = 0;
  if (!terminal) return;
  const i = step, s = await prepare(i);
  if (i !== step) return;
  if (!i && !small) { small = true; layout(); }
  terminal.show(s);
  if (shown !== i) leave(shown);
  shown = i;
  if (!s.began) s.began = s.play(STEPS[i].play, 60).then((done) => { s.ready = done; });
  await s.began;
  if (i !== step) return;
  if (s.ready && STEPS[i].turn) offer(STEPS[i].turn);
  if (i + 1 < STEPS.length) prepare(i + 1);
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

// The best part of a step is the visitor's.
function offer(turn) {
  $('turn').hidden = !turn;
  if (!turn) return;
  const [key, label, keys] = turn;
  $('turn').replaceChildren('Your turn ', Object.assign(document.createElement('kbd'), { textContent: key }), ' ' + label);
  $('turn').onclick = () => {
    const s = terminal.scene;
    taken();
    s.touched = true;
    terminal.input.focus({ preventScroll: true });
    s.play(keys, 60);
  };
}
function taken() {
  if (terminal.scene) terminal.scene.ready = false;
  offer(null);
}

const SPELL = 'Spell check';
const TRY = [
  ['Ask for a fix', [...typed('fix the retry loop'), 300, '\r']],
  ['Draw a diagram', [...typed('draw it'), 300, '\r']],
  ['Ask on the side', [...typed('/side what is this?'), 300, '\r']],
  [SPELL, [...typed('teh retry loop dosen’t stop wehn the the server is gone'), 900, '\x07']],
  ['Read the diff', [X, 'd']],
  ['Swap the pet', [...typed('/pets'), 200, '\r', 700, DOWN, 900, DOWN]],
];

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

// Says where messages go before anybody writes one.
root.classList.toggle('model', !!REPLIES);
if (REPLIES) for (const b of document.querySelectorAll('[data-model]')) b.textContent = b.dataset.model;

layout();
go(Math.max(0, named(location.hash)));

try {
  const wait = document.querySelector('.wait');
  await load((n) => { wait.textContent = `Drawing blood… ${(n / 1e6).toFixed(1)} MB`; });
  wait.remove();
  terminal = new Terminal($('term'), {
    size: 11.5,
    room: () => room,
    file,
    spell: async (request) => (await import('./spelling.js?v=dev')).answer(request),
    onwish(wish, from) { if (wish.theme) wear(wish.theme, from); },
    onkey: taken,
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
  $('chips').append(...TRY.map(([label, keys]) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.textContent = label;
    if (label === SPELL) $('proof').onclick = () => { scrollTo({ top: 0 }); go(STEPS.length - 1); b.click(); };
    b.onclick = async () => {
      // This step may still be on its way.
      const i = step;
      if (moving) perform();
      const s = await prepare(i);
      if (i !== step) return;
      s.touched = true;
      // Leave whatever is open first, as a person would.
      // If somebody types or picks another one meanwhile, that wins.
      if (!await s.play([CLOSED, ALONE])) return;
      // Ctrl-C clears a draft. With none it would ask to quit.
      if (/› .*\S/.test(s.text()) && !/› (Ask Codex|Answer above|Or type|Tab to reply)/.test(s.text()) && !await s.play(['\x03'], 120)) return;
      if (matchMedia('(hover: hover)').matches) terminal.input.focus({ preventScroll: true });
      s.play(keys, 38);
    };
    return b;
  }));
  layout();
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
