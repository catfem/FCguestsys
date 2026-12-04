package org.frc8806.workshop.qr;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Base64;
import java.util.List;
import java.util.Random;

/**
 * Reads QR codes drawn by the admin panel's encoder (android/test/qr_fixtures.mjs, on stdin) as a
 * camera might see them: turned, tilted, small, blurred, noisy, in shadow, faded, mirrored, damaged
 * and on a busy background. Also checks the Reed-Solomon decoder on its own. Run qr_test.sh.
 */
public final class QrReaderTest {
    private static int failures;
    private static int checks;
    private static final Random RANDOM = new Random(8806);

    /** How to draw one code. */
    private static final class Shot {
        final String name;
        double module = 6;
        double angle;
        double tilt; // the top edge is this much narrower than the bottom (0.2 = 20%)
        boolean mirror;
        int blur;
        double noise;
        boolean shadow;
        boolean faded;
        boolean busy;
        int damage; // modules flipped before drawing
        int width = 640;
        int height = 480;

        Shot(String name) {
            this.name = name;
        }
    }

    public static void main(String[] args) throws Exception {
        reedSolomon();
        roundTrips();
        BufferedReader in = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        String line;
        int codes = 0;
        while ((line = in.readLine()) != null) {
            if (line.isEmpty()) continue;
            String[] parts = line.split(" ");
            String text = new String(Base64.getDecoder().decode(parts[0]), StandardCharsets.UTF_8);
            int mask = Integer.parseInt(parts[1]);
            boolean auto = "auto".equals(parts[2]);
            String[] rows = parts[3].split(",");
            boolean[][] grid = new boolean[rows.length][rows.length];
            for (int y = 0; y < rows.length; y++) {
                for (int x = 0; x < rows.length; x++) grid[y][x] = rows[y].charAt(x) == '1';
            }
            codes++;
            check("grid " + label(text), text, decodeGrid(grid), "");
            // The app's encoder draws exactly what the admin panel draws.
            checkSame("encoder, mask " + mask + " " + label(text), grid, QrEncoder.encode(text, mask));
            if (auto) checkSame("encoder, its own mask " + label(text), grid, QrEncoder.encode(text));
            for (Shot shot : shots(grid.length)) {
                byte[] picture = draw(grid, shot);
                QrReader reader = new QrReader();
                String got = reader.read(picture, shot.width, shot.height, shot.width);
                check(shot.name + " " + label(text), text, got == null ? null : got, reader.why);
            }
        }
        if (codes == 0) {
            System.err.println("No fixtures on stdin: run android/test/qr_test.sh");
            System.exit(2);
        }
        System.out.println(checks + " checks on " + codes + " codes, " + failures + " failed");
        if (failures > 0) System.exit(1);
    }

    private static void checkSame(String what, boolean[][] want, boolean[][] got) {
        checks++;
        if (!java.util.Arrays.deepEquals(want, got)) {
            failures++;
            System.out.println("FAIL " + what + ": different modules");
        }
    }

    /** Every size, up to version 40: what the encoder makes, the decoder reads. */
    private static void roundTrips() {
        StringBuilder text = new StringBuilder();
        for (int length : new int[] {1, 17, 100, 300, 700, 1200, 2000, 2331}) {
            text.setLength(0);
            for (int i = 0; i < length; i++) text.append((char) ('!' + RANDOM.nextInt(90)));
            String want = text.toString();
            boolean[][] grid = QrEncoder.encode(want);
            check("round trip, version " + (grid.length - 17) / 4, want, decodeGrid(grid), "");
        }
        String mixed = "學生 · Ünïcödé · 🙂";
        check("round trip " + label(mixed), mixed, decodeGrid(QrEncoder.encode(mixed)), "");
    }

    private static String decodeGrid(boolean[][] grid) {
        try {
            return QrDecoder.decode(grid);
        } catch (QrDecoder.Unreadable e) {
            return "(unreadable: " + e.getMessage() + ")";
        }
    }

    private static List<Shot> shots(int size) {
        List<Shot> list = new ArrayList<>();
        list.add(new Shot("straight"));
        for (double angle : new double[] {12, 33, 45, 90, 137, 180, 251, 315}) {
            Shot s = new Shot("turned " + angle + "°");
            s.angle = angle;
            s.module = 4.5;
            list.add(s);
        }
        // Version 1 has no alignment pattern, so its fourth corner is a guess: like any reader,
        // only a slight tilt. The phone-link codes are version 6 and up.
        boolean aligned = size > 21;
        Shot tilted = new Shot("tilted");
        tilted.tilt = aligned ? 0.22 : 0.03;
        tilted.angle = 8;
        list.add(tilted);
        Shot tiltedBack = new Shot("tilted the other way");
        tiltedBack.tilt = aligned ? -0.18 : -0.03;
        tiltedBack.angle = 200;
        list.add(tiltedBack);
        Shot small = new Shot("small");
        small.module = size > 45 ? 2.6 : 3;
        list.add(small);
        Shot blurred = new Shot("blurred");
        blurred.blur = 2;
        blurred.module = 7;
        list.add(blurred);
        Shot noisy = new Shot("noisy");
        noisy.noise = 28;
        noisy.angle = 20;
        list.add(noisy);
        Shot shadow = new Shot("half in shadow");
        shadow.shadow = true;
        shadow.angle = 5;
        list.add(shadow);
        Shot faded = new Shot("faded screen");
        faded.faded = true;
        faded.noise = 8;
        list.add(faded);
        Shot mirrored = new Shot("mirrored");
        mirrored.mirror = true;
        mirrored.angle = 30;
        list.add(mirrored);
        Shot damaged = new Shot("damaged");
        damaged.damage = (size - 17) / 2; // well within what level M corrects
        damaged.angle = 60;
        list.add(damaged);
        Shot busy = new Shot("busy background");
        busy.busy = true;
        busy.angle = 15;
        busy.module = 4;
        list.add(busy);
        Shot phone = new Shot("phone frame");
        phone.width = 1280;
        phone.height = 720;
        phone.module = 5;
        phone.angle = 350;
        phone.tilt = aligned ? 0.1 : 0;
        phone.noise = 10;
        phone.blur = 1;
        phone.shadow = true;
        list.add(phone);
        if (size > 57) {
            // A long text makes a big code: it gets a phone camera's frame, not a webcam's.
            for (Shot shot : list) {
                shot.width = 1280;
                shot.height = 720;
            }
        }
        return list;
    }

    private static void check(String what, String want, String got, String why) {
        checks++;
        if (!want.equals(got)) {
            failures++;
            System.out.println("FAIL " + what + ": got " + (got == null ? "nothing, " + why : label(got)));
        }
    }

    private static String label(String text) {
        return '"' + (text.length() > 28 ? text.substring(0, 28) + "…" : text) + '"';
    }

    // ---------------------------------------------------------------------------- drawing
    /** The picture a camera would see: grey levels, one byte per pixel. */
    private static byte[] draw(boolean[][] original, Shot shot) {
        int n = original.length;
        boolean[][] grid = new boolean[n][];
        for (int y = 0; y < n; y++) grid[y] = original[y].clone();
        boolean[][] function = QrDecoder.functionModules((n - 17) / 4);
        for (int i = 0; i < shot.damage; ) {
            int x = RANDOM.nextInt(n);
            int y = RANDOM.nextInt(n);
            if (function[y][x]) continue; // keep the finders, so the code can still be found
            grid[y][x] = !grid[y][x];
            i++;
        }

        // Where the code's corners land in the picture: smaller modules when it would not fit.
        double cos = Math.cos(Math.toRadians(shot.angle));
        double sin = Math.sin(Math.toRadians(shot.angle));
        double room = 0.92 * Math.min(shot.width, shot.height) / ((n + 8) * (Math.abs(cos) + Math.abs(sin)));
        double half = n * Math.min(shot.module, room) / 2;
        double cx = shot.width / 2.0;
        double cy = shot.height / 2.0;
        double[][] corners = {
            {-half * (1 - shot.tilt), -half}, {half * (1 - shot.tilt), -half}, {half, half}, {-half, half},
        };
        double[] to = new double[8];
        for (int i = 0; i < 4; i++) {
            double x = shot.mirror ? -corners[i][0] : corners[i][0];
            double y = corners[i][1];
            to[2 * i] = cx + x * cos - y * sin;
            to[2 * i + 1] = cy + x * sin + y * cos;
        }
        double[] from = {0, 0, n, 0, n, n, 0, n};
        double[] toModules = QrReader.homography(to, from);

        double[] light = new double[shot.width * shot.height];
        for (int py = 0; py < shot.height; py++) {
            for (int px = 0; px < shot.width; px++) {
                double background = shot.busy ? busy(px, py) : 245;
                double sum = 0;
                for (int sy = 0; sy < 3; sy++) {
                    for (int sx = 0; sx < 3; sx++) {
                        double x = px + (sx + 0.5) / 3;
                        double y = py + (sy + 0.5) / 3;
                        double w = toModules[6] * x + toModules[7] * y + 1;
                        double u = (toModules[0] * x + toModules[1] * y + toModules[2]) / w;
                        double v = (toModules[3] * x + toModules[4] * y + toModules[5]) / w;
                        double value;
                        if (u < -4 || v < -4 || u >= n + 4 || v >= n + 4) value = background;
                        else if (u < 0 || v < 0 || u >= n || v >= n) value = 245; // the quiet zone
                        else value = grid[(int) v][(int) u] ? 18 : 245;
                        sum += value;
                    }
                }
                light[py * shot.width + px] = sum / 9;
            }
        }
        for (int i = 0; i < shot.blur; i++) light = boxBlur(light, shot.width, shot.height);
        byte[] out = new byte[light.length];
        for (int py = 0; py < shot.height; py++) {
            for (int px = 0; px < shot.width; px++) {
                double v = light[py * shot.width + px];
                if (shot.faded) v = 95 + v * (175 - 95) / 255;
                if (shot.shadow) v *= 0.35 + 0.65 * px / shot.width; // dark on the left
                if (shot.noise > 0) v += RANDOM.nextGaussian() * shot.noise;
                out[py * shot.width + px] = (byte) Math.max(0, Math.min(255, (int) Math.round(v)));
            }
        }
        return out;
    }

    /** Big grey blocks and stripes, like a desk or a room behind the screen. */
    private static double busy(int x, int y) {
        int block = ((x / 37) * 7 + (y / 29) * 13) % 5;
        double stripes = (x + 2 * y) % 23 < 4 ? 60 : 0;
        return Math.max(0, 40 + block * 45 - stripes);
    }

    private static double[] boxBlur(double[] in, int w, int h) {
        double[] out = new double[in.length];
        for (int y = 0; y < h; y++) {
            for (int x = 0; x < w; x++) {
                double sum = 0;
                int count = 0;
                for (int dy = -1; dy <= 1; dy++) {
                    for (int dx = -1; dx <= 1; dx++) {
                        int xx = x + dx;
                        int yy = y + dy;
                        if (xx < 0 || yy < 0 || xx >= w || yy >= h) continue;
                        sum += in[yy * w + xx];
                        count++;
                    }
                }
                out[y * w + x] = sum / count;
            }
        }
        return out;
    }

    // ------------------------------------------------------------------- Reed-Solomon
    private static void reedSolomon() {
        for (int trial = 0; trial < 300; trial++) {
            int ecc = 7 + RANDOM.nextInt(24);
            int dataLength = 1 + RANDOM.nextInt(120);
            int[] message = new int[dataLength];
            for (int i = 0; i < dataLength; i++) message[i] = RANDOM.nextInt(256);
            int[] block = encode(message, ecc);
            int[] damaged = block.clone();
            int errors = RANDOM.nextInt(ecc / 2 + 1);
            List<Integer> spots = new ArrayList<>();
            for (int i = 0; i < block.length; i++) spots.add(i);
            java.util.Collections.shuffle(spots, RANDOM);
            for (int i = 0; i < errors; i++) damaged[spots.get(i)] ^= 1 + RANDOM.nextInt(255);
            checks++;
            try {
                QrDecoder.ReedSolomon.correct(damaged, ecc);
                if (!java.util.Arrays.equals(damaged, block)) throw new QrDecoder.Unreadable("wrong correction");
            } catch (QrDecoder.Unreadable e) {
                failures++;
                System.out.println("FAIL Reed-Solomon, " + errors + " errors in " + block.length + " with " + ecc + ": " + e.getMessage());
            }
        }
        // More errors than it can correct must not pass as a "correction" to something else silently
        // most of the time; with ecc 30 and 25 errors it should refuse.
        int refused = 0;
        for (int trial = 0; trial < 100; trial++) {
            int[] message = new int[50];
            for (int i = 0; i < message.length; i++) message[i] = RANDOM.nextInt(256);
            int[] block = encode(message, 30);
            for (int i = 0; i < 25; i++) block[i * 3] ^= 1 + RANDOM.nextInt(255);
            try {
                QrDecoder.ReedSolomon.correct(block, 30);
            } catch (QrDecoder.Unreadable expected) {
                refused++;
            }
        }
        checks++;
        if (refused < 95) {
            failures++;
            System.out.println("FAIL Reed-Solomon accepted " + (100 - refused) + " of 100 hopeless blocks");
        }
    }

    /** Systematic Reed-Solomon encoding, as the QR encoder does it. */
    private static int[] encode(int[] message, int ecc) {
        int[] divisor = new int[ecc];
        divisor[ecc - 1] = 1;
        int root = 1;
        for (int i = 0; i < ecc; i++) {
            for (int j = 0; j < ecc; j++) {
                divisor[j] = QrDecoder.ReedSolomon.multiply(divisor[j], root);
                if (j + 1 < ecc) divisor[j] ^= divisor[j + 1];
            }
            root = QrDecoder.ReedSolomon.multiply(root, 2);
        }
        int[] remainder = new int[ecc];
        for (int b : message) {
            int factor = b ^ remainder[0];
            System.arraycopy(remainder, 1, remainder, 0, ecc - 1);
            remainder[ecc - 1] = 0;
            for (int i = 0; i < ecc; i++) remainder[i] ^= QrDecoder.ReedSolomon.multiply(divisor[i], factor);
        }
        int[] block = new int[message.length + ecc];
        System.arraycopy(message, 0, block, 0, message.length);
        System.arraycopy(remainder, 0, block, message.length, ecc);
        return block;
    }
}
