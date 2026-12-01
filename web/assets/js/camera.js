// Webcam access and frame capture.

export class CameraError extends Error {}

export class Camera {
  constructor(video) {
    this.video = video;
    this.stream = null;
    this.canvas = document.createElement('canvas');
  }

  get active() {
    return Boolean(this.stream?.active);
  }

  async start({ deviceId } = {}) {
    if (!navigator.mediaDevices?.getUserMedia) {
      throw new CameraError('Camera API unavailable. Open this page over HTTPS or on localhost.');
    }
    this.stop();
    const video = deviceId
      ? { deviceId: { exact: deviceId } }
      : { facingMode: 'user', width: { ideal: 1280 }, height: { ideal: 720 } };
    try {
      this.stream = await navigator.mediaDevices.getUserMedia({ video, audio: false });
    } catch (err) {
      const reasons = {
        NotAllowedError: 'Camera permission was denied. Allow camera access in your browser settings.',
        NotFoundError: 'No camera was found on this device.',
        NotReadableError: 'The camera is in use by another application.',
      };
      throw new CameraError(reasons[err.name] ?? `Could not start the camera (${err.message}).`);
    }
    this.video.srcObject = this.stream;
    this.video.muted = true;
    this.video.playsInline = true;
    await this.video.play();
    if (!this.video.videoWidth) await new Promise((r) => this.video.addEventListener('loadedmetadata', r, { once: true }));
  }

  stop() {
    this.stream?.getTracks().forEach((t) => t.stop());
    this.stream = null;
    this.video.srcObject = null;
  }

  /** Capture the current frame as a JPEG, scaled so its width is at most `maxWidth`. */
  async capture({ maxWidth = 640, quality = 0.88 } = {}) {
    const { videoWidth: w, videoHeight: h } = this.video;
    if (!w || !h) return null;
    const scale = Math.min(1, maxWidth / w);
    const width = Math.round(w * scale);
    const height = Math.round(h * scale);
    this.canvas.width = width;
    this.canvas.height = height;
    this.canvas.getContext('2d').drawImage(this.video, 0, 0, width, height);
    const blob = await new Promise((resolve) => this.canvas.toBlob(resolve, 'image/jpeg', quality));
    return blob ? { blob, width, height } : null;
  }

  /** Capture `count` frames spaced `interval` ms apart, reporting progress. Returns blobs. */
  async captureSeries(count, { interval = 450, onProgress, maxWidth = 960 } = {}) {
    const blobs = [];
    for (let i = 0; i < count; i += 1) {
      if (i > 0) await new Promise((r) => setTimeout(r, interval));
      const frame = await this.capture({ maxWidth, quality: 0.92 });
      if (frame) blobs.push(frame.blob);
      onProgress?.(i + 1, count);
    }
    return blobs;
  }
}

/** Map a box from captured-frame coordinates to an element using `object-fit: cover`. */
export function mapBoxToElement(box, frameSize, video, element) {
  const [x, y, w, h] = box;
  const [frameW, frameH] = frameSize;
  const { clientWidth: ew, clientHeight: eh } = element;
  const vw = video.videoWidth || frameW;
  const vh = video.videoHeight || frameH;
  const toVideo = vw / frameW;
  const scale = Math.max(ew / vw, eh / vh);
  const dx = (ew - vw * scale) / 2;
  const dy = (eh - vh * scale) / 2;
  return {
    x: x * toVideo * scale + dx,
    y: y * toVideo * scale + dy,
    w: w * toVideo * scale,
    h: h * toVideo * scale,
  };
}
