// Checks web/assets/js/lib/qr.js against QR codes made by a reference encoder (Project Nayuki's
// qrcodegen, error correction M): the same version, the same mask, every module the same.
// Run: node scripts/check_qr.mjs
import { createHash } from 'node:crypto';
import { qrCode } from '../web/assets/js/lib/qr.js';

const LINK = 'fcguestsys://link?s=http%3A%2F%2F192.168.1.20%3A8000&t=Qm9vZ2llV29vZ2llQm9vZ2llV29vZ2ll';
const PINNED = 'fcguestsys://link?s=https%3A%2F%2F192.168.1.20%3A8443&t=Qm9vZ2llV29vZ2llQm9vZ2llV29vZ2ll'
  + `&p=${'AbC-_9'.repeat(7)}x`;

// text, forced mask (null = choose), expected version, mask, SHA-256 of the rows as "0101…\n…"
const CASES = [
  ['FCguestsys', null, 1, 2, '2235628b678a630380aefdc7a225a7f659c5066621d5989029473b445f9a208b'],
  [LINK, null, 6, 2, '7c27ae94bc1e907673af73b6095b1e2fa00b54536282b68f4580bacef42e2559'],
  [PINNED, null, 8, 2, '6406baa6d73cf316060ab92a2f48d68b0ef133d4dbb61643c90b3ee5f67e1a2e'],
  ['林怡君 8806', 5, 1, 5, 'cc855ac45c87fe9ba4ba18f4164569b22e30c9f1001632b2e91f63253d9c7add'],
  ['x'.repeat(300), null, 13, 0, 'a6c4c99a50e77d18b6ddfdcbd85fffbd3b4da81e4eabc96b030a3f559d2b7fbb'],
];

let failed = 0;
for (const [text, mask, version, wantMask, digest] of CASES) {
  const code = qrCode(text, { mask });
  const rows = [];
  for (let y = 0; y < code.size; y++) {
    let row = '';
    for (let x = 0; x < code.size; x++) row += code.dark(x, y) ? '1' : '0';
    rows.push(row);
  }
  const got = createHash('sha256').update(rows.join('\n')).digest('hex');
  if (code.version !== version || code.mask !== wantMask || got !== digest) {
    failed++;
    console.error(`QR mismatch for ${JSON.stringify(text.slice(0, 24))}: version ${code.version} (want ${version}), `
      + `mask ${code.mask} (want ${wantMask}), ${got === digest ? 'same' : 'different'} modules`);
  }
}
if (failed) process.exit(1);
console.log(`QR OK: ${CASES.length} codes match the reference encoder`);
