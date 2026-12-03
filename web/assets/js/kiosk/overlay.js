// Face boxes over the mirrored camera view, and the snapshot portrait.
//
// One box per face in view (see tracks.js). Each glides toward where its face is heading, so it
// moves smoothly between the tracker's reports instead of jumping, and fades out when the face
// leaves. Recognition adds a tone and a label (the name) to a box.
import { mapBoxToElement } from '../lib/camera.js';
import { boxInVideo } from './tracks.js';

// Same values as the CSS tokens: 8806 blue, refusal red, charcoal.
const TONES = {
  granted: '#2A6DF4',
  refused: '#E5534B',
  unknown: '#121316',
  neutral: '#121316',
};
const PAPER = '#F2F2F3';
const LABEL_FONT = '500 12px "JetBrains Mono", "Noto Sans TC", ui-monospace, monospace';

const GLIDE_MS = 80; // time constant: the box covers ~70% of the way to a new position in 100 ms
const FADE_MS = 160;
// The box aims where the face is heading: its last position plus its velocity times the age of
// that report and the glide delay, so a steadily moving face is not trailed. Capped, so a
// missed report cannot send the box flying.
const MAX_LEAD_MS = 220;

export class FaceOverlay {
  /**
   * @param {HTMLCanvasElement} canvas  Covers the frame element, not mirrored.
   * @param {HTMLVideoElement} video    Mirrored with CSS; we mirror coordinates instead.
   * @param {HTMLElement} frame         The element carrying `has-face`.
   * @param {object} opts
   * @param {import('./tracks.js').FaceTracks} opts.tracks
   * @param {(track: object) => {tone: string, label: string}} opts.describe  Tone and label of a face.
   */
  constructor(canvas, video, frame, { tracks, describe }) {
    Object.assign(this, { canvas, video, frame, tracks, describe });
    this.drawn = new Map(); // track id -> { track, shown: box in video px, alpha, present }
    this.raf = 0;
    this.lastFrame = 0;
    this.reduceMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false;
  }

  /** Something moved: draw until every box has settled or faded out. */
  wake() {
    if (this.raf) return;
    this.lastFrame = performance.now();
    this.raf = requestAnimationFrame(this.#tick);
  }

  /** Remove every box at once, e.g. when the camera stops. */
  reset() {
    cancelAnimationFrame(this.raf);
    this.raf = 0;
    this.drawn.clear();
    this.#prepare();
    this.frame.classList.remove('has-face');
  }

  /** Where a face's box should be drawn now, in video pixels. */
  #aim(track, now) {
    const vw = this.video.videoWidth;
    const box = boxInVideo(track.box, vw);
    if (track.velocity && !this.reduceMotion) {
      const lead = Math.min(MAX_LEAD_MS, now - track.capturedAt + GLIDE_MS);
      const k = vw / 1000;
      box.x += track.velocity.x * k * lead;
      box.y += track.velocity.y * k * lead;
    }
    return box;
  }

  #tick = (now) => {
    this.raf = 0;
    if (!this.video.videoWidth) return;
    const dt = Math.min(100, Math.max(0, now - this.lastFrame));
    this.lastFrame = now;

    const visible = this.tracks.visible();
    for (const d of this.drawn.values()) d.present = false;
    for (const track of visible) {
      const aim = this.#aim(track, now);
      const d = this.drawn.get(track.id) ?? { shown: { ...aim }, alpha: 0 };
      Object.assign(d, { track, aim, present: true });
      this.drawn.set(track.id, d);
    }
    const k = this.reduceMotion ? 1 : 1 - Math.exp(-dt / GLIDE_MS);
    for (const [id, d] of this.drawn) {
      d.alpha = Math.min(1, Math.max(0, d.alpha + (d.present ? dt : -dt) / FADE_MS));
      if (d.present) for (const key of ['x', 'y', 'w', 'h']) d.shown[key] += (d.aim[key] - d.shown[key]) * k;
      if (!d.present && d.alpha === 0) this.drawn.delete(id);
    }

    const ctx = this.#prepare();
    this.frame.classList.toggle('has-face', visible.length > 0);
    const labels = []; // drawn so far, so a neighbour's label does not cover them
    for (const d of this.drawn.values()) this.#paint(ctx, d, labels);
    const settled = [...this.drawn.values()].every(
      (d) => d.present && d.alpha === 1 && Math.abs(d.aim.x - d.shown.x) < 0.5 && Math.abs(d.aim.y - d.shown.y) < 0.5,
    );
    // Keep animating while anything moves or fades; the tracks wake it again on news.
    if (this.drawn.size && !settled) {
      this.lastFrame = now;
      this.raf = requestAnimationFrame(this.#tick);
    }
  };

  #prepare() {
    const dpr = window.devicePixelRatio || 1;
    const { clientWidth: w, clientHeight: h } = this.canvas;
    if (this.canvas.width !== Math.round(w * dpr) || this.canvas.height !== Math.round(h * dpr)) {
      this.canvas.width = Math.round(w * dpr);
      this.canvas.height = Math.round(h * dpr);
    }
    const ctx = this.canvas.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);
    return ctx;
  }

  #paint(ctx, { shown: s, alpha, track }, labels) {
    const { videoWidth: vw, videoHeight: vh } = this.video;
    const box = mapBoxToElement([s.x, s.y, s.w, s.h], [vw, vh], this.video, this.canvas);
    const width = this.canvas.clientWidth;
    const pad = box.w * 0.1;
    const x = Math.round(width - (box.x + box.w) - pad) + 0.5; // mirror horizontally
    const y = Math.round(box.y - pad) + 0.5;
    const w = Math.round(box.w + pad * 2);
    const h = Math.round(box.h + pad * 2);
    const { tone: toneName, label } = this.describe(track);
    const tone = TONES[toneName] ?? TONES.neutral;

    ctx.globalAlpha = alpha;
    ctx.lineWidth = 1.5;
    ctx.strokeStyle = PAPER;
    ctx.strokeRect(x, y, w, h);

    // Corner ticks in the tone colour make the state readable at a glance.
    ctx.strokeStyle = tone;
    ctx.lineWidth = 4;
    const t = Math.min(18, w / 5);
    for (const [cx, cy, dx, dy] of [[x, y, 1, 1], [x + w, y, -1, 1], [x, y + h, 1, -1], [x + w, y + h, -1, -1]]) {
      ctx.beginPath();
      ctx.moveTo(cx + dx * t, cy);
      ctx.lineTo(cx, cy);
      ctx.lineTo(cx, cy + dy * t);
      ctx.stroke();
    }

    if (label) {
      ctx.font = LABEL_FONT;
      const textWidth = Math.ceil(ctx.measureText(label).width);
      const lw = textWidth + 16;
      const lh = 24;
      const lx = Math.max(0, Math.min(x - 0.5, width - lw));
      // Above the box; below it when there is no room, or when two faces side by side would
      // put their labels on top of each other (on a narrow screen).
      const above = y - lh - 6;
      const below = y + h + 6;
      const overlaps = (ly) => labels.some((r) => lx < r.x + r.w && r.x < lx + lw && ly < r.y + r.h && r.y < ly + lh);
      const ly = above > 0 && !overlaps(above) ? above : !overlaps(below) || above <= 0 ? below : above;
      labels.push({ x: lx, y: ly, w: lw, h: lh });
      ctx.fillStyle = tone;
      ctx.fillRect(lx, ly, lw, lh);
      ctx.fillStyle = PAPER;
      ctx.textBaseline = 'middle';
      ctx.fillText(label, lx + 8, ly + lh / 2 + 1);
    }
    ctx.globalAlpha = 1;
  }
}

/**
 * Draw a 4:5 portrait crop around the face from the scanned frame, mirrored like the preview.
 * Runs entirely in the browser; nothing is uploaded or kept.
 */
export async function drawSnapshot(canvas, blob, box) {
  if (!canvas || !blob || !box || typeof createImageBitmap !== 'function') return;
  let bitmap;
  try {
    bitmap = await createImageBitmap(blob);
    const [bx, by, bw, bh] = box;
    const cropH = Math.min(bitmap.height, bh * 1.9);
    const cropW = Math.min(bitmap.width, cropH * 0.8);
    const cx = bx + bw / 2;
    const cy = by + bh * 0.45;
    const sx = Math.max(0, Math.min(bitmap.width - cropW, cx - cropW / 2));
    const sy = Math.max(0, Math.min(bitmap.height - cropH, cy - cropH / 2));
    const ctx = canvas.getContext('2d');
    ctx.save();
    ctx.translate(canvas.width, 0);
    ctx.scale(-1, 1);
    ctx.filter = 'grayscale(0.15)';
    ctx.drawImage(bitmap, sx, sy, cropW, cropH, 0, 0, canvas.width, canvas.height);
    ctx.restore();
  } catch {
    // A snapshot is decoration; failing to draw it must never break the greeting.
  } finally {
    bitmap?.close?.();
  }
}
