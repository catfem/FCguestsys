// The face box over the mirrored camera view, and the snapshot portrait.
//
// The box follows the face: the tracker reports where the face is about ten times a second and
// every animation frame glides the box part of the way there, so it moves smoothly instead of
// jumping. Recognition results only add a tone and a label (the name) to the same box.
import { mapBoxToElement } from '../lib/camera.js';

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
const LOST_MS = 450; // no face reported for this long: fade the box out
const FADE_MS = 160;
const NEW_FACE_JUMP = 1; // moving more than a face width between two reports: somebody else
const TRACKER_FRESH_MS = 400;
// The box aims where the face is heading: its last position plus its velocity times the age of
// that report and the glide delay, so a steadily moving face is not trailed. Capped, so a
// missed report cannot send the box flying.
const MAX_LEAD_MS = 220;

export class FaceOverlay {
  /**
   * @param {HTMLCanvasElement} canvas  Covers the frame element, not mirrored.
   * @param {HTMLVideoElement} video    Mirrored with CSS; we mirror coordinates instead.
   * @param {HTMLElement} frame         The element carrying `has-face`.
   */
  constructor(canvas, video, frame) {
    Object.assign(this, { canvas, video, frame });
    this.target = null; // newest box, in video pixels {x, y, w, h}
    this.shown = null; // box being drawn, gliding toward target
    this.velocity = null; // of the box centre, video px per ms {x, y}
    this.capturedAt = 0; // when the frame behind `target` was taken
    this.seenAt = 0;
    this.trackedAt = -Infinity; // last report from the tracker
    this.alpha = 0;
    this.tone = 'neutral';
    this.label = '';
    this.raf = 0;
    this.lastFrame = 0;
    this.reduceMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false;
  }

  /**
   * From the tracker: where the faces are (largest first) in a frame taken at `capturedAt`.
   * @param {{image_size: number[], faces: {box: number[]}[]}} detection
   * @param {number} capturedAt  performance.now() when the frame was captured
   */
  track(detection, capturedAt = performance.now()) {
    const face = detection?.faces?.[0];
    if (!face) return;
    const box = this.#toVideo(face.box, detection.image_size);
    const previous = this.target;
    const elapsed = capturedAt - this.capturedAt;
    this.trackedAt = performance.now();
    // Where the face should be by now if it kept moving: the yardstick for "same face".
    const expected = previous && this.velocity && elapsed < 600
      ? { x: previous.x + this.velocity.x * elapsed, y: previous.y + this.velocity.y * elapsed, w: previous.w, h: previous.h }
      : previous;
    if (this.#see(box, expected) && previous && elapsed > 20 && elapsed < 600) {
      // Same face: update its velocity, smoothed so detector jitter does not shake the box.
      const vx = (box.x + box.w / 2 - (previous.x + previous.w / 2)) / elapsed;
      const vy = (box.y + box.h / 2 - (previous.y + previous.h / 2)) / elapsed;
      const v = this.velocity ?? { x: vx, y: vy };
      this.velocity = { x: v.x * 0.4 + vx * 0.6, y: v.y * 0.4 + vy * 0.6 };
    } else {
      this.velocity = null;
    }
    this.capturedAt = capturedAt;
  }

  /**
   * From a recognition scan: put a tone and label on the box around this face.
   * @param {{box: number[], image_size: number[]}} face  Box in frame pixels.
   * @param {'granted'|'refused'|'unknown'|'neutral'} tone
   * @param {string} label  Short uppercase annotation, e.g. "LIN YI-JUN · 97%".
   */
  draw(face, tone, label) {
    // A scan's frame is older than the tracker's latest (recognition takes longer), so it only
    // places the box when the tracker has not reported lately; otherwise it would yank it back.
    if (performance.now() - this.trackedAt > TRACKER_FRESH_MS) {
      this.#see(this.#toVideo(face.box, face.image_size));
      this.velocity = null;
    }
    this.tone = tone;
    this.label = label ?? '';
  }

  /** Drop the label and tone (the box keeps following the face). */
  clear() {
    this.tone = 'neutral';
    this.label = '';
  }

  /** Remove the box at once, e.g. when the camera stops. */
  reset() {
    cancelAnimationFrame(this.raf);
    this.raf = 0;
    this.target = this.shown = this.velocity = null;
    this.alpha = 0;
    this.clear();
    this.#prepare();
    this.frame.classList.remove('has-face');
  }

  #toVideo([x, y, w, h], [frameW, frameH]) {
    const scale = (this.video.videoWidth || frameW) / frameW;
    return { x: x * scale, y: y * scale, w: w * scale, h: h * scale };
  }

  /**
   * Take a new face position. Returns false when it is a new face rather than the same one.
   * `expected` is where the last face should be now; by default its last reported position.
   */
  #see(box, expected = this.target) {
    const now = performance.now();
    const visible = Boolean(this.shown && expected && this.alpha > 0);
    // Compare with the reports, not the drawn box, which trails a moving face.
    const jump = visible
      ? Math.hypot(box.x + box.w / 2 - (expected.x + expected.w / 2), box.y + box.h / 2 - (expected.y + expected.h / 2))
      : 0;
    const sameFace = visible && jump <= NEW_FACE_JUMP * Math.max(box.w, expected.w);
    if (!sameFace) {
      // A face appearing, or somebody else: start the box there, without the old label.
      if (visible) this.clear();
      this.shown = { ...box };
    }
    this.target = box;
    this.seenAt = now;
    if (!this.raf) {
      this.lastFrame = now;
      this.raf = requestAnimationFrame(this.#tick);
    }
    return sameFace;
  }

  #tick = (now) => {
    const dt = Math.min(100, Math.max(0, now - this.lastFrame));
    this.lastFrame = now;
    const present = now - this.seenAt < LOST_MS;

    this.alpha = Math.min(1, Math.max(0, this.alpha + (present ? dt : -dt) / FADE_MS));
    if (this.shown && this.target) {
      const aim = { ...this.target };
      if (this.velocity && !this.reduceMotion) {
        const lead = Math.min(MAX_LEAD_MS, now - this.capturedAt + GLIDE_MS);
        aim.x += this.velocity.x * lead;
        aim.y += this.velocity.y * lead;
      }
      const k = this.reduceMotion ? 1 : 1 - Math.exp(-dt / GLIDE_MS);
      for (const key of ['x', 'y', 'w', 'h']) this.shown[key] += (aim[key] - this.shown[key]) * k;
    }

    if (!present && this.alpha === 0) {
      this.reset(); // gone: also forget the label, so the next face starts clean
      return;
    }
    this.#paint();
    this.raf = requestAnimationFrame(this.#tick);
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

  #paint() {
    const ctx = this.#prepare();
    if (!this.shown || !this.video.videoWidth) return;
    this.frame.classList.add('has-face');
    const { videoWidth: vw, videoHeight: vh } = this.video;
    const s = this.shown;
    const box = mapBoxToElement([s.x, s.y, s.w, s.h], [vw, vh], this.video, this.canvas);
    const width = this.canvas.clientWidth;
    const pad = box.w * 0.1;
    const x = Math.round(width - (box.x + box.w) - pad) + 0.5; // mirror horizontally
    const y = Math.round(box.y - pad) + 0.5;
    const w = Math.round(box.w + pad * 2);
    const h = Math.round(box.h + pad * 2);
    const tone = TONES[this.tone] ?? TONES.neutral;

    ctx.globalAlpha = this.alpha;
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

    if (this.label) {
      ctx.font = LABEL_FONT;
      const textWidth = Math.ceil(ctx.measureText(this.label).width);
      const lw = textWidth + 16;
      const lh = 24;
      const lx = Math.max(0, Math.min(x - 0.5, width - lw));
      const ly = y - lh - 6 > 0 ? y - lh - 6 : y + h + 6;
      ctx.fillStyle = tone;
      ctx.fillRect(lx, ly, lw, lh);
      ctx.fillStyle = PAPER;
      ctx.textBaseline = 'middle';
      ctx.fillText(this.label, lx + 8, ly + lh / 2 + 1);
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
