// Who is in front of the camera, face by face.
//
// Two sources feed it. The tracker (/api/kiosk/detect, about ten times a second, boxes only)
// says where faces are; the scanner (/api/kiosk/scan) says who they are, and the server signs
// each of them in or out. A track is one face over time: tracker reports keep it alive and
// moving, and a scan result puts a name on the track its box overlaps. While a face has no name
// yet the scanner scans back to back (see `urgent()`), so someone walking past is named from
// the first frame in which they glance at the camera.
//
// Every face the kiosk takes for one it found ends up on record: named (the server signs them
// in or out), or saved as an unregistered face. The tracker and the scans look for faces at the
// same sizes (see ALSO_AT_WIDTHS on the server), and a face too small for a scan to name is not
// taken for a found face at all: the kiosk asks the person to come closer instead.
//
// One scan that does not know a face proves little: someone walking past is often caught with
// their head turned or blurred. An unknown face is saved once it has been seen clearly a few
// times over half a second, walking or not. It only counts as a stranger (offered registration)
// once it has also stopped, or stayed a while, which a passer-by never does.
//
// A face the server takes for a photo or a screen held up to the camera ("spoof") gets a card
// saying so, until a scan names it or finds it is a real stranger after all. It never takes a
// name off a face: a real person caught in one dark frame keeps the name they were given.
//
// When the tracker stops seeing a face, its track is gone within LOST_MS: that person walked
// off, and their card leaves the panel with them. If the tracker is not answering (an older
// server, or a slow connection), tracks live on scans alone and last a little longer.
//
// Boxes are kept in "units": pixels of the frame scaled to 1000 wide, so frames of different
// sizes (640 px for the tracker, 960 px for scans) compare directly.

const UNITS = 1000;
const LOST_MS = 600; // the tracker has not seen a face for this long: it left
const SCAN_LOST_MS = 2500; // the same when only scans see faces (they come about once a second)
const TRACKER_STALE_MS = 1500; // no tracker report for this long: rely on scans
const HISTORY_MS = 2500; // positions kept to place a scan, whose frame is older than the tracker's
const SAME_FACE = 1; // a face that moved less than one face width between reports is the same
const VELOCITY_WINDOW_MS = 600;
// A stranger: not known in this many clear scans (turned toward the camera, in focus), the
// first of them at least STRANGER_MS ago. Or, for a face never seen clearly, in this many scans
// over STRANGER_BLURRED_MS (say, a dim workshop at night).
const STRANGER_SCANS = 3;
const STRANGER_MS = 1000;
const STRANGER_BLURRED_SCANS = 6;
const STRANGER_BLURRED_MS = 2500;
// Saved as an unregistered face: not known in this many clear scans over at least RECORD_MS.
const RECORD_SCANS = 3;
const RECORD_MS = 500;
// A stranger even if the tracker cannot tell they stand still: in view this long, not known in
// STRANGER_SCANS clear scans. Someone working beside the kiosk, never facing it, is not.
const LINGER_MS = 5000;
// Standing rather than walking past: the face moved less than this many face widths per second,
// measured from where it was up to STOPPED_WINDOW_MS ago (so a box's jitter does not add up).
const STOPPED = 1.5;
const STOPPED_WINDOW_MS = 1000;
// A face already followed stays followed down to this share of the smallest face a scan names,
// so a face at that edge does not flicker between "found" and "come closer".
const KEEP_SMALLER = 0.85;
// Scan back to back for at most this long after a face appears: someone who stays without ever
// facing the camera (working beside the kiosk) does not keep the server busy.
const URGENT_MS = 4000;

// Track ids are unique across every camera's tracks, so a card's buttons find their face.
let nextTrackId = 1;

/** A face not (yet) taken for a stranger: how a track starts, and starts over. */
const NOT_YET_UNKNOWN = {
  unknownScans: 0, // scans that did not know this face
  clearUnknowns: 0, // ... of them with the face turned toward the camera and in focus
  firstUnknownAt: 0,
  firstClearAt: 0,
  stranger: false, // offered registration
  capture: null, // an unrecognised face the server saved
  spoof: false, // the last scan took it for a photo or a screen
};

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
   * @param {() => number} [opts.scanWidth]  Width of the frames scans send, px: the server's
   *   smallest face to name is in those pixels.
   * @param {object} [opts.feed]  The camera these faces are in front of (kept on each track).
   */
  constructor({ onChange, onMove = () => {}, scanWidth = () => 960, feed = null }) {
    Object.assign(this, { onChange, onMove, scanWidth, feed });
    this.tracks = [];
    this.trackerAt = -Infinity; // last report from the tracker (with or without faces)
    this.farAt = -Infinity; // last report of a face too small to name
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
      .filter((track) => !track.dismissed && (track.result || track.stranger || track.spoof))
      .sort((a, b) => a.cardSince - b.cardSince || b.box.x + b.box.w - (a.box.x + a.box.w));
  }

  get(id) {
    return this.tracks.find((track) => track.id === id) ?? null;
  }

  /**
   * Whether the next scan should save an unrecognised face: a face in view was not known in
   * enough clear scans, and no clear photo of it is saved yet (the server saves clear faces
   * only). Walking past or not: every face the kiosk finds ends up on record.
   */
  wantsCapture(now = performance.now()) {
    return this.visible(now).some((track) => !track.result && !track.capture
      && track.clearUnknowns >= RECORD_SCANS && now - track.firstClearAt >= RECORD_MS);
  }

  /**
   * Whether a face in view has no name yet and is not settled as a stranger: scan again at
   * once. Only for a few seconds after it appears.
   */
  urgent(now = performance.now()) {
    return this.visible(now).some((track) => !track.result && !track.stranger && !track.dismissed && now - track.bornAt < URGENT_MS);
  }

  /** Whether a face too small to name is in view (and should come closer). */
  far(now = performance.now()) {
    return now - this.farAt < LOST_MS;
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
    if (track) Object.assign(track, { ...NOT_YET_UNKNOWN, dismissed: false, bornAt: performance.now() });
    this.#changed();
  }

  /**
   * A stranger registered from their saved face (which the server then deletes): drop their
   * "not on file" card; the next scan puts their name on the face.
   */
  forgetCapture(token) {
    for (const track of this.tracks) {
      if (track.capture?.token === token) Object.assign(track, { ...NOT_YET_UNKNOWN, cardSince: 0 });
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
    // The smallest face a scan names, in units (0 from servers that do not say).
    const smallest = ((detection?.min_face_size ?? 0) * UNITS) / Math.max(1, this.scanWidth());
    const live = this.tracks.filter((track) => now - Math.max(track.trackerAt, track.bornAt) < LOST_MS * 2);
    const matched = pair(live, boxes, (track) => this.#predict(track, capturedAt), (box) => box)
      .filter(([, box]) => box.w >= smallest * KEEP_SMALLER);
    for (const [track, box] of matched) this.#move(track, box, capturedAt, now);
    const taken = new Set(matched.map(([, box]) => box));
    for (const box of boxes) {
      if (taken.has(box)) continue;
      // Too small to name: not a face found (no box, no "face found"), just "come closer".
      if (box.w < smallest) this.farAt = now;
      else this.#move(this.#create(box, capturedAt, now), box, capturedAt, now);
    }
    this.#changed();
  }

  /**
   * From the scanner: who the faces in a scanned frame are.
   * @param {object[]} faces  ScanFace objects from /api/kiosk/scan, largest first.
   * @param {{blob: Blob, at: number}} frame  The frame that was scanned, and when it was taken.
   */
  scanned(faces, frame) {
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
      if (face.status === 'recognized') this.#name(track, face, frame, now);
      else if (face.status === 'spoof') {
        if (!track.result && !track.spoof) Object.assign(track, { spoof: true, cardSince: now, dismissed: false });
      } else if (face.status === 'unsure' || face.status === 'checking') {
        // Unsure: as like two people as each other, someone on file but which is too close to
        // call. Checking: named once, and the server waits for another scan to agree before it
        // records them. Either way not a stranger (no "guest or team member?"), and not named
        // yet: keep looking (a face without a name is scanned again at once).
        if (!track.result) track.spoof = false;
      } else if (!track.result) {
        track.spoof = false;
        // An unrecognised scan never takes the name off a face (one bad angle is enough to
        // miss someone); it only counts toward offering registration.
        track.unknownScans += 1;
        if (track.unknownScans === 1) track.firstUnknownAt = frame.at;
        if (face.clear !== false) { // servers from before `clear` call every face clear
          track.clearUnknowns += 1;
          if (track.clearUnknowns === 1) track.firstClearAt = frame.at;
        }
        if (face.capture) track.capture = face.capture;
      }
    }
    this.#changed();
  }

  /**
   * Not known after enough clear looks (or many blurred ones) over a while, and stopped; or
   * not known in clear looks while in view for LINGER_MS.
   */
  #isStranger(track, now) {
    const clearly = track.clearUnknowns >= STRANGER_SCANS;
    if (clearly && now - track.bornAt >= LINGER_MS) return true;
    if (!this.#stopped(track)) return false;
    return (clearly && now - track.firstClearAt >= STRANGER_MS)
      || (track.unknownScans >= STRANGER_BLURRED_SCANS && now - track.firstUnknownAt >= STRANGER_BLURRED_MS);
  }

  /**
   * Standing rather than walking past: how far the face moved over the last second, so the
   * box's jitter from one report to the next does not count as walking.
   */
  #stopped(track) {
    const newest = track.history[track.history.length - 1];
    const oldest = newest && track.history.find((entry) => newest.at - entry.at <= STOPPED_WINDOW_MS);
    const elapsed = newest ? newest.at - oldest.at : 0;
    if (elapsed < 300) return true; // just arrived: too soon to tell (and too soon for a card)
    const widthsPerSecond = (centreDistance(oldest.box, newest.box) * 1000) / elapsed / Math.max(newest.box.w, 1);
    return widthsPerSecond < STOPPED;
  }

  #create(box, at, now) {
    const track = {
      id: nextTrackId++,
      feed: this.feed,
      box,
      capturedAt: at,
      velocity: null,
      history: [],
      bornAt: now,
      trackerAt: -Infinity,
      scanAt: -Infinity,
      result: null, // the ScanFace that named this face
      frame: null, // the scanned frame behind `result`, for the snapshot
      ...NOT_YET_UNKNOWN,
      cardSince: 0,
      dismissed: false,
    };
    this.tracks.push(track);
    return track;
  }

  #name(track, face, frame, now) {
    const same = track.result?.person.id === face.person.id;
    // Keep the decision made when this person arrived ("Signed in at 18:02") rather than the
    // repeats that follow while they stand there; a new decision (say, just approved) replaces it.
    if (same && face.access.repeat) return;
    if (!same) track.cardSince = now;
    track.dismissed = false;
    Object.assign(track, {
      ...NOT_YET_UNKNOWN,
      result: face,
      frame: { blob: frame.blob, box: face.face.box },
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
    for (const track of this.tracks) {
      if (!track.result && !track.stranger && this.#isStranger(track, now)) {
        track.stranger = true;
        track.cardSince = now;
      }
    }
    const cards = this.cards(now);
    const signature = [
      this.visible(now).length > 0,
      this.far(now), // for "come closer"
      ...cards.map((track) => {
        const r = track.result;
        return r
          ? `${track.id}:${r.person.id}:${r.access.at}:${r.access.granted}:${r.access.direction}`
          : `${track.id}:?:${track.capture?.token ?? ''}:${track.spoof}`;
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
