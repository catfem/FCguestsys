// Who is in front of the camera, face by face.
//
// Two sources feed it. The tracker (/api/kiosk/detect, about ten times a second, boxes only)
// says where faces are; the scanner (/api/kiosk/scan, about once a second) says who they are,
// and the server signs each of them in or out. A track is one face over time: tracker reports
// keep it alive and moving, and a scan result puts a name on the track its box overlaps.
//
// When the tracker stops seeing a face, its track is gone within LOST_MS: that person walked
// off, and their card leaves the panel with them. If the tracker is not answering (an older
// server, or a slow connection), tracks live on scans alone and last a little longer.
//
// Boxes are kept in "units": pixels of the frame scaled to 1000 wide, so frames of different
// sizes (320 px for the tracker, 640 px for scans) compare directly.

const UNITS = 1000;
const LOST_MS = 600; // the tracker has not seen a face for this long: it left
const SCAN_LOST_MS = 2500; // the same when only scans see faces (they come about once a second)
const TRACKER_STALE_MS = 1500; // no tracker report for this long: rely on scans
const HISTORY_MS = 2500; // positions kept to place a scan, whose frame is older than the tracker's
const SAME_FACE = 1; // a face that moved less than one face width between reports is the same
const VELOCITY_WINDOW_MS = 600;
export const UNKNOWN_CONFIRMATIONS = 2; // unrecognised in this many scans: offer registration

const toUnits = ([x, y, w, h], [width]) => {
  const k = UNITS / width;
  return { x: x * k, y: y * k, w: w * k, h: h * k };
};

const centreDistance = (a, b) => Math.hypot(a.x + a.w / 2 - (b.x + b.w / 2), a.y + a.h / 2 - (b.y + b.h / 2));

/** Pair boxes with tracks, nearest first, each at most once; returns [[track, item], ...]. */
function pair(tracks, items, boxOf, itemBox) {
  const pairs = [];
  for (const track of tracks) {
    const at = boxOf(track);
    for (const item of items) {
      const box = itemBox(item);
      const distance = centreDistance(at, box) / Math.max(at.w, box.w);
      if (distance <= SAME_FACE) pairs.push([distance, track, item]);
    }
  }
  pairs.sort((a, b) => a[0] - b[0]);
  const usedTracks = new Set();
  const usedItems = new Set();
  const matched = [];
  for (const [, track, item] of pairs) {
    if (usedTracks.has(track) || usedItems.has(item)) continue;
    usedTracks.add(track);
    usedItems.add(item);
    matched.push([track, item]);
  }
  return matched;
}

export class FaceTracks {
  /**
   * @param {object} opts
   * @param {(cards: object[]) => void} opts.onChange  The faces with a card changed, or whether
   *   anyone is in view: re-render the panel.
   * @param {() => void} [opts.onMove]  Any update, for the overlay to redraw.
   */
  constructor({ onChange, onMove = () => {} }) {
    Object.assign(this, { onChange, onMove });
    this.tracks = [];
    this.nextId = 1;
    this.trackerAt = -Infinity; // last report from the tracker (with or without faces)
    this.signature = '';
    this.timer = 0;
  }

  start() {
    if (!this.timer) this.timer = setInterval(() => this.#changed(), 100);
  }

  stop() {
    clearInterval(this.timer);
    this.timer = 0;
  }

  /** Forget everyone, e.g. when the camera stops. */
  clear() {
    this.tracks = [];
    this.#changed();
  }

  /** Faces in view now, oldest first. */
  visible(now = performance.now()) {
    return this.tracks.filter((track) => this.#isVisible(track, now));
  }

  /**
   * Faces that get a card: recognised, or unrecognised long enough to offer registration. In
   * the order they arrived; faces named by the same scan in the order they stand on screen,
   * left to right (the preview is mirrored, so right to left in the frame).
   */
  cards(now = performance.now()) {
    return this.visible(now)
      .filter((track) => !track.dismissed && (track.result || track.unknownScans >= UNKNOWN_CONFIRMATIONS))
      .sort((a, b) => a.cardSince - b.cardSince || b.box.x + b.box.w - (a.box.x + a.box.w));
  }

  get(id) {
    return this.tracks.find((track) => track.id === id) ?? null;
  }

  /** Whether the next scan should save an unrecognised face: a stranger is about to get a card. */
  wantsCapture() {
    return this.visible().some(
      (track) => !track.result && track.unknownScans >= UNKNOWN_CONFIRMATIONS - 1 && !track.capture,
    );
  }

  /** Whether anyone is in view, as far as the tracker can tell (false when it cannot). */
  empty(now = performance.now()) {
    return now - this.trackerAt <= TRACKER_STALE_MS && this.visible(now).length === 0;
  }

  /** "Done" on a card: hide it until that face leaves and comes back. */
  dismiss(id) {
    const track = this.get(id);
    if (track) track.dismissed = true;
    this.#changed();
  }

  /** "Scan again" on an unrecognised face: forget the verdict and look again. */
  rescan(id) {
    const track = this.get(id);
    if (track) Object.assign(track, { unknownScans: 0, capture: null, dismissed: false });
    this.#changed();
  }

  /**
   * A stranger registered from their saved face (which the server then deletes): drop their
   * "not on file" card; the next scan puts their name on the face.
   */
  forgetCapture(token) {
    for (const track of this.tracks) {
      if (track.capture?.token === token) Object.assign(track, { unknownScans: 0, capture: null, cardSince: 0 });
    }
    this.#changed();
  }

  /**
   * From the tracker: where the faces are in a frame taken at `capturedAt` (performance.now()).
   * @param {{image_size: number[], faces: {box: number[]}[]}} detection
   */
  detected(detection, capturedAt) {
    const now = performance.now();
    this.trackerAt = now;
    const boxes = (detection?.faces ?? []).map((face) => toUnits(face.box, detection.image_size));
    const live = this.tracks.filter((track) => now - Math.max(track.trackerAt, track.bornAt) < LOST_MS * 2);
    const matched = pair(live, boxes, (track) => this.#predict(track, capturedAt), (box) => box);
    for (const [track, box] of matched) this.#move(track, box, capturedAt, now);
    const taken = new Set(matched.map(([, box]) => box));
    for (const box of boxes) {
      if (!taken.has(box)) this.#move(this.#create(box, capturedAt, now), box, capturedAt, now);
    }
    this.#changed();
  }

  /**
   * From the scanner: who the faces in a scanned frame are.
   * @param {object[]} faces  ScanFace objects from /api/kiosk/scan, largest first.
   * @param {{blob: Blob, at: number}} frame  The frame that was scanned, and when it was taken.
   * @param {object|null} site  Who is in the workshop, from the same scan.
   */
  scanned(faces, frame, site = null) {
    const now = performance.now();
    const items = faces.map((face) => ({ face, box: toUnits(face.face.box, face.face.image_size) }));
    const matched = pair(this.tracks, items, (track) => this.#boxAt(track, frame.at), (item) => item.box);
    const taken = new Set(matched.map(([, item]) => item));
    for (const item of items) {
      // A face the tracker never reported: give it a track. While the tracker is working, it
      // gets a card only once the tracker sees it too, so someone who just left does not flash
      // back for a moment.
      if (!taken.has(item)) matched.push([this.#create(item.box, frame.at, now), item]);
    }
    for (const [track, { face, box }] of matched) {
      track.scanAt = Math.max(track.scanAt, frame.at);
      if (track.trackerAt < frame.at) this.#remember(track, box, frame.at);
      if (face.status === 'recognized') this.#name(track, face, frame, site, now);
      else if (!track.result) {
        // An unrecognised scan never takes the name off a face (one bad angle is enough to
        // miss someone); it only counts toward offering registration.
        track.unknownScans += 1;
        if (face.capture) track.capture = face.capture;
        if (track.unknownScans >= UNKNOWN_CONFIRMATIONS && !track.cardSince) track.cardSince = now;
      }
    }
    this.#changed();
  }

  #create(box, at, now) {
    const track = {
      id: this.nextId++,
      box,
      capturedAt: at,
      velocity: null,
      history: [],
      bornAt: now,
      trackerAt: -Infinity,
      scanAt: -Infinity,
      result: null, // the ScanFace that named this face
      frame: null, // the scanned frame behind `result`, for the snapshot
      site: null,
      unknownScans: 0,
      capture: null, // an unrecognised face the server saved
      cardSince: 0,
      dismissed: false,
    };
    this.tracks.push(track);
    return track;
  }

  #name(track, face, frame, site, now) {
    const same = track.result?.person.id === face.person.id;
    // Keep the decision made when this person arrived ("Signed in at 18:02") rather than the
    // repeats that follow while they stand there; a new decision (say, just approved) replaces it.
    if (same && face.access.repeat) return;
    if (!same) track.cardSince = now;
    track.dismissed = false;
    Object.assign(track, {
      result: face,
      frame: { blob: frame.blob, box: face.face.box },
      site,
      unknownScans: 0,
      capture: null,
    });
  }

  #move(track, box, at, now) {
    const previous = track.box;
    const elapsed = at - track.capturedAt;
    if (track.trackerAt > -Infinity && elapsed > 20 && elapsed < VELOCITY_WINDOW_MS) {
      // Smoothed, so detector jitter does not shake the box.
      const vx = (box.x + box.w / 2 - (previous.x + previous.w / 2)) / elapsed;
      const vy = (box.y + box.h / 2 - (previous.y + previous.h / 2)) / elapsed;
      const v = track.velocity ?? { x: vx, y: vy };
      track.velocity = { x: v.x * 0.4 + vx * 0.6, y: v.y * 0.4 + vy * 0.6 };
    } else {
      track.velocity = null;
    }
    track.box = box;
    track.capturedAt = at;
    track.trackerAt = now;
    this.#remember(track, box, at);
  }

  #remember(track, box, at) {
    track.history.push({ at, box });
    track.history.sort((a, b) => a.at - b.at);
    const newest = track.history[track.history.length - 1].at;
    track.history = track.history.filter((entry) => newest - entry.at <= HISTORY_MS);
  }

  /** Where a face should be at `at`, if it kept moving. */
  #predict(track, at) {
    const elapsed = at - track.capturedAt;
    if (!track.velocity || elapsed <= 0 || elapsed > VELOCITY_WINDOW_MS) return track.box;
    const { x, y } = track.velocity;
    return { ...track.box, x: track.box.x + x * elapsed, y: track.box.y + y * elapsed };
  }

  /** Where a face was when an older frame (a scan's) was taken. */
  #boxAt(track, at) {
    let best = null;
    for (const entry of track.history) {
      if (!best || Math.abs(entry.at - at) < Math.abs(best.at - at)) best = entry;
    }
    return best?.box ?? track.box;
  }

  #isVisible(track, now) {
    if (now - this.trackerAt <= TRACKER_STALE_MS) return now - track.trackerAt < LOST_MS;
    return now - Math.max(track.scanAt, track.trackerAt) < SCAN_LOST_MS;
  }

  #changed() {
    const now = performance.now();
    // Drop faces that have left. A face only a scan has seen gets LOST_MS to be confirmed.
    this.tracks = this.tracks.filter(
      (track) => this.#isVisible(track, now) || now - Math.max(track.bornAt, track.trackerAt) < LOST_MS,
    );
    const cards = this.cards(now);
    const signature = [
      this.visible(now).length > 0,
      ...cards.map((track) => {
        const r = track.result;
        return r
          ? `${track.id}:${r.person.id}:${r.access.at}:${r.access.granted}:${r.access.direction}`
          : `${track.id}:?:${track.capture?.token ?? ''}`;
      }),
    ].join('|');
    this.onMove();
    if (signature !== this.signature) {
      this.signature = signature;
      this.onChange(cards);
    }
  }
}

/** A track's box in video pixels, for drawing. */
export function boxInVideo(box, videoWidth) {
  const k = videoWidth / UNITS;
  return { x: box.x * k, y: box.y * k, w: box.w * k, h: box.h * k };
}
