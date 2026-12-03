package org.frc8806.workshop.qr;

import java.nio.charset.StandardCharsets;

/**
 * Makes a QR code (byte mode, error correction level M), the same one the admin panel draws for
 * the same text (web/assets/js/lib/qr.js): a mentor's phone can show a student's link code.
 *
 * <p>Plain Java, no Android classes; {@link #encode} returns the modules, the caller draws them.
 */
public final class QrEncoder {
    private static final int LEVEL_M = 1; // the row of QrDecoder's tables
    private static final int[] ECC_PER_BLOCK_M = {-1, 10, 16, 26, 18, 24, 16, 18, 22, 22, 26, 30, 22,
        22, 24, 24, 28, 28, 26, 26, 26, 26, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28,
        28, 28, 28, 28};
    private static final int[] BLOCKS_M = {-1, 1, 1, 1, 2, 2, 4, 4, 4, 5, 5, 5, 8, 9, 9, 10, 10, 11, 13,
        14, 16, 17, 17, 18, 20, 21, 23, 25, 26, 28, 29, 31, 33, 35, 37, 38, 40, 43, 45, 47, 49};

    private QrEncoder() {}

    /** The modules of the QR code for {@code text} (UTF-8): {@code [y][x]}, true for dark. */
    public static boolean[][] encode(String text) {
        return encode(text, -1);
    }

    /** As {@link #encode(String)}, with one of the eight masks forced (or -1 to choose). */
    public static boolean[][] encode(String text, int forcedMask) {
        byte[] bytes = text.getBytes(StandardCharsets.UTF_8);
        int version = chooseVersion(bytes.length);
        int[] codewords = withErrorCorrection(dataCodewords(bytes, version), version);
        boolean[][] best = null;
        int bestScore = Integer.MAX_VALUE;
        for (int mask = 0; mask < 8; mask++) {
            if (forcedMask >= 0 && mask != forcedMask) continue;
            boolean[][] function = QrDecoder.functionModules(version);
            boolean[][] dark = new boolean[function.length][function.length];
            drawPatterns(dark, version);
            drawCodewords(dark, function, codewords);
            for (int y = 0; y < dark.length; y++) {
                for (int x = 0; x < dark.length; x++) if (!function[y][x] && masked(mask, x, y)) dark[y][x] = !dark[y][x];
            }
            drawFormat(dark, mask);
            int score = forcedMask >= 0 ? 0 : penalty(dark);
            if (score < bestScore) {
                best = dark;
                bestScore = score;
            }
        }
        return best;
    }

    private static int dataCapacity(int version) {
        return QrDecoder.rawCodewords(version) - ECC_PER_BLOCK_M[version] * BLOCKS_M[version];
    }

    private static int chooseVersion(int length) {
        for (int version = 1; version <= 40; version++) {
            int countBits = version <= 9 ? 8 : 16;
            if (4 + countBits + 8L * length <= dataCapacity(version) * 8L) return version;
        }
        throw new IllegalArgumentException("Too long for a QR code: " + length + " bytes");
    }

    private static int[] dataCodewords(byte[] bytes, int version) {
        int capacity = dataCapacity(version);
        int[] out = new int[capacity];
        int[] position = {0};
        put(out, position, 0b0100, 4);
        put(out, position, bytes.length, version <= 9 ? 8 : 16);
        for (byte b : bytes) put(out, position, b & 0xff, 8);
        put(out, position, 0, Math.min(4, capacity * 8 - position[0]));
        put(out, position, 0, (8 - position[0] % 8) % 8);
        for (int i = position[0] / 8, pad = 0xec; i < capacity; i++, pad ^= 0xec ^ 0x11) out[i] = pad;
        return out;
    }

    private static void put(int[] out, int[] position, int value, int length) {
        for (int i = length - 1; i >= 0; i--, position[0]++) {
            if (((value >>> i) & 1) != 0) out[position[0] >>> 3] |= 0x80 >>> (position[0] & 7);
        }
    }

    private static int[] withErrorCorrection(int[] data, int version) {
        int blocks = BLOCKS_M[version];
        int ecc = ECC_PER_BLOCK_M[version];
        int raw = QrDecoder.rawCodewords(version);
        int shortBlocks = blocks - raw % blocks;
        int shortLength = raw / blocks;
        int[] divisor = divisor(ecc);
        int[][] all = new int[blocks][];
        for (int b = 0, k = 0; b < blocks; b++) {
            int dataLength = shortLength - ecc + (b < shortBlocks ? 0 : 1);
            int[] block = new int[shortLength + 1];
            System.arraycopy(data, k, block, 0, dataLength);
            k += dataLength;
            int[] remainder = remainder(block, dataLength, divisor);
            // Short blocks get a gap where the long ones have one more data codeword.
            System.arraycopy(remainder, 0, block, shortLength + 1 - ecc, ecc);
            all[b] = block;
        }
        int[] result = new int[raw];
        int out = 0;
        for (int i = 0; i <= shortLength; i++) {
            for (int b = 0; b < blocks; b++) {
                if (i != shortLength - ecc || b >= shortBlocks) result[out++] = all[b][i];
            }
        }
        return result;
    }

    private static int[] divisor(int degree) {
        int[] result = new int[degree];
        result[degree - 1] = 1;
        int root = 1;
        for (int i = 0; i < degree; i++) {
            for (int j = 0; j < degree; j++) {
                result[j] = QrDecoder.ReedSolomon.multiply(result[j], root);
                if (j + 1 < degree) result[j] ^= result[j + 1];
            }
            root = QrDecoder.ReedSolomon.multiply(root, 2);
        }
        return result;
    }

    private static int[] remainder(int[] data, int length, int[] divisor) {
        int[] result = new int[divisor.length];
        for (int i = 0; i < length; i++) {
            int factor = data[i] ^ result[0];
            System.arraycopy(result, 1, result, 0, result.length - 1);
            result[result.length - 1] = 0;
            for (int j = 0; j < result.length; j++) result[j] ^= QrDecoder.ReedSolomon.multiply(divisor[j], factor);
        }
        return result;
    }

    // ---------------------------------------------------------------------- drawing
    private static void drawPatterns(boolean[][] dark, int version) {
        int size = dark.length;
        for (int i = 0; i < size; i++) {
            dark[6][i] = i % 2 == 0;
            dark[i][6] = i % 2 == 0;
        }
        int[][] finders = {{3, 3}, {size - 4, 3}, {3, size - 4}};
        for (int[] c : finders) {
            for (int dy = -4; dy <= 4; dy++) {
                for (int dx = -4; dx <= 4; dx++) {
                    int x = c[0] + dx;
                    int y = c[1] + dy;
                    int distance = Math.max(Math.abs(dx), Math.abs(dy));
                    if (x >= 0 && x < size && y >= 0 && y < size) dark[y][x] = distance != 2 && distance != 4;
                }
            }
        }
        int[] align = QrDecoder.alignmentPositions(version);
        int last = align.length - 1;
        for (int i = 0; i <= last; i++) {
            for (int j = 0; j <= last; j++) {
                if ((i == 0 && j == 0) || (i == 0 && j == last) || (i == last && j == 0)) continue;
                for (int dy = -2; dy <= 2; dy++) {
                    for (int dx = -2; dx <= 2; dx++) dark[align[j] + dy][align[i] + dx] = Math.max(Math.abs(dx), Math.abs(dy)) != 1;
                }
            }
        }
        if (version >= 7) {
            int bits = QrDecoder.versionCode(version);
            for (int i = 0; i < 18; i++) {
                boolean on = ((bits >>> i) & 1) != 0;
                int a = size - 11 + i % 3;
                int b = i / 3;
                dark[b][a] = on;
                dark[a][b] = on;
            }
        }
    }

    private static void drawFormat(boolean[][] dark, int mask) {
        int bits = QrDecoder.formatCode(mask); // level M's two bits are 00
        int size = dark.length;
        for (int i = 0; i <= 5; i++) dark[i][8] = bit(bits, i);
        dark[7][8] = bit(bits, 6);
        dark[8][8] = bit(bits, 7);
        dark[8][7] = bit(bits, 8);
        for (int i = 9; i < 15; i++) dark[8][14 - i] = bit(bits, i);
        for (int i = 0; i < 8; i++) dark[8][size - 1 - i] = bit(bits, i);
        for (int i = 8; i < 15; i++) dark[size - 15 + i][8] = bit(bits, i);
        dark[size - 8][8] = true;
    }

    private static boolean bit(int value, int i) {
        return ((value >>> i) & 1) != 0;
    }

    private static void drawCodewords(boolean[][] dark, boolean[][] function, int[] codewords) {
        int size = dark.length;
        int i = 0;
        for (int right = size - 1; right >= 1; right -= 2) {
            if (right == 6) right = 5;
            boolean upward = ((right + 1) & 2) == 0;
            for (int vert = 0; vert < size; vert++) {
                int y = upward ? size - 1 - vert : vert;
                for (int j = 0; j < 2; j++) {
                    int x = right - j;
                    if (function[y][x] || i >= codewords.length * 8) continue;
                    dark[y][x] = ((codewords[i >>> 3] >>> (7 - (i & 7))) & 1) != 0;
                    i++;
                }
            }
        }
    }

    private static boolean masked(int mask, int x, int y) {
        switch (mask) {
            case 0: return (x + y) % 2 == 0;
            case 1: return y % 2 == 0;
            case 2: return x % 3 == 0;
            case 3: return (x + y) % 3 == 0;
            case 4: return (x / 3 + y / 2) % 2 == 0;
            case 5: return x * y % 2 + x * y % 3 == 0;
            case 6: return (x * y % 2 + x * y % 3) % 2 == 0;
            default: return ((x + y) % 2 + x * y % 3) % 2 == 0;
        }
    }

    /** Lower is easier to scan (the standard's four rules), as qr.js computes it. */
    private static int penalty(boolean[][] dark) {
        int size = dark.length;
        int score = 0;
        for (int line = 0; line < size; line++) {
            score += linePenalty(dark, line, true);
            score += linePenalty(dark, line, false);
        }
        int total = 0;
        for (int y = 0; y < size; y++) {
            for (int x = 0; x < size; x++) {
                if (dark[y][x]) total++;
                if (x + 1 < size && y + 1 < size) {
                    boolean c = dark[y][x];
                    if (dark[y][x + 1] == c && dark[y + 1][x] == c && dark[y + 1][x + 1] == c) score += 3;
                }
            }
        }
        int cells = size * size;
        score += ((Math.abs(total * 20 - cells * 10) + cells - 1) / cells - 1) * 10;
        return score;
    }

    private static int linePenalty(boolean[][] dark, int line, boolean row) {
        int size = dark.length;
        int score = 0;
        int[] history = new int[7];
        boolean color = false;
        int run = 0;
        for (int i = 0; i < size; i++) {
            boolean module = row ? dark[line][i] : dark[i][line];
            if (module == color) {
                run++;
                if (run == 5) score += 3;
                else if (run > 5) score++;
            } else {
                addRun(history, run, size);
                if (!color) score += finderLike(history) * 40;
                color = module;
                run = 1;
            }
        }
        if (color) {
            addRun(history, run, size);
            run = 0;
        }
        addRun(history, run + size, size);
        return score + finderLike(history) * 40;
    }

    private static void addRun(int[] history, int length, int size) {
        if (history[0] == 0) length += size; // the light border counts as light modules
        System.arraycopy(history, 0, history, 1, history.length - 1);
        history[0] = length;
    }

    private static int finderLike(int[] h) {
        int n = h[1];
        boolean core = n > 0 && h[2] == n && h[3] == n * 3 && h[4] == n && h[5] == n;
        return (core && h[0] >= n * 4 && h[6] >= n ? 1 : 0) + (core && h[6] >= n * 4 && h[0] >= n ? 1 : 0);
    }
}
