// The blood behind the page. It is drawn small and shown large, so it stays in
// big square pixels like the headlines, and a full screen of it costs little.
const still = matchMedia('(prefers-reduced-motion: reduce)');
const PIXEL = 4;
const chance = (i) => { const x = Math.sin(i * 127.1 + 11.7) * 43758.5453; return x - Math.floor(x); };
const clamp = (n) => Math.min(1, Math.max(0, n));
const ease = (t) => 1 - (1 - clamp(t)) ** 3;
const blend = (a, b, t) => '#' + [1, 3, 5].map((i) => Math.round(parseInt(a.slice(i, i + 2), 16) * (1 - t) + parseInt(b.slice(i, i + 2), 16) * t).toString(16).padStart(2, '0')).join('');

const ink = {};
export function dye(accent, base) {
  Object.assign(ink, { body: accent, shade: blend(accent, '#000000', 0.26), shine: blend(accent, '#ffffff', 0.5), deep: blend(accent, base, 0.55) });
}
dye('#ff4456', '#1a0d10');

class Flow {
  constructor(canvas) {
    this.canvas = canvas;
    this.ctx = canvas.getContext('2d');
    new ResizeObserver(() => this.size()).observe(canvas);
    new IntersectionObserver((l) => { this.on = l.at(-1).isIntersecting; this.run(); }).observe(canvas);
  }
  size() {
    const { canvas } = this;
    this.w = canvas.width = Math.ceil(canvas.clientWidth / PIXEL);
    this.h = canvas.height = Math.ceil(canvas.clientHeight / PIXEL);
    this.shape();
    this.draw();
  }
  draw() {
    if (!this.w) return;
    this.ctx.clearRect(0, 0, this.w, this.h);
    this.paint(performance.now() / 1000);
  }
  // Thirty steps a second, and only while there is something to see.
  run() {
    if (still.matches || this.running || !this.on) return;
    this.running = true;
    let last = 0;
    const step = (t) => {
      if (!this.on || this.done) { this.running = false; return; }
      requestAnimationFrame(step);
      if (t - last >= 32) { last = t; this.draw(); }
    };
    requestAnimationFrame(step);
  }
  column(x, from, to, color) {
    const a = Math.round(from), b = Math.round(to);
    if (b <= a) return;
    this.ctx.fillStyle = color;
    this.ctx.fillRect(x, a, 1, b - a);
  }
  // A blob with a pointed top, which is what a falling drop looks like.
  bead(x, y, r, color, stretch = 1.5) {
    for (let dx = -r; dx <= r; dx++) {
      const half = Math.sqrt(Math.max(0, (r + 0.4) ** 2 - dx * dx));
      this.column(x + dx, y - half * (1 + (stretch - 1) * (1 - Math.abs(dx) / (r + 0.5)) ** 1.5), y + half, color);
    }
  }
}

// The hero's blood runs down past the terminal as the page scrolls, and its
// tail follows. `far` counts screens scrolled, `line` is where it starts.
export class Pour extends Flow {
  constructor(canvas) {
    super(canvas);
    this.far = 0;
    this.line = 400;
    this.born = 0;
  }
  set(far, line) {
    if (far === this.far && line === this.line) return;
    Object.assign(this, { far, line, done: far >= 1 });
    // While it runs, the next step picks this up.
    if (this.running && !this.done) return;
    this.draw();
    this.run();
  }
  // The nav is dark on red until the tail has passed it.
  get wet() { return this.top(this.far) * PIXEL < 24; }
  top(far) { return far < 0.1 ? -20 : ((far - 0.1) / 0.8) * (this.h + 24) - 12; }

  shape() {
    const drips = (seed, near, spread) => {
      const list = [];
      for (let x = 3 + Math.floor(chance(seed) * near), k = seed; x < this.w; k++) {
        const big = chance(k * 3 + 1);
        list.push({ x, r: big > 0.72 ? 4 : big > 0.35 ? 3 : 2, long: 0.14 + 0.8 * chance(k * 5 + 2) ** 1.5, rush: 0.5 + chance(k * 7 + 3), beat: 5 + 8 * chance(k * 11 + 4), at: chance(k * 13 + 5) });
        x += near + Math.floor(spread * chance(k * 17 + 6));
      }
      return list;
    };
    this.front = drips(1, 11, 20);
    this.back = drips(400, 9, 17);
  }
  layer(drips, now, { line, color, shade, shine, wave, speed }) {
    const { w, h, far } = this, tail = this.top(far);
    const room = Math.max(12, h - this.line / PIXEL), age = still.matches ? 1 : ease((now - this.born) / 2.6);
    const edge = Float32Array.from({ length: w }, (_, x) => line + 2.6 * Math.sin(x / 15 + wave) + 1.6 * Math.sin(x / 5.7 + wave * 2));
    const base = edge.slice(), cut = (y) => Math.max(tail, y);
    const falling = [];
    for (const d of drips) {
      // It swells, lets a drop go, and draws back.
      const turn = still.matches ? 0.5 : (now / d.beat + d.at) % 1, full = turn < 0.86 ? ease(turn / 0.86) : 1 - ease((turn - 0.86) / 0.14);
      const long = room * d.long * (0.8 + 0.2 * full) * (1 + far * 2.2 * d.rush) * age;
      d.tip = base[Math.min(w - 1, d.x)] + d.r + long;
      d.bulb = d.r * (0.78 + 0.22 * full);
      if (turn >= 0.86 && far < 0.3 && age === 1) falling.push([d, (turn - 0.86) * d.beat]);
      // The body is drawn down towards each drip.
      for (let dx = -d.r * 4; dx <= d.r * 4; dx++) {
        const x = d.x + dx;
        if (x >= 0 && x < w) edge[x] = Math.max(edge[x], base[x] + Math.min(long, d.r * 4.5) * Math.exp(-((dx / (d.r * 1.25)) ** 2)));
      }
    }
    for (let x = 0; x < w; x++) {
      const top = cut(tail + 2.5 * Math.sin(x / 9 + wave) + 1.5 * Math.sin(x / 3.9)), end = edge[x];
      this.column(x, top, end, color);
      if (shade && end > top + 2) this.column(x, Math.max(top, end - 1.4), end, shade);
    }
    for (const d of drips) {
      const neck = Math.max(0, Math.round(d.r * 0.45)), r = Math.round(d.bulb), mid = d.tip - r;
      if (d.tip < tail) continue;
      for (let dx = -neck; dx <= neck; dx++) this.column(d.x + dx, cut(line), mid, color);
      if (mid > tail) {
        this.bead(d.x, mid, r, color, 2.2);
        if (shade) for (let dx = -r + 1; dx <= r; dx++) {
          const end = mid + Math.sqrt(Math.max(0, (r + 0.4) ** 2 - dx * dx));
          this.column(d.x + dx, end - (dx > 0 ? 1.8 : 1), end, shade);
        }
        if (shade && neck) this.column(d.x + neck, cut(edge[Math.min(w - 1, d.x)] - d.r), mid - r, shade);
        if (shine && r > 1) {
          this.column(d.x - Math.ceil(r / 2), mid - 1, mid + 1, shine);
          if (r > 2) this.column(d.x - neck, cut(mid - r * 2 - d.long * 26), mid - r * 1.6, shine);
        }
      }
    }
    // What the tail leaves on the glass: a few long runs, drying to a
    // film at the top, and spots that shrink.
    if (tail > 0 && shine) for (const d of drips) {
      const pick = chance(d.x * 2.3 + 5), spot = h * chance(d.x * 1.7 + 9), since = (tail - spot) / h;
      if (since > 0.02 && since < 0.1 + pick * 0.4) this.bead(d.x + 7, spot + since * h * 0.1, since < 0.1 + pick * 0.2 ? 2 : 1, color, 1);
      if (pick < 0.5) continue;
      const hold = clamp((far - 0.1) * 2.5) * clamp((0.7 - far) * 3.4) * h * (0.12 + 0.5 * d.long), top = tail - hold, r = d.r > 3 ? 2 : 1;
      if (hold < 6) continue;
      // It widens where it joins the body again.
      for (let dx = -7; dx <= 7; dx++) this.column(d.x + dx, tail - 9 * Math.exp(-((dx / 2.6) ** 2)), tail + 4, color);
      this.column(d.x, top, tail, ink.deep);
      this.column(d.x + 1, top + hold * 0.25, tail, ink.deep);
      this.column(d.x, top + hold * 0.45, tail, color);
      this.column(d.x + 1, top + hold * 0.7, tail, color);
      if (r > 1) this.column(d.x - 1, top + hold * 0.8, tail, color);
    }
    for (const [d, s] of falling) {
      const y = d.tip + 210 * s * s * speed;
      if (y < h + 6) {
        this.bead(d.x, y, Math.max(1, d.r - 1), color, 2.4);
        if (shine && d.r > 2) this.column(d.x - 1, y - 1, y, shine);
      }
    }
  }
  paint(now) {
    const { far, h } = this;
    if (far >= 1) return;
    this.born ||= now;
    const line = this.line / PIXEL + far * h * 1.7;
    // Further away it is darker, and slower to get going.
    this.layer(this.back, now, { line: line - far * h * 0.3 + 3, color: ink.deep, wave: 2 + now * 0.05, speed: 0.7 });
    this.layer(this.front, now, { line, color: ink.body, shade: ink.shade, shine: ink.shine, wave: now * 0.07, speed: 1 });
  }
}

// It all ends up in a pool. The surface is a row of springs, so whatever
// touches it makes rings.
export class Pool extends Flow {
  constructor(canvas) {
    super(canvas);
    this.drops = [];
    addEventListener('pointermove', (e) => {
      if (!this.on || still.matches) return;
      const r = canvas.getBoundingClientRect(), y = (e.clientY - r.top) / PIXEL, x = Math.floor((e.clientX - r.left) / PIXEL);
      if (Math.abs(y - this.level) < 14 && this.speed) this.push(x, Math.min(0.5, Math.abs(e.movementX) / 40), 7);
    }, { passive: true });
  }
  shape() {
    this.level = this.h * 0.62;
    this.y = new Float32Array(this.w);
    this.speed = new Float32Array(this.w);
  }
  push(at, force, wide) {
    for (let dx = -wide; dx <= wide; dx++) if (at + dx >= 0 && at + dx < this.w) this.speed[at + dx] += force * Math.cos((dx / wide) * 1.5);
  }
  paint(now) {
    const { w, h, y, speed, level } = this;
    if (!still.matches) {
      for (let k = 0; k < 3; k++) {
        for (let x = 0; x < w; x++) speed[x] = (speed[x] + 0.3 * ((y[x - 1] ?? y[x]) + (y[x + 1] ?? y[x]) - 2 * y[x]) - 0.006 * y[x]) * 0.992;
        for (let x = 0; x < w; x++) y[x] += speed[x];
      }
      if (Math.random() < 0.022) this.drops.push({ x: Math.floor(4 + Math.random() * (w - 8)), y: -4, v: 0.4, r: Math.random() < 0.4 ? 3 : 2 });
    }
    const swell = (x, slow) => 2.4 * Math.sin(x / 26 + now * 0.5 * slow) + 1.4 * Math.sin(x / 11 - now * 0.8 * slow);
    for (let x = 0; x < w; x++) this.column(x, level - 5 + swell(x + 40, 0.6) * 1.3 + y[x] * 0.4, h, ink.deep);
    this.drops = this.drops.filter((d) => {
      d.y += d.v += 0.16;
      if (d.y >= level + y[d.x]) { this.push(d.x, d.r * 0.42, d.r * 2 + 3); return false; }
      this.bead(d.x, d.y, d.r, ink.body, 2.2);
      this.column(d.x - 1, d.y - 1, d.y + 1, ink.shine);
      return true;
    });
    for (let x = 0; x < w; x++) {
      const top = level + swell(x, 1) + y[x], slope = (y[x + 1] ?? y[x]) - (y[x - 1] ?? y[x]) + swell(x + 1, 1) - swell(x - 1, 1);
      this.column(x, top, h, ink.body);
      // Light catches the side of a wave that faces it.
      if (slope < -0.32) this.column(x, top + 1, top + 2, ink.shine);
      else if (slope > 0.32) this.column(x, top, top + 1, ink.shade);
    }
  }
}
