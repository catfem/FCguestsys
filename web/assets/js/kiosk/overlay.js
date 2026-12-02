// Draws the annotated face box over the mirrored camera view, and the snapshot portrait.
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

export class FaceOverlay {
  /**
   * @param {HTMLCanvasElement} canvas  Covers the frame element, not mirrored.
   * @param {HTMLVideoElement} video    Mirrored with CSS; we mirror coordinates instead.
   * @param {HTMLElement} frame         The element carrying `has-face`.
   */
  constructor(canvas, video, frame) {
    Object.assign(this, { canvas, video, frame });
  }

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

  clear() {
    this.#prepare();
    this.frame.classList.remove('has-face');
  }

  /**
   * @param {{box: number[], image_size: number[]}} face  Box in frame pixels.
   * @param {'granted'|'refused'|'unknown'|'neutral'} tone
   * @param {string} label  Short uppercase annotation, e.g. "PRIYA RAMAN · 97%".
   */
  draw(face, tone, label) {
    const ctx = this.#prepare();
    this.frame.classList.add('has-face');
    const box = mapBoxToElement(face.box, face.image_size, this.video, this.canvas);
    const width = this.canvas.clientWidth;
    const pad = box.w * 0.1;
    const x = Math.round(width - (box.x + box.w) - pad) + 0.5; // mirror horizontally
    const y = Math.round(box.y - pad) + 0.5;
    const w = Math.round(box.w + pad * 2);
    const h = Math.round(box.h + pad * 2);

    ctx.lineWidth = 1.5;
    ctx.strokeStyle = PAPER;
    ctx.strokeRect(x, y, w, h);

    // Corner ticks in the tone colour make the state readable at a glance.
    ctx.strokeStyle = TONES[tone] ?? TONES.neutral;
    ctx.lineWidth = 4;
    const t = Math.min(18, w / 5);
    for (const [cx, cy, dx, dy] of [[x, y, 1, 1], [x + w, y, -1, 1], [x, y + h, 1, -1], [x + w, y + h, -1, -1]]) {
      ctx.beginPath();
      ctx.moveTo(cx + dx * t, cy);
      ctx.lineTo(cx, cy);
      ctx.lineTo(cx, cy + dy * t);
      ctx.stroke();
    }

    if (!label) return;
    ctx.font = LABEL_FONT;
    const textWidth = Math.ceil(ctx.measureText(label).width);
    const lw = textWidth + 16;
    const lh = 24;
    const lx = Math.max(0, Math.min(x - 0.5, width - lw));
    const ly = y - lh - 6 > 0 ? y - lh - 6 : y + h + 6;
    ctx.fillStyle = TONES[tone] ?? TONES.neutral;
    ctx.fillRect(lx, ly, lw, lh);
    ctx.fillStyle = PAPER;
    ctx.textBaseline = 'middle';
    ctx.fillText(label, lx + 8, ly + lh / 2 + 1);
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
