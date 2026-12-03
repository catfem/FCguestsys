// QR codes from the admin panel's encoder (web/assets/js/lib/qr.js), one per line:
//   <text as base64> <mask> <auto|forced> <rows, "1" for dark, separated by ",">
// for android/test/QrReaderTest.java, so the app is tested on the codes the server's pages draw.
import { qrCode } from '../../web/assets/js/lib/qr.js';

const pin = 'q1w2e3r4t5y6u7i8o9p0a1s2d3f4g5h6j7k8l9z0x1c';
const texts = [
  'fcguestsys://link?s=http%3A%2F%2F192.168.1.20%3A8000&t=Qm9vZ2llV29vZ2llQm9vZ2llV29vZ2ll',
  `fcguestsys://link?s=https%3A%2F%2F192.168.1.20%3A8443&t=Qm9vZ2llV29vZ2llQm9vZ2llV29vZ2ll&p=${pin}`,
  'fcguestsys://link?s=https%3A%2F%2Fbrave-little-robot.trycloudflare.com&t=nxn7Etf7PWQBqT9gJH-S3SngFaCL49ri',
  'FCguestsys',
  '林怡君 · 8806',
  'x'.repeat(400),
];
for (const text of texts) {
  for (const mask of [null, 3]) {
    const code = qrCode(text, { mask });
    const rows = [];
    for (let y = 0; y < code.size; y++) {
      let row = '';
      for (let x = 0; x < code.size; x++) row += code.dark(x, y) ? '1' : '0';
      rows.push(row);
    }
    console.log(`${Buffer.from(text).toString('base64')} ${code.mask} ${mask === null ? 'auto' : 'forced'} ${rows.join(',')}`);
  }
}
