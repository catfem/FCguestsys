// Continuous scan loop: one request in flight at a time, cancellable, with backoff when the
// server is unreachable. Results that arrive after `pause()` are dropped.
//
// The pace follows who is in view, so people can walk past and be named at a glance:
// - nobody (as far as the face tracker can tell): a scan every few seconds, in case it missed
//   someone;
// - a face nobody has a name for yet: scans back to back, starting the moment the tracker sees
//   it (`wake()`), so the one frame where a passer-by glances at the camera is not missed;
// - everyone in view named (or offered registration): a scan now and then, to notice changes.
import { api, isAbort } from '../lib/api.js';

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

export class Scanner {
  /**
   * @param {object} opts
   * @param {import('../lib/camera.js').Camera} opts.camera
   * @param {() => string} opts.getMode                 'auto' | 'in' | 'out'
   * @param {() => string|null} [opts.getCamera]       the camera's name, for the access log
   * @param {() => boolean} [opts.getCapture]          save the face if it is not recognised
   * @param {(result: object, frame: object) => void} opts.onResult
   * @param {(status: {state: string, latency?: number, retryIn?: number, message?: string}) => void} opts.onConnection
   * @param {() => void} [opts.onLocked]               the server no longer accepts this screen
   * @param {() => boolean} [opts.isEmpty]             nobody in view (scan only now and then)
   * @param {() => boolean} [opts.isUrgent]            a face in view has no name yet (scan at once)
   * @param {number} [opts.interval]                    pause between scans, ms
   * @param {number} [opts.urgentInterval]              pause while a face has no name yet, ms
   * @param {number} [opts.emptyInterval]               between scans while nobody is in view, ms
   * @param {number} [opts.width]                       frame width sent, px: wider finds faces farther away
   */
  constructor({
    camera, getMode, getCamera = () => null, getCapture = () => false, onResult, onConnection, onLocked,
    isEmpty = () => false, isUrgent = () => false, interval = 650, urgentInterval = 30, emptyInterval = 3000, width = 960,
  }) {
    Object.assign(this, {
      camera, getMode, getCamera, getCapture, onResult, onConnection, onLocked, isEmpty, isUrgent, interval, urgentInterval,
      emptyInterval, width,
    });
    this.paused = true;
    this.running = false;
    this.controller = null;
    this.failures = 0;
    this.lastScan = -Infinity; // when the last scan finished
    this.waking = null; // resolves the current nap early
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
    this.wake();
  }

  /** Someone new is in view: stop waiting and scan now (if no scan is in flight). */
  wake() {
    this.waking?.();
  }

  stop() {
    this.running = false;
    this.pause();
  }

  async #loop() {
    while (this.running) {
      if (this.paused || document.hidden || !this.camera.active) {
        await this.#nap(250);
        continue;
      }
      const pause = this.isEmpty() ? this.emptyInterval : this.isUrgent() ? this.urgentInterval : this.interval;
      const due = this.lastScan + pause - performance.now();
      if (due > 0) {
        await this.#nap(Math.min(100, due)); // look again soon: who is in view changes the pace
        continue;
      }
      await this.#scanOnce();
      this.lastScan = performance.now();
    }
  }

  /** Wait `ms`, or less if `wake()` is called. */
  #nap(ms) {
    return new Promise((resolve) => {
      const timer = setTimeout(done, ms);
      const self = this;
      function done() {
        clearTimeout(timer);
        if (self.waking === done) self.waking = null;
        resolve();
      }
      this.waking = done;
    });
  }

  async #scanOnce() {
    const at = performance.now();
    const frame = await this.camera.capture({ maxWidth: this.width });
    if (!frame || this.paused) return;
    frame.at = at; // when the frame was taken, to place its faces among the tracker's

    const form = new FormData();
    form.append('image', frame.blob, 'frame.jpg');
    form.append('mode', this.getMode());
    form.append('capture', String(Boolean(this.getCapture())));
    const name = this.getCamera();
    if (name) form.append('camera', name);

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
        await sleep(retryIn); // not a nap: a new face does not bring the server back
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
