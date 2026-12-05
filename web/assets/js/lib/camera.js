// Webcam access, frame capture and disconnect detection.

export class CameraError extends Error {
  constructor(message, code) {
    super(message);
    this.name = 'CameraError';
    this.code = code;
  }
}

const REASONS = {
  NotAllowedError: ['Camera access was blocked. Allow the camera for this site in the browser settings, then try again.', 'denied'],
  SecurityError: ['Camera access was blocked. Allow the camera for this site in the browser settings, then try again.', 'denied'],
  NotFoundError: ['No camera is connected to this device.', 'missing'],
  OverconstrainedError: ['No camera is connected to this device.', 'missing'],
  NotReadableError: ['Another application is using the camera. Close it, then try again.', 'busy'],
  AbortError: ['The camera stopped while starting. Try again.', 'busy'],
};

/** The webcams this browser can see (names are empty until the camera has been allowed). */
export async function listCameras() {
  try {
    const devices = await navigator.mediaDevices?.enumerateDevices?.() ?? [];
    return devices.filter((device) => device.kind === 'videoinput' && device.deviceId);
  } catch {
    return [];
  }
}

export class Camera {
  /**
   * @param {HTMLVideoElement} video
   * @param {object} [options]
   * @param {(err: CameraError) => void} [options.onLost]  Called if the camera disconnects.
   * @param {string|null} [options.deviceId]  Which webcam (see listCameras); none: the one facing
   *   the user, as the browser picks it.
   * @param {string} [options.label]  That webcam's name, to find it again if its id changed.
   * @param {number} [options.width]  Ideal width; several webcams on one USB bus need less each.
   */
  constructor(video, { onLost, deviceId = null, label = '', width = 1280 } = {}) {
    this.video = video;
    this.onLost = onLost;
    this.deviceId = deviceId;
    this.label = label;
    this.width = width;
    this.stream = null;
    this.canvas = document.createElement('canvas');
    this.starting = null;
  }

  get active() {
    return Boolean(this.stream?.active && this.video.videoWidth);
  }

  /** The webcam in use: its device id and name (once started). */
  get device() {
    const track = this.stream?.getVideoTracks()[0];
    return track ? { deviceId: track.getSettings?.().deviceId || this.deviceId, label: track.label } : null;
  }

  /** Start (or restart) the camera. Concurrent calls share one attempt. */
  start() {
    this.starting ??= this.#start().finally(() => { this.starting = null; });
    return this.starting;
  }

  async #start() {
    if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
      throw new CameraError('The camera only works over HTTPS or on localhost. Open this page with https://.', 'insecure');
    }
    this.stop();
    const size = { width: { ideal: this.width }, height: { ideal: Math.round((this.width * 3) / 4) } };
    try {
      const deviceId = this.deviceId && await this.#findDevice();
      this.stream = await navigator.mediaDevices.getUserMedia({
        audio: false,
        video: deviceId ? { deviceId: { exact: deviceId }, ...size } : { facingMode: 'user', ...size },
      });
    } catch (err) {
      const [message, code] = REASONS[err.name] ?? [`The camera could not start (${err.message || err.name}).`, 'unknown'];
      throw new CameraError(message, code);
    }

    for (const track of this.stream.getVideoTracks()) {
      track.addEventListener('ended', () => {
        if (this.stream?.getVideoTracks().includes(track)) {
          this.stop();
          this.onLost?.(new CameraError('The camera was disconnected.', 'lost'));
        }
      });
    }

    this.video.muted = true;
    this.video.playsInline = true;
    this.video.srcObject = this.stream;
    if (!this.video.videoWidth) {
      await new Promise((resolve) => this.video.addEventListener('loadedmetadata', resolve, { once: true }));
    }
    await this.video.play().catch(() => {}); // autoplay is muted, so this only fails if detached
  }

  /**
   * The chosen webcam's id now. Browsers keep a webcam's id, but it can change (site data
   * cleared); then the webcam with the same name is the one meant.
   */
  async #findDevice() {
    const cameras = await listCameras();
    if (!cameras.length || cameras.some((camera) => camera.deviceId === this.deviceId)) return this.deviceId;
    const same = this.label && cameras.find((camera) => camera.label === this.label);
    if (same) return same.deviceId;
    throw new CameraError('This camera is not connected.', 'missing');
  }

  stop() {
    const stream = this.stream;
    this.stream = null;
    stream?.getTracks().forEach((track) => track.stop());
    this.video.srcObject = null;
  }

  /**
   * Current frame as JPEG, scaled to at most `maxWidth` px wide. Pass your own `canvas` when
   * capturing often at another size (the face tracker), so callers don't resize each other's.
   */
  async capture({ maxWidth = 640, quality = 0.86, canvas = this.canvas } = {}) {
    const { videoWidth: w, videoHeight: h } = this.video;
    if (!this.stream || !w || !h) return null;
    const scale = Math.min(1, maxWidth / w);
    const width = Math.round(w * scale);
    const height = Math.round(h * scale);
    if (canvas.width !== width) canvas.width = width;
    if (canvas.height !== height) canvas.height = height;
    canvas.getContext('2d').drawImage(this.video, 0, 0, width, height);
    const blob = await new Promise((resolve) => canvas.toBlob(resolve, 'image/jpeg', quality));
    return blob ? { blob, width, height } : null;
  }

  /** `count` frames, `interval` ms apart. Stops early if `signal` aborts. */
  async captureSeries(count, { interval = 450, maxWidth = 960, onProgress, signal } = {}) {
    const blobs = [];
    for (let i = 0; i < count; i += 1) {
      if (signal?.aborted) break;
      if (i > 0) await new Promise((r) => setTimeout(r, interval));
      const frame = await this.capture({ maxWidth, quality: 0.92 });
      if (frame) blobs.push(frame.blob);
      onProgress?.(i + 1, count);
    }
    return blobs;
  }
}

/** Map a box from frame pixels to an element showing the video with `object-fit: cover`. */
export function mapBoxToElement([x, y, w, h], [frameW, frameH], video, element) {
  const { clientWidth: ew, clientHeight: eh } = element;
  const vw = video.videoWidth || frameW;
  const vh = video.videoHeight || frameH;
  const toVideo = vw / frameW;
  const scale = Math.max(ew / vw, eh / vh);
  const dx = (ew - vw * scale) / 2;
  const dy = (eh - vh * scale) / 2;
  return { x: x * toVideo * scale + dx, y: y * toVideo * scale + dy, w: w * toVideo * scale, h: h * toVideo * scale };
}
