// Checks the kiosk's face tracks (web/assets/js/kiosk/tracks.js) on made-up tracker and scan
// reports, with a fake clock: someone walking past is named at once and never taken for a
// stranger; a stranger is offered registration only once they stop and have been seen clearly.
//
//   node scripts/check_tracks.mjs
import { FaceTracks } from '../web/assets/js/kiosk/tracks.js';

let clock = 1000;
performance.now = () => clock;
const failures = [];
const check = (ok, what) => { if (!ok) failures.push(what); };

const SIZE = [960, 540];
const box = (x, w = 110) => [x, 200, w, w];

/** A face report from the tracker (320 px frames, so boxes are scaled down). */
function detected(tracks, faces) {
  tracks.detected({ image_size: [320, 180], faces: faces.map((b) => ({ box: b.map((v) => v / 3), score: 0.9 })) }, clock);
}

/** A scan of the frame taken now: each face's status ('recognized' / 'unknown') and clarity. */
function scanned(tracks, faces) {
  tracks.scanned(faces.map(({ at, status, clear = true, capture = null }) => ({
    status,
    clear,
    capture,
    face: { box: at, image_size: SIZE },
    person: status === 'recognized' ? { id: 7, full_name: 'Amy Lin' } : null,
    access: status === 'recognized' ? { granted: true, direction: 'in', at: 'now', repeat: false } : null,
  })), { at: clock, blob: null });
}

/** Run `ms` of time in 10 ms steps; `each(t)` reports what the tracker and scanner see. */
function run(tracks, ms, each) {
  for (let t = 0; t < ms; t += 10) {
    clock += 10;
    each(t);
  }
}

function walkingPast(status, clear = true) {
  const tracks = new FaceTracks({ onChange: () => {} });
  let urgentAtStart = null;
  let card = false;
  let capture = false;
  run(tracks, 1500, (t) => {
    const at = box(-110 + t * 0.7); // 700 px/s: across the frame in about 1.5 s
    if (t % 100 === 0) detected(tracks, [at]);
    if (t === 0) urgentAtStart = tracks.urgent();
    if (t % 50 === 20) {
      capture ||= tracks.wantsCapture();
      scanned(tracks, [{ at, status, clear }]);
    }
    card ||= tracks.cards().some((c) => !c.result);
  });
  return { tracks, urgentAtStart, card, capture };
}

// 1. A team member walking past: named on the first scan, which starts at once.
{
  const tracks = new FaceTracks({ onChange: () => {} });
  detected(tracks, [box(300)]);
  check(tracks.urgent(), 'a new face is urgent (scan now)');
  scanned(tracks, [{ at: box(300), status: 'recognized' }]);
  check(tracks.cards().length === 1 && tracks.cards()[0].result, 'a recognised face gets its card at once');
  check(!tracks.urgent(), 'a named face is not urgent');
}

// 2. A stranger walking past without stopping: never a card, never a saved photo.
{
  const { urgentAtStart, card, capture } = walkingPast('unknown');
  check(urgentAtStart, 'a stranger walking past is scanned at once');
  check(!card, 'a stranger walking past gets no "not on file" card');
  check(!capture, 'a stranger walking past is not saved');
}

// 3. A stranger who stops: offered registration after a second of clear views, photo saved.
{
  const tracks = new FaceTracks({ onChange: () => {} });
  let cardAt = null;
  let captureAt = null;
  run(tracks, 2000, (t) => {
    if (t % 100 === 0) detected(tracks, [box(400 + (t % 200 ? 2 : 0))]); // small jitter
    if (t % 50 === 20) {
      if (captureAt === null && tracks.wantsCapture()) captureAt = t;
      scanned(tracks, [{ at: box(400), status: 'unknown', capture: captureAt !== null ? { token: 'x' } : null }]);
    }
    if (cardAt === null && tracks.cards().some((c) => !c.result)) cardAt = t;
  });
  check(cardAt !== null && cardAt >= 1000 && cardAt <= 1200, `a standing stranger gets a card after about a second (got ${cardAt} ms)`);
  check(captureAt !== null && captureAt <= cardAt, `their photo is saved by the time the card shows (asked at ${captureAt} ms)`);
  check(!tracks.urgent(), 'a stranger with a card is not urgent');
}

// 4. Someone standing with their head turned (unclear faces): not a stranger after a second...
{
  const tracks = new FaceTracks({ onChange: () => {} });
  let cardAt = null;
  run(tracks, 3000, (t) => {
    if (t % 100 === 0) detected(tracks, [box(400)]);
    if (t % 50 === 20) scanned(tracks, [{ at: box(400), status: 'unknown', clear: false }]);
    if (cardAt === null && tracks.cards().some((c) => !c.result)) cardAt = t;
  });
  // ... only after the longer wait for faces never seen clearly.
  check(cardAt !== null && cardAt >= 2500, `a face never seen clearly waits longer for a card (got ${cardAt} ms)`);
}

// 5. A glance: blurred while walking, then one clear frame names them.
{
  const tracks = new FaceTracks({ onChange: () => {} });
  let named = null;
  run(tracks, 1200, (t) => {
    const at = box(100 + t * 0.6);
    if (t % 100 === 0) detected(tracks, [at]);
    if (t % 50 === 20) {
      const glance = t >= 600 && t < 700;
      scanned(tracks, [{ at, status: glance ? 'recognized' : 'unknown', clear: glance }]);
    }
    if (named === null && tracks.cards().some((c) => c.result)) named = t;
  });
  check(named !== null && named >= 600 && named < 700, `the glance names them (at ${named} ms)`);
  check(!tracks.cards().some((c) => !c.result), 'no stranger card before or after the glance');
}

// 6. Someone who never faces the camera: scanned back to back only for a few seconds.
{
  const tracks = new FaceTracks({ onChange: () => {} });
  let urgentUntil = null;
  run(tracks, 6000, (t) => {
    if (t % 100 === 0) detected(tracks, [box(400)]);
    if (tracks.urgent()) urgentUntil = t;
  });
  check(urgentUntil !== null && urgentUntil < 4100, `urgent scanning stops after a few seconds (until ${urgentUntil} ms)`);
}

if (failures.length) {
  for (const f of failures) console.error(`FAIL ${f}`);
  process.exit(1);
}
console.log('Tracks OK: walk-by, stranger, glance and back-to-back limits');
