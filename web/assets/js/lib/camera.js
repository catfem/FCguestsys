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

export class Camera {
  /**
   * @param {HTMLVideoElement} video
   * @param {{onLost?: (err: CameraError) => void}} [options]  Called if the camera disconnects.
   */
  constructor(video, { onLost } = {}) {
    this.video = video;
    this.onLost = onLost;
    this.stream = null;
    this.canvas = document.createElement('canvas');
    this.starting = null;
  }

  get active() {
    return Boolean(this.stream?.active && this.video.videoWidth);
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
    try {
      this.stream = await navigator.mediaDevices.getUserMedia({
        audio: false,
        video: { facingMode: 'user', width: { ideal: 1280 }, height: { ideal: 960 } },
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
