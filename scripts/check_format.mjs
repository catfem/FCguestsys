// Checks that the pages show times in the workshop's time zone (web/assets/js/lib/format.js),
// whatever the viewer's own: a mentor abroad must read the same clock as the workshop's wall.
//
//   node scripts/check_format.mjs
process.env.TZ = 'America/Chicago'; // the viewer: Houston, at the championship

const {
  formatDate, formatTime, fromLocalInputValue, isoDate, isSameDay, setTimeZone, toLocalInputValue, wallClock, zoneOffset,
} = await import('../web/assets/js/lib/format.js');

const failures = [];
const same = (got, want, what) => { if (got !== want) failures.push(`${what}: ${JSON.stringify(got)}, not ${JSON.stringify(want)}`); };

const EVENING = '2026-12-21T16:01:00Z'; // 00:01 on the 22nd in Taipei, 10:01 on the 21st in Houston

same(isoDate(EVENING), '2026-12-21', 'before the settings arrive, the browser’s date');
setTimeZone('Asia/Taipei');
same(isoDate(EVENING), '2026-12-22', 'the workshop’s date');
same(wallClock(EVENING).hour, 0, 'midnight is hour 0, not 24');
same(/12:01|00:01/.test(formatTime(EVENING)), true, `just after midnight (${formatTime(EVENING)})`);
same(formatDate('2026-09-01'), formatDate('2026-09-01T04:00:00Z'), 'a plain day is that day everywhere');
same(isSameDay('2026-12-21T16:01:00Z', '2026-12-22T15:59:00Z'), true, 'one workshop day');
same(isSameDay('2026-12-21T15:59:00Z', '2026-12-21T16:01:00Z'), false, 'midnight parts two days');
same(zoneOffset(), 'GMT+8', 'the offset shown');

same(toLocalInputValue('2026-12-22T10:00:00Z'), '2026-12-22T18:00', 'a pass until 18:00');
same(fromLocalInputValue('2026-12-22T18:00'), '2026-12-22T10:00:00.000Z', '18:00 as typed');
same(toLocalInputValue(null), '', 'no time');
same(fromLocalInputValue(''), null, 'nothing typed');

setTimeZone('Not/AZone');
same(isoDate(EVENING), '2026-12-22', 'an unknown zone changes nothing');

// Around daylight-saving changes, and every hour of a year: what is typed is what is shown.
for (const zone of ['America/New_York', 'Australia/Lord_Howe', 'Asia/Kathmandu', 'Asia/Taipei']) {
  setTimeZone(zone);
  for (let at = Date.UTC(2026, 0, 1); at < Date.UTC(2027, 0, 1); at += 3600e3) {
    const shown = toLocalInputValue(new Date(at));
    const back = toLocalInputValue(fromLocalInputValue(shown));
    if (back !== shown) { failures.push(`${zone}: ${shown} came back as ${back}`); break; }
  }
}

if (failures.length) {
  console.error(failures.join('\n'));
  process.exit(1);
}
console.log('Times OK: shown and typed in the workshop’s zone from any browser');
