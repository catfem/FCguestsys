// Keeps the face box on a moving face. About ten times a second it sends a small frame to
// /api/kiosk/detect, which only finds faces (a few milliseconds on the server, nothing kept),
// and hands the answer to the overlay, which glides the box between answers. The frames are
// 640 px wide: the server looks for faces at the same sizes in them as in a scan's, so every
// face that gets a box is one a scan can name.
//
// It runs beside the recognition scanner and never affects it: one request in flight at a
// time, quiet while the tab is hidden or the camera is off, and slower when the server is.
import { api, isAbort } from '../lib/api.js';

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

export class FaceTracker {
  /**
   * @param {object} opts
   * @param {import('../lib/camera.js').Camera} opts.camera
   * @param {(detection: {image_size: number[], faces: {box: number[], score: number}[]}, capturedAt: number) => void} opts.onDetection
   * @param {number} [opts.width]   frame width sent to the server, px
   * @param {number} [opts.period]  aim for one detection per this many ms
   */
  constructor({ camera, onDetection, width = 640, period = 100 }) {
    Object.assign(this, { camera, onDetection, width, period });
    this.canvas = document.createElement('canvas');
    this.running = false;
    this.controller = null;
    this.failures = 0;
  }

  start() {
    if (this.running) return;
    this.running = true;
    this.#loop();
  }

  stop() {
    this.running = false;
    this.controller?.abort();
  }

  async #loop() {
    while (this.running) {
      if (document.hidden || !this.camera.active) {
        await sleep(300);
        continue;
      }
      const started = performance.now();
      await this.#detectOnce();
      const spent = performance.now() - started;
      // Back off while the server is unreachable; the scanner reports that to the person.
      const wait = this.failures ? Math.min(5000, 250 * 2 ** this.failures) : Math.max(20, this.period - spent);
      await sleep(wait);
    }
  }

  async #detectOnce() {
    const capturedAt = performance.now();
    const frame = await this.camera.capture({ maxWidth: this.width, quality: 0.7, canvas: this.canvas });
    if (!frame || !this.running) return;
    const form = new FormData();
    form.append('image', frame.blob, 'frame.jpg');
    this.controller = new AbortController();
    try {
      const detection = await api.postForm('/api/kiosk/detect', form, { signal: this.controller.signal, timeout: 3000 });
      this.failures = 0;
      if (this.running) this.onDetection(detection, capturedAt);
    } catch (err) {
      if (!isAbort(err)) this.failures = Math.min(this.failures + 1, 5);
    } finally {
      this.controller = null;
    }
  }
}
