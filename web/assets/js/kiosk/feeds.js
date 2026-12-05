// One webcam of the kiosk: its preview tile and the loops that follow and name the faces in
// front of it. The kiosk runs one feed per camera in use (cameras.js chooses them); each feed
// keeps its own faces, and the panel shows the cards of all of them.
//
// Each feed records in its own direction: the one chosen at the top of the page, or entry only
// or exit only for a camera that watches one way through a door. When the kiosk uses several
// cameras, every scan carries the camera's name, which the access log keeps.
import { Camera } from '../lib/camera.js';
import { $, fromTemplate } from '../lib/dom.js';
import { t, translateDom } from '../lib/i18n.js';
import { FaceOverlay } from './overlay.js';
import { Scanner } from './scanner.js';
import { FaceTracker } from './tracker.js';
import { FaceTracks } from './tracks.js';

const SCAN_WIDTH = 960; // px: wider finds faces farther away
const CAMERA_RETRY = 5000;
const MODE_KEYS = { auto: 'kiosk.modeAuto', in: 'kiosk.modeIn', out: 'kiosk.modeOut' };

export class Feed {
  /**
   * @param {object} opts
   * @param {number} opts.index  0 for the first camera.
   * @param {number} opts.count  How many cameras the kiosk uses.
   * @param {{deviceId: string|null, label: string, name: string, mode: string}} opts.setup
   *   Which webcam, its name ("Front door") and what it records: 'kiosk' (the mode chosen at
   *   the top of the page), 'in' or 'out'.
   * @param {() => string} opts.kioskMode  The mode chosen at the top of the page.
   * @param {(track: object) => {tone: string, label: string}} opts.describe  For face boxes.
   * @param {() => void} opts.onChange  The faces with a card changed.
   * @param {(feed: Feed, result: object, frame: object) => void} opts.onResult  A scan answered.
   * @param {(status: object) => void} opts.onConnection
   * @param {() => void} opts.onLocked  The server no longer accepts this screen.
   * @param {(feed: Feed) => void} opts.onState  The camera started, failed or stopped.
   */
  constructor({ index, count, setup, kioskMode, describe, onChange, onResult, onConnection, onLocked, onState }) {
    Object.assign(this, { index, count, setup, kioskMode, onState });
    this.tile = fromTemplate('camera-tile');
    translateDom(this.tile);
    this.video = $('video', this.tile);
    this.state = 'off'; // 'starting' | 'live' | 'error' | 'off'
    this.error = null; // camera error code, see camera.errors.* in the catalogs
    this.stopped = true;
    this.retryTimer = 0;

    this.camera = new Camera(this.video, {
      deviceId: setup.deviceId,
      label: setup.label,
      width: count > 1 ? SCAN_WIDTH : 1280, // several webcams share the USB bus
      onLost: (err) => this.#failed(err),
    });
    this.tracks = new FaceTracks({
      feed: this,
      onChange,
      onMove: () => this.overlay.wake(),
      // Scans send frames this wide, or the camera's width if it is narrower (never upscaled).
      scanWidth: () => Math.min(SCAN_WIDTH, this.video.videoWidth || SCAN_WIDTH),
    });
    this.overlay = new FaceOverlay($('canvas', this.tile), this.video, this.tile, { tracks: this.tracks, describe });
    this.scanner = new Scanner({
      camera: this.camera,
      getMode: () => this.mode,
      getCamera: () => this.name,
      width: SCAN_WIDTH,
      // Save an unknown face once it has been seen clearly a few times (see tracks.js).
      getCapture: () => this.tracks.wantsCapture(),
      isEmpty: () => this.tracks.empty(),
      isUrgent: () => this.tracks.urgent(),
      onResult: (result, frame) => onResult(this, result, frame),
      onConnection,
      onLocked,
    });
    // Keeps the boxes on the faces between scans. With three or four cameras, a little slower
    // each, so together they do not keep the server busy.
    this.tracker = new FaceTracker({
      camera: this.camera,
      period: count > 2 ? 150 : 100,
      onDetection: (detection, at) => {
        this.tracks.detected(detection, at);
        if (this.tracks.urgent()) this.scanner.wake(); // someone new: scan now, not at the next turn
      },
    });
    $('[data-action="camera-retry"]', this.tile).addEventListener('click', () => this.startCamera());
    this.renderLabel();
  }

  /** What this camera records now: 'auto', 'in' or 'out'. */
  get mode() {
    return this.setup.mode === 'in' || this.setup.mode === 'out' ? this.setup.mode : this.kioskMode();
  }

  /** The camera's name for the access log; none for a kiosk's only, unnamed camera. */
  get name() {
    return this.setup.name || null;
  }

  /** The name shown on the tile and on cards. */
  get title() {
    return this.setup.name || t('kiosk.cameras.defaultName', { n: this.index + 1 });
  }

  start() {
    this.stopped = false;
    this.tracks.start();
    this.scanner.start();
    this.tracker.start();
    this.startCamera();
  }

  stop() {
    this.stopped = true;
    clearTimeout(this.retryTimer);
    this.scanner.stop();
    this.tracker.stop();
    this.camera.stop();
    this.tracks.stop();
    this.tracks.clear();
    this.overlay.reset();
    this.#setState('off');
  }

  async startCamera() {
    if (this.stopped) return;
    clearTimeout(this.retryTimer);
    $('.camera-error', this.tile).hidden = true;
    this.tile.classList.remove('no-video');
    this.error = null;
    this.#setState('starting');
    try {
      await this.camera.start();
      if (this.stopped) this.camera.stop();
      else this.#setState('live');
    } catch (err) {
      this.#failed(err);
    }
  }

  /** Re-render text after a language change, or the kiosk's mode changed. */
  renderLabel() {
    $('[data-field="tile-name"]', this.tile).textContent = this.title;
    $('[data-field="tile-mode"]', this.tile).textContent = t(MODE_KEYS[this.mode]);
    $('.tile-label .sq', this.tile).dataset.tone = { live: 'live', error: 'error' }[this.state] ?? '';
    if (this.error) $('.camera-error-text', this.tile).textContent = t(`camera.errors.${this.error}`);
  }

  #failed(err) {
    if (this.stopped) return;
    this.tile.classList.add('no-video');
    this.tracks.clear();
    this.overlay.reset();
    this.error = err.code ?? 'unknown';
    $('.camera-error', this.tile).hidden = false;
    this.#setState('error');
    // Temporary problems (unplugged, busy) are retried automatically; permission problems are not.
    if (['lost', 'busy', 'missing', 'unknown'].includes(this.error)) {
      this.retryTimer = setTimeout(() => { if (!this.camera.active) this.startCamera(); }, CAMERA_RETRY);
    }
  }

  #setState(state) {
    this.state = state;
    this.renderLabel();
    this.onState(this);
  }
}
