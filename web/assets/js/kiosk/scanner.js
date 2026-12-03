// Continuous scan loop: one request in flight at a time, cancellable, with backoff when the
// server is unreachable. Results that arrive after `pause()` are dropped.
//
// While the face tracker sees nobody, it only scans every few seconds (in case the tracker
// misses a face); as soon as someone appears it scans again within a fraction of a second.
import { api, isAbort } from '../lib/api.js';

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

export class Scanner {
  /**
   * @param {object} opts
   * @param {import('../lib/camera.js').Camera} opts.camera
   * @param {() => string} opts.getMode                 'auto' | 'in' | 'out'
   * @param {() => boolean} [opts.getCapture]          save the face if it is not recognised
   * @param {(result: object, frame: object) => void} opts.onResult
   * @param {(status: {state: string, latency?: number, retryIn?: number, message?: string}) => void} opts.onConnection
   * @param {() => void} [opts.onLocked]               the server no longer accepts this screen
   * @param {() => boolean} [opts.isEmpty]             nobody in view (scan only now and then)
   * @param {number} [opts.interval]                    pause between scans, ms
   * @param {number} [opts.emptyInterval]               between scans while nobody is in view, ms
   */
  constructor({
    camera, getMode, getCapture = () => false, onResult, onConnection, onLocked, isEmpty = () => false,
    interval = 650, emptyInterval = 3000,
  }) {
    Object.assign(this, { camera, getMode, getCapture, onResult, onConnection, onLocked, isEmpty, interval, emptyInterval });
    this.paused = true;
    this.running = false;
    this.controller = null;
    this.failures = 0;
    this.lastScan = -Infinity;
  }

  start() {
    if (this.running) return;
    this.running = true;
    this.#loop();
  }

  pause() {
    this.paused = true;
    this.controller?.abort();
  }

  resume() {
    this.paused = false;
  }

  stop() {
    this.running = false;
    this.pause();
  }

  async #loop() {
    while (this.running) {
      if (this.paused || document.hidden || !this.camera.active) {
        await sleep(250);
        continue;
      }
      if (this.isEmpty() && performance.now() - this.lastScan < this.emptyInterval) {
        await sleep(100);
        continue;
      }
      this.lastScan = performance.now();
      await this.#scanOnce();
      await this.#rest();
    }
  }

  /** The pause between scans, cut short when everyone leaves (nothing left to scan). */
  async #rest() {
    const until = performance.now() + this.interval;
    while (performance.now() < until && !this.paused) {
      if (this.isEmpty()) return;
      await sleep(Math.min(100, until - performance.now()));
    }
  }

  async #scanOnce() {
    const at = performance.now();
    const frame = await this.camera.capture({ maxWidth: 640 });
    if (!frame || this.paused) return;
    frame.at = at; // when the frame was taken, to place its faces among the tracker's

    const form = new FormData();
    form.append('image', frame.blob, 'frame.jpg');
    form.append('mode', this.getMode());
    form.append('capture', String(Boolean(this.getCapture())));

    this.controller = new AbortController();
    const started = performance.now();
    try {
      const result = await api.postForm('/api/kiosk/scan', form, { signal: this.controller.signal, timeout: 10000 });
      this.failures = 0;
      this.onConnection({ state: 'ok', latency: Math.round(performance.now() - started) });
      if (!this.paused) this.onResult(result, frame);
    } catch (err) {
      if (isAbort(err)) return;
      if (err.offline || err.status >= 500) {
        this.failures += 1;
        const retryIn = Math.min(15000, 1000 * 2 ** (this.failures - 1));
        this.onConnection({ state: this.failures > 3 ? 'offline' : 'retrying', retryIn, message: err.message });
        await sleep(retryIn);
      } else if (err.code === 'kiosk_not_paired') {
        // An admin removed this screen from the paired kiosks.
        this.onLocked?.();
      } else {
        // A 4xx for one frame (e.g. a corrupt JPEG) is not a connection problem; carry on.
        console.warn('Scan rejected:', err.message);
      }
    } finally {
      this.controller = null;
    }
  }
}
