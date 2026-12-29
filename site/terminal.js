// The page plays the part of the terminal: it paints cells, passes on keys and
// the mouse, and holds the clipboard. Everything on screen comes from Forel
// itself, built for WebAssembly from apps/web.

const PET_IDS = 0x800000, NONE = 0xffffffff, HOLDER = 0x10eeee, CLUSTER = 0x80000000;
const PETS = ['codex', 'dewey', 'fireball', 'rocky', 'seedy', 'stacky', 'bsod', 'null-signal', 'boba', 'luma', 'poppy'];
const COLUMNS = 36;
const BOLD = 1, DIM = 2, ITALIC = 4, UNDERLINE = 8, STRIKE = 128, CURL = 256;
const MONO = '"JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, Consolas, monospace';
const MAC = /Mac|iPhone|iPad/.test(navigator.platform);
const enc = new TextEncoder(), dec = new TextDecoder();
const still = matchMedia('(prefers-reduced-motion: reduce)');
const css = (n) => '#' + (n & 0xffffff).toString(16).padStart(6, '0');
const nanos = (ms) => BigInt(Math.round(ms * 1e6));
const clock = () => nanos(performance.now() + 1000);
// Lets everything else that is waiting go first. Timers would take longer.
const breath = () => new Promise((r) => { const c = new MessageChannel(); c.port1.onmessage = () => { c.port1.close(); r(); }; c.port2.postMessage(0); });

let wasm;
const sheets = new Map();

export async function load(progress = () => {}) {
  const res = await (globalThis.forelModule ?? fetch(new URL('forel.wasm', import.meta.url)));
  if (!res.ok) throw new Error('forel.wasm: ' + res.status);
  // Compiles while it downloads, and counts what goes by.
  let got = 0;
  const count = new TransformStream({ transform(chunk, out) { progress((got += chunk.length)); out.enqueue(chunk); } });
  const body = new Response(res.body.pipeThrough(count), { headers: { 'Content-Type': 'application/wasm' } });
  wasm = (await WebAssembly.instantiateStreaming(body, {})).instance.exports;
  wasm.__wasm_call_ctors?.();
}

// Copies text or bytes in for one call, and frees them after it.
function lend(parts, call) {
  const held = parts.map((part) => {
    const data = typeof part === 'string' ? enc.encode(part) : part;
    const at = data.length ? wasm.blood_alloc(data.length, 16) >>> 0 : 0;
    if (data.length) new Uint8Array(wasm.memory.buffer, at, data.length).set(data);
    return [at, data.length];
  });
  try { return call(...held.flat()); }
  finally { for (const [at, n] of held) if (n) wasm.blood_free(at, n); }
}

// Colors come from the program's own table, so the page and the window agree.
const INKS = ['base', 'text', 'accent', 'panel', 'edge', 'muted', 'bright', 'heading', 'green', 'error', 'gold', 'select', 'low', 'mid', 'high', 'hover'];
export const palette = (theme) =>
  Object.fromEntries(INKS.map((name, i) => [name, css(lend([theme], (p, n) => wasm.forel_ink(p, n, i)))]));

function sheet(name, ready) {
  let img = sheets.get(name);
  if (!img) {
    img = new Image();
    img.src = new URL(`pets/${name}.webp`, import.meta.url);
    sheets.set(name, img);
  }
  if (!img.complete) img.addEventListener('load', ready, { once: true });
  return img;
}

// One Forel: its workspace, and the Codex that it talks to, if any. A terminal
// shows one scene at a time and the others keep what they had.
export class Scene {
  constructor(view, codex = null) {
    this.view = view;
    this.art = new Map();
    this.clusters = new Map();
    this.codex = codex;
    // How far its clock runs before the page's, from the waits it skipped.
    this.ahead = 0n;
    this.rests = new Set();
    this.handle = wasm.forel_open(view.cols, view.rows, !!codex);
    if (still.matches) this.set('effects', 'Off');
    codex?.attach(this);
  }

  // Sleeps until something happens or the next frame that Forel asked for.
  wake() {
    if (this.queued || this.closed) return;
    clearTimeout(this.timer);
    this.queued = requestAnimationFrame(() => this.frame());
  }
  frame() {
    cancelAnimationFrame(this.queued);
    this.queued = 0;
    const { view } = this, now = clock() + this.ahead, shown = view.scene === this;
    const due = wasm.forel_frame(this.handle, now, view.cells, view.cols * view.rows * 4);
    this.talk();
    const changed = shown && view.paint();
    if (due && shown && view.seen) {
      const wait = Number(due - now) / 1e6;
      clearTimeout(this.timer);
      this.timer = setTimeout(() => this.wake(), Math.max(16, Math.min(wait, 60000)));
    }
    return changed;
  }
  // Milliseconds for one frame. Browsers round their clock, so it takes the
  // average of a few.
  time() {
    const { view } = this, now = clock() + this.ahead, from = performance.now();
    for (let i = 0; i < 8; i++) wasm.forel_frame(this.handle, now, view.cells, view.cols * view.rows * 4);
    return (performance.now() - from) / 8;
  }
  // Forel answers with how many bytes there are. When they don't fit it keeps
  // them, for a second try with more room.
  read(call) {
    const { view } = this;
    let n = call(view.out, view.room) >>> 0;
    if (n > view.room) {
      view.widen(n);
      n = call(view.out, view.room) >>> 0;
      if (n > view.room) throw new Error(`Forel wants ${n} bytes at once`);
    }
    return n ? dec.decode(new Uint8Array(wasm.memory.buffer, view.out, n)) : '';
  }
  // The characters behind one cell: a flag, an emoji of several, or a letter
  // with its accent. Forel never gives a number to another one.
  cluster(code) {
    let text = this.clusters.get(code);
    if (text === undefined) this.clusters.set(code, text = this.read((p, n) => wasm.forel_cluster(this.handle, code, p, n)));
    return text;
  }
  // A diagram, which Forel draws as SVG. The last one stands in for a new one
  // until the browser has it ready.
  chart(id) {
    let img = this.art.get(id);
    if (!img) {
      const svg = this.read((p, n) => wasm.forel_art(this.handle, id, p, n));
      if (!svg) return null;
      img = new Image();
      img.onload = () => { this.view.prev = null; this.wake(); };
      img.src = 'data:image/svg+xml,' + encodeURIComponent(svg);
      if (this.art.size > 40) this.art.clear();
      this.art.set(id, img);
    }
    return img;
  }
  // What Codex should get, and what the workspace wants from the page.
  talk() {
    const lines = this.read((p, n) => wasm.forel_sent(this.handle, p, n));
    if (lines && this.codex) for (const line of lines.trim().split('\n')) this.codex.hear(JSON.parse(line));
    const wish = JSON.parse(this.read((p, n) => wasm.forel_wish(this.handle, p, n)) || '{}');
    if (wish.copy) navigator.clipboard?.writeText(wish.copy).catch(() => {});
    if (wish.quit) this.view.input.blur();
    // Each conversation gets its own answer, also when two ask at once.
    for (const { chat, open, line, read } of wish.wants ?? []) {
      if (/^https?:/.test(open || '')) window.open(open, '_blank', 'noopener');
      else if (open) this.give('file', open, this.codex?.file(open) ?? '', line, chat);
      if (read) this.give(read, '', this.codex?.read(read) ?? '', 0, chat);
    }
    // Only what visitors write, so nobody loads the words for a script.
    if (wish.spell?.op && this.touched && !this.checking) this.proof(wish);
    this.view.onwish(wish, this);
  }
  // One question at a time. Forel asks the next one as long as it needs an answer.
  async proof({ spell, serial, chat }) {
    this.checking = true;
    const result = await this.view.spell(spell).catch(() => ({ source: 'Unavailable' }));
    this.checking = false;
    this.give('spelling', spell.op, JSON.stringify(result), serial, chat);
  }
  give(kind, path, data, line = 0, chat = '') {
    lend([kind, path, chat, data], (a, b, c, d, e, f, g, h) => wasm.forel_give(this.handle, a, b, c, d, BigInt(line ?? 0), e, f, g, h));
    this.wake();
  }
  set(name, value) { this.give('set', name, value); }
  receive(message) {
    lend([JSON.stringify(message)], (p, n) => wasm.forel_receive(this.handle, p, n));
    this.wake();
  }
  send(text) {
    lend([text], (p, n) => wasm.forel_input(this.handle, clock() + this.ahead, p, n));
    this.wake();
  }
  // Waits, for its script and for whoever plays Codex. In a hurry, only the
  // clock moves.
  async rest(ms) {
    if (!this.fast) {
      await new Promise((done) => {
        const until = performance.now() + ms, end = () => { clearTimeout(timer); this.rests.delete(cut); done(); };
        const cut = () => { this.ahead += nanos(Math.max(0, until - performance.now())); end(); };
        const timer = setTimeout(end, ms);
        this.rests.add(cut);
      });
      return;
    }
    if (this.queued) this.frame();
    this.ahead += nanos(ms);
    await breath();
  }
  hurry() {
    this.fast = true;
    for (const cut of [...this.rests]) cut();
  }
  // A script: text to send, milliseconds to wait, or a question to ask until the
  // answer is yes. It gives way as soon as somebody else takes the keyboard, and
  // gives up on a question after a while. Answers whether it finished.
  async play(script, gap = 90) {
    const turn = this.turn = {};
    this.playing = true;
    for (const part of script) {
      if (typeof part === 'string') { this.send(part); await this.rest(gap); }
      else if (typeof part === 'number') await this.rest(part);
      else for (let left = 200; this.turn === turn && !part(this); left--) {
        if (!left) { console.warn('Gave up waiting for', part); this.playing = false; return false; }
        this.frame();
        await this.rest(60);
      }
      if (this.turn !== turn) return false;
    }
    this.playing = false;
    return true;
  }
  text() {
    this.frame();
    return this.view.text(this);
  }
}

export class Terminal {
  // `room` answers how tall it may be and `wide` how wide, which change with the
  // window. `onenter` answers whether it took an Enter, and `onkey` hears what
  // kind of key was pressed: text, move, chord or another.
  constructor(box, { size, room, wide, spell, onwish = () => {}, onkey = () => {}, onenter = () => false }) {
    Object.assign(this, { box, size, space: room, wide, spell, onwish, onkey, onenter, scenes: [] });
    this.canvas = box.querySelector('canvas');
    this.ghost = box.querySelector('.ghost');
    this.input = box.querySelector('textarea');
    this.aloud = box.querySelector('pre.aloud');
    this.ctx = this.canvas.getContext('2d');
    this.widen(1 << 20);
    this.measure();
    this.grow();
    this.listen();
    this.seen = false;
    new IntersectionObserver((list) => {
      this.seen = list.at(-1).isIntersecting;
      if (this.seen) this.scene?.wake();
    }).observe(box);
    // A canvas doesn't ask for a font before it draws with it.
    Promise.all(['400', '700'].map((w) => document.fonts.load(`${w} 12px "JetBrains Mono"`))).then(() => { this.prev = null; this.scene?.wake(); });
  }
  open(codex) {
    const scene = new Scene(this, codex);
    this.scenes.push(scene);
    return scene;
  }
  close(scene) {
    this.scenes = this.scenes.filter((s) => s !== scene);
    scene.turn = null;
    scene.closed = true;
    clearTimeout(scene.timer);
    cancelAnimationFrame(scene.queued);
    wasm.forel_close(scene.handle);
  }
  // The last picture leaves over the new one.
  leave(frames, duration) {
    const { ghost, canvas } = this;
    if (!this.scene || still.matches) return;
    ghost.width = canvas.width; ghost.height = canvas.height;
    ghost.style.cssText = canvas.style.cssText;
    ghost.getContext('2d').drawImage(canvas, 0, 0);
    ghost.getAnimations().forEach((a) => a.cancel());
    ghost.animate(frames, { duration, easing: 'ease-in-out', fill: 'forwards' });
  }
  show(scene) {
    if (scene === this.scene) return;
    this.leave([{ opacity: 1 }, { opacity: 0 }], 450);
    this.input.blur();
    this.scene = scene;
    this.prev = null;
    scene.frame();
  }
  // Uncovers a side pane from its own edge, then the rest settles around it.
  wipe(scene, side, change) {
    if (scene !== this.scene) { change(); scene.frame(); return; }
    const wide = this.canvas.clientWidth, pane = Math.min(wide, 32 * (this.cw / this.dpr));
    const cut = side === 'left' ? `inset(0 0 0 ${pane}px)` : `inset(0 ${pane}px 0 0)`;
    this.leave([{ clipPath: 'inset(0)', opacity: 1 }, { clipPath: cut, opacity: 1, offset: 0.55 }, { clipPath: cut, opacity: 0 }], 900);
    change();
    scene.frame();
  }

  // Room for what Forel writes. It never gets smaller again.
  widen(bytes) {
    if (this.out) wasm.blood_free(this.out, this.room);
    this.room = Math.max(bytes, 2 * (this.room ?? 0));
    this.out = wasm.blood_alloc(this.room, 16) >>> 0;
  }
  // Whole device pixels for a cell keep the block characters free of seams.
  // Forel needs 36 columns, so in a very narrow window the letters get smaller.
  measure() {
    this.dpr = Math.min(3, Math.max(1, devicePixelRatio || 1));
    this.font = this.size * this.dpr;
    this.cw = Math.round(this.font * 0.6);
    const most = Math.max(4, Math.floor((this.wide() * this.dpr) / COLUMNS));
    if (this.wide() > 0 && this.cw > most) { this.cw = most; this.font = most / 0.6; }
    this.ch = Math.round(this.font * 1.36);
    const fit = (px, cell) => Math.floor((px * this.dpr) / cell);
    this.cols = Math.max(COLUMNS, Math.min(220, fit(this.wide(), this.cw)));
    this.rows = Math.max(13, Math.min(90, fit(this.space(), this.ch)));
    this.canvas.width = this.cols * this.cw;
    this.canvas.height = this.rows * this.ch;
    this.canvas.style.width = this.canvas.width / this.dpr + 'px';
    this.canvas.style.height = this.canvas.height / this.dpr + 'px';
    this.prev = null;
  }
  grow() {
    if (this.cells) wasm.blood_free(this.cells, this.bytes);
    this.bytes = this.cols * this.rows * 16;
    this.cells = wasm.blood_alloc(this.bytes, 16) >>> 0;
  }
  // Answers whether there is now another number of columns or rows.
  fit() {
    const { cols, rows } = this;
    this.ghost.getAnimations().forEach((a) => a.finish());
    this.measure();
    const changed = cols !== this.cols || rows !== this.rows;
    if (changed) {
      this.grow();
      for (const s of this.scenes) wasm.forel_resize(s.handle, this.cols, this.rows);
    }
    this.scene?.frame();
    return changed;
  }
  // A copy of what is on screen. Asking Forel for more can move its memory.
  shot() { return new Uint32Array(wasm.memory.buffer, this.cells, this.cols * this.rows * 4).slice(); }
  text(scene = this.scene) {
    const c = this.shot();
    const rows = [];
    for (let y = 0; y < this.rows; y++) {
      let row = '';
      for (let x = 0; x < this.cols; x++) {
        const code = c[4 * (y * this.cols + x)];
        if (code) row += code === HOLDER ? ' ' : code >= CLUSTER ? scene.cluster(code) : String.fromCodePoint(code);
      }
      rows.push(row.trimEnd());
    }
    return rows.join('\n');
  }
  // Keys wait while a step is still being told, and for a new question. That one
  // takes no keys for a second, in case they were meant for the chat, but here
  // people type their name right away.
  holds({ opening, codex }) { return opening || codex?.expecting || codex?.asking && performance.now() < codex.asked + 1150; }
  // Whatever a person does here ends the performance.
  send(text) {
    const scene = this.scene;
    if (!scene) return;
    if (scene.early || this.holds(scene)) {
      // The place under the pointer may be gone by then.
      if (text.startsWith('\x1b[<')) return;
      if (!scene.early) {
        scene.early = [];
        const wait = setInterval(() => {
          if (!scene.closed && scene.early && this.holds(scene)) return;
          clearInterval(wait);
          this.catchUp(scene);
        }, 40);
      }
      scene.early.push(text);
      return;
    }
    this.pass(scene, text);
  }
  pass(scene, text) {
    scene.turn = null;
    scene.playing = false;
    scene.touched = true;
    scene.send(text);
  }
  catchUp(scene) {
    const keys = scene.early ?? [];
    scene.early = null;
    if (!scene.closed) for (const key of keys) this.pass(scene, key);
  }

  paint() {
    const { ctx, cols, rows, cw, ch } = this;
    const c = this.shot(), old = this.prev, tiles = this.tiles();
    ctx.textBaseline = 'alphabetic';
    let changed = false, font = '';
    const base = Math.round(ch * 0.74), ground = c[2];
    for (let y = 0; y < rows; y++) {
      const from = y * cols * 4, to = from + cols * 4;
      // Rows that did not change stay as they are.
      let same = !!old;
      for (let i = from; same && i < to; i++) same = c[i] === old[i];
      if (same) continue;
      changed = true;
      for (let x = 0; x < cols;) {
        const bg = c[from + 4 * x + 2];
        let end = x + 1;
        while (end < cols && c[from + 4 * end + 2] === bg) end++;
        ctx.fillStyle = css(bg === NONE ? 0x14161b : bg);
        ctx.fillRect(x * cw, y * ch, (end - x) * cw, ch);
        x = end;
      }
      for (let x = 0; x < cols; x++) {
        const at = from + 4 * x, code = c[at], attr = c[at + 3] & 0xffff;
        if (code === HOLDER || !code) continue;
        const ink = css(c[at + 1] === NONE ? 0xe6e6ea : c[at + 1]);
        ctx.fillStyle = ctx.strokeStyle = ink;
        if (attr & (UNDERLINE | CURL)) ctx.fillRect(x * cw, y * ch + base + Math.round(2 * this.dpr), cw, Math.max(1, Math.round(this.dpr)));
        if (attr & STRIKE) ctx.fillRect(x * cw, y * ch + Math.round(ch * 0.52), cw, Math.max(1, Math.round(this.dpr)));
        if (code <= 32) continue;
        ctx.globalAlpha = attr & DIM ? 0.6 : 1;
        const cluster = code >= CLUSTER ? this.scene.cluster(code) : '';
        if (cluster || !this.block(code, x * cw, y * ch)) {
          const face = `${attr & ITALIC ? 'italic ' : ''}${attr & BOLD ? 700 : 400} ${this.font}px ${MONO}`;
          if (face !== font) ctx.font = font = face;
          ctx.fillText(cluster || String.fromCodePoint(code), x * cw, y * ch + base);
        }
        ctx.globalAlpha = 1;
      }
    }
    // A diagram can move while the cells that hold its place stay the same.
    const charts = tiles.filter(([id]) => id < PET_IDS).join();
    changed ||= charts !== this.charts;
    this.charts = charts;
    // A row of a pet shows only where its cells were not drawn over.
    for (const [id, line, w, h, x, y, skip, span] of tiles) {
      if (y >= rows || c[4 * (y * cols + x)] !== HOLDER) continue;
      const n = id - PET_IDS, name = PETS[n >> 12], frame = Math.max(0, n) % 128;
      const img = n < 0 ? this.scene.chart(id) : name && sheet(name, () => { this.prev = null; this.scene.frame(); });
      if (!img?.complete || !img.naturalWidth) continue;
      // A pet is one frame of its sheet, and a diagram is all of its picture.
      const fw = img.naturalWidth / (n < 0 ? 1 : 8), fh = img.naturalHeight / (n < 0 ? 1 : 9);
      const scale = Math.min((w * cw) / fw, (h * ch) / fh), dw = fw * scale, dh = fh * scale;
      ctx.save();
      ctx.beginPath();
      ctx.rect(x * cw, y * ch, span * cw, ch);
      ctx.clip();
      ctx.fillStyle = css(c[4 * (y * cols + x) + 2] === NONE ? ground : c[4 * (y * cols + x) + 2]);
      ctx.fillRect(x * cw, y * ch, span * cw, ch);
      ctx.imageSmoothingQuality = 'high';
      ctx.drawImage(img, (frame % 8) * fw, Math.floor(frame / 8) * fh, fw, fh, (x - skip) * cw + (w * cw - dw) / 2, (y - line) * ch + (h * ch - dh) / 2, dw, dh);
      ctx.restore();
    }
    this.prev = c;
    if (changed) this.telling ??= setTimeout(() => this.tell(), 700);
    return changed;
  }
  // The same as words for screen readers, now and then instead of on every frame.
  tell() {
    const words = this.scene.text().replace(/[\u2500-\u259f]+/g, ' ').replace(/ {3,}/g, '  ').replace(/\n\s*\n/g, '\n').trim();
    this.telling = undefined;
    if (words !== this.aloud.textContent) this.aloud.textContent = words;
  }
  tiles() {
    const n = wasm.forel_tiles(this.scene.handle, this.out, 8 * 512);
    const t = new Uint32Array(wasm.memory.buffer, this.out, n * 8);
    return Array.from({ length: n }, (_, i) => t.slice(8 * i, 8 * i + 8));
  }

  // Lines and blocks have to meet across cells, which no font promises.
  block(code, x, y) {
    const { ctx, cw, ch } = this;
    const part = (n) => Math.round((n * cw) / 8), rise = (n) => Math.round((n * ch) / 8);
    if (code >= 0x2581 && code <= 0x2588) { const h = rise(code - 0x2580); ctx.fillRect(x, y + ch - h, cw, h); return true; }
    if (code >= 0x2589 && code <= 0x258f) { ctx.fillRect(x, y, Math.max(1, part(0x2590 - code)), ch); return true; }
    if (code === 0x2580) { ctx.fillRect(x, y, cw, rise(4)); return true; }
    if (code === 0x2590) { ctx.fillRect(x + part(4), y, cw - part(4), ch); return true; }
    const heavy = code === 0x2501 || code === 0x2503;
    // Which of up, right, down and left each character reaches.
    const arms = { 0x2500: 5, 0x2501: 5, 0x2502: 10, 0x2503: 10, 0x250c: 6, 0x2510: 3, 0x2514: 12, 0x2518: 9, 0x251c: 14, 0x2524: 11, 0x252c: 7, 0x2534: 13, 0x253c: 15, 0x256d: 6, 0x256e: 3, 0x2570: 12, 0x256f: 9 }[code];
    if (!arms) return false;
    const w = Math.max(1, Math.round(this.dpr * (heavy ? 2 : 1))), mx = x + Math.floor((cw - w) / 2), my = y + Math.floor((ch - w) / 2);
    if (code >= 0x256d && code <= 0x2570) {
      const cx = mx + w / 2, cy = my + w / 2, r = cw / 2, right = arms & 4, down = arms & 2;
      ctx.lineWidth = w;
      ctx.beginPath();
      ctx.moveTo(cx, down ? y + ch : y);
      ctx.lineTo(cx, cy + (down ? r : -r));
      ctx.quadraticCurveTo(cx, cy, right ? x + cw : x, cy);
      ctx.stroke();
      return true;
    }
    if (arms & 1) ctx.fillRect(x, my, mx - x + w, w);
    if (arms & 4) ctx.fillRect(mx, my, x + cw - mx, w);
    if (arms & 8) ctx.fillRect(mx, y, w, my - y + w);
    if (arms & 2) ctx.fillRect(mx, my, w, y + ch - my);
    return true;
  }

  listen() {
    const { canvas, input } = this;
    let down = false, last = '';
    // Whoever only tabs past the terminal gets through. It keeps Tab from the
    // first other key on.
    let tabbed = false, passing = false;
    addEventListener('keydown', (e) => { tabbed = e.key === 'Tab'; }, true);
    addEventListener('pointerdown', () => { tabbed = passing = false; }, true);
    const cell = (e) => {
      const r = canvas.getBoundingClientRect();
      const clamp = (n, most) => Math.max(1, Math.min(most, n));
      return [clamp(1 + Math.floor(((e.clientX - r.left) / r.width) * this.cols), this.cols), clamp(1 + Math.floor(((e.clientY - r.top) / r.height) * this.rows), this.rows)];
    };
    const mouse = (button, e, up = false) => {
      const [x, y] = cell(e);
      this.send(`\x1b[<${button + (e.shiftKey ? 4 : 0) + (e.altKey ? 8 : 0)};${x};${y}${up ? 'm' : 'M'}`);
    };
    canvas.addEventListener('pointerdown', (e) => {
      if (e.button) return;
      e.preventDefault();
      // The click that takes the keyboard changes nothing while a script plays or
      // waits for the visitor's turn. A key does.
      const watching = (this.scene?.playing || this.scene?.ready) && document.activeElement !== input;
      input.focus({ preventScroll: true });
      if (watching) return;
      down = true;
      if (e.pointerType === 'mouse') canvas.setPointerCapture(e.pointerId);
      mouse(0, e);
    });
    canvas.addEventListener('pointermove', (e) => {
      const at = cell(e).join();
      if (at === last || (e.pointerType !== 'mouse' && !down)) return;
      last = at;
      // Passing over is not taking over.
      const [x, y] = cell(e);
      if (down) mouse(32, e); else this.scene?.send(`\x1b[<35;${x};${y}M`);
    });
    const lift = (e) => { if (down) { down = false; mouse(0, e, true); } };
    canvas.addEventListener('pointerup', lift);
    canvas.addEventListener('pointercancel', lift);
    // The wheel scrolls the page until the terminal has the keyboard.
    // At the end of what there is to scroll, the page takes it from there.
    let travel = 0, end = 0, idle = 0;
    canvas.addEventListener('wheel', (e) => {
      if (document.activeElement !== input || e.ctrlKey) return;
      const aside = Math.abs(e.deltaX) > Math.abs(e.deltaY), delta = aside ? e.deltaX : e.deltaY;
      const way = Math.sign(delta) * (aside ? 2 : 1);
      if (way !== end) travel = idle = 0;
      end = way;
      if (idle > 5) return;
      e.preventDefault();
      let steps = 0;
      travel += e.deltaMode ? delta * 20 : delta;
      for (; Math.abs(travel) >= 24; travel -= 24 * Math.sign(travel)) {
        mouse((aside ? 66 : 64) + (travel > 0 ? 1 : 0), e);
        steps++;
      }
      if (steps) idle = this.scene.frame() ? 0 : idle + steps;
    }, { passive: false });

    const named = { Enter: '13', Escape: '27', Tab: '9', Backspace: '127' };
    const arrows = { ArrowUp: 'A', ArrowDown: 'B', ArrowRight: 'C', ArrowLeft: 'D', Home: 'H', End: 'F' };
    const tilde = { PageUp: 5, PageDown: 6, Delete: 3, F5: 15, F6: 17, F7: 18, F8: 19 };
    input.addEventListener('keydown', (e) => {
      // Command keys stay with the browser.
      if (e.metaKey || e.isComposing) return;
      if (passing && e.key === 'Tab') return;
      if (!['Shift', 'Control', 'Alt'].includes(e.key)) passing = false;
      const mods = 1 + (e.shiftKey ? 1 : 0) + (e.altKey ? 2 : 0) + (e.ctrlKey ? 4 : 0);
      if (e.key === 'Enter' && mods === 1 && !e.repeat && this.onenter()) { e.preventDefault(); return; }
      let seq = '';
      if (named[e.key]) seq = mods === 1 && e.key === 'Enter' ? '\r' : `\x1b[${named[e.key]};${mods}u`;
      else if (arrows[e.key]) seq = `\x1b[1;${mods}${arrows[e.key]}`;
      else if (tilde[e.key]) seq = `\x1b[${tilde[e.key]};${mods}~`;
      else if (e.key === 'F3') seq = `\x1b[13;${mods}~`;
      else if (e.key.length === 1 && e.ctrlKey) {
        const code = e.key.toLowerCase().codePointAt(0);
        // Away from a Mac, Ctrl-V is how the browser pastes.
        if (code === 118 && !MAC) return;
        // Ctrl-Q also leaves the window, so the keyboard is never stuck here.
        if (code === 113) { e.preventDefault(); input.blur(); return; }
        seq = `\x1b[${code};${mods}u`;
      }
      if (!seq) return;
      e.preventDefault();
      this.send(seq);
      this.onkey(e.key === 'Backspace' ? 'text' : arrows[e.key] || tilde[e.key] ? 'move' : seq === '\x1b[120;5u' ? 'chord' : 'key');
    });
    input.addEventListener('input', (e) => {
      if (e.isComposing) return;
      if (input.value) { this.send(input.value); this.onkey('text'); }
      input.value = '';
    });
    input.addEventListener('compositionend', () => { this.send(input.value); this.onkey('text'); input.value = ''; });
    input.addEventListener('paste', (e) => {
      e.preventDefault();
      this.send(`\x1b[200~${e.clipboardData.getData('text')}\x1b[201~`);
      this.onkey('text');
    });
    input.addEventListener('focus', () => { passing = tabbed; this.box.classList.add('on'); });
    input.addEventListener('blur', () => this.box.classList.remove('on'));
  }
}
