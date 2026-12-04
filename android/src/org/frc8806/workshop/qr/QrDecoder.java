package org.frc8806.workshop.qr;

import java.nio.ByteBuffer;
import java.nio.charset.CharacterCodingException;
import java.nio.charset.Charset;
import java.nio.charset.CodingErrorAction;
import java.nio.charset.StandardCharsets;

/**
 * Reads the text of a QR code (ISO/IEC 18004) from its grid of modules: format and version
 * information, unmasking, Reed-Solomon error correction, and the numeric, alphanumeric, byte, kanji
 * and ECI segments. {@link QrReader} finds the grid in a camera picture.
 *
 * <p>Plain Java, no Android classes, so it can be tested on any JVM.
 */
final class QrDecoder {
    private QrDecoder() {}

    /** Thrown when the grid is not a readable QR code. */
    static final class Unreadable extends Exception {
        private static final long serialVersionUID = 1L;

        Unreadable(String message) {
            super(message, null, false, false);
        }
    }

    // Error correction codewords per block, and blocks, by level (L, M, Q, H) and version 1-40.
    private static final int[][] ECC_PER_BLOCK = {
        {-1, 7, 10, 15, 20, 26, 18, 20, 24, 30, 18, 20, 24, 26, 30, 22, 24, 28, 30, 28, 28, 28, 28,
            30, 30, 26, 28, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30},
        {-1, 10, 16, 26, 18, 24, 16, 18, 22, 22, 26, 30, 22, 22, 24, 24, 28, 28, 26, 26, 26, 26, 28,
            28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28},
        {-1, 13, 22, 18, 26, 18, 24, 18, 22, 20, 24, 28, 26, 24, 20, 30, 24, 28, 28, 26, 30, 28, 30,
            30, 30, 30, 28, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30},
        {-1, 17, 28, 22, 16, 22, 28, 26, 26, 24, 28, 24, 28, 22, 24, 24, 30, 28, 28, 26, 28, 30, 24,
            30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30},
    };
    private static final int[][] BLOCKS = {
        {-1, 1, 1, 1, 1, 1, 2, 2, 2, 2, 4, 4, 4, 4, 4, 6, 6, 6, 6, 7, 8, 8, 9, 9, 10, 12, 12, 12,
            13, 14, 15, 16, 17, 18, 19, 19, 20, 21, 22, 24, 25},
        {-1, 1, 1, 1, 2, 2, 4, 4, 4, 5, 5, 5, 8, 9, 9, 10, 10, 11, 13, 14, 16, 17, 17, 18, 20, 21,
            23, 25, 26, 28, 29, 31, 33, 35, 37, 38, 40, 43, 45, 47, 49},
        {-1, 1, 1, 2, 2, 4, 4, 6, 6, 8, 8, 8, 10, 12, 16, 12, 17, 16, 18, 21, 20, 23, 23, 25, 27,
            29, 34, 34, 35, 38, 40, 43, 45, 48, 51, 53, 56, 59, 62, 65, 68},
        {-1, 1, 1, 2, 4, 4, 4, 5, 6, 8, 8, 11, 11, 16, 16, 18, 16, 19, 21, 25, 25, 25, 34, 30, 32,
            35, 37, 40, 42, 45, 48, 51, 54, 57, 60, 63, 66, 70, 74, 77, 81},
    };
    // The two format bits of each level, in the order of the tables above.
    private static final int[] LEVEL_BITS = {1, 0, 3, 2};

    private static final String ALPHANUMERIC = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ $%*+-./:";

    /** The text of a QR code: {@code dark[y][x]} is true for a dark module. */
    static String decode(boolean[][] dark) throws Unreadable {
        int size = dark.length;
        if (size < 21 || size > 177 || (size - 17) % 4 != 0) throw new Unreadable("size " + size);
        int format = readFormat(dark);
        int level = levelOf(format >> 3);
        int mask = format & 7;
        int version = readVersion(dark);
        boolean[][] function = functionModules(version);
        byte[] raw = readCodewords(dark, function, mask);
        byte[] data = correct(raw, version, level);
        return parse(data, version);
    }

    // ---------------------------------------------------------------- format and version
    private static int readFormat(boolean[][] m) throws Unreadable {
        int size = m.length;
        int first = 0;
        for (int x = 0; x <= 5; x++) first = (first << 1) | bit(m, x, 8);
        first = (first << 1) | bit(m, 7, 8);
        first = (first << 1) | bit(m, 8, 8);
        first = (first << 1) | bit(m, 8, 7);
        for (int y = 5; y >= 0; y--) first = (first << 1) | bit(m, 8, y);
        int second = 0;
        for (int y = size - 1; y >= size - 7; y--) second = (second << 1) | bit(m, 8, y);
        for (int x = size - 8; x < size; x++) second = (second << 1) | bit(m, x, 8);

        int best = -1;
        int bestDistance = Integer.MAX_VALUE;
        for (int data = 0; data < 32; data++) {
            int code = formatCode(data);
            int distance = Math.min(Integer.bitCount(code ^ first), Integer.bitCount(code ^ second));
            if (distance < bestDistance) {
                best = data;
                bestDistance = distance;
            }
        }
        if (bestDistance > 3) throw new Unreadable("format information");
        return best;
    }

    /** The 15 format bits for 5 data bits (level and mask), with the BCH code and the mask. */
    static int formatCode(int data) {
        int rem = data;
        for (int i = 0; i < 10; i++) rem = (rem << 1) ^ ((rem >>> 9) * 0x537);
        return ((data << 10) | rem) ^ 0x5412;
    }

    private static int levelOf(int levelBits) {
        for (int level = 0; level < 4; level++) if (LEVEL_BITS[level] == levelBits) return level;
        throw new IllegalStateException();
    }

    private static int readVersion(boolean[][] m) throws Unreadable {
        int size = m.length;
        int version = (size - 17) / 4;
        if (version < 7) return version;
        int topRight = 0;
        for (int y = 5; y >= 0; y--) {
            for (int x = size - 9; x >= size - 11; x--) topRight = (topRight << 1) | bit(m, x, y);
        }
        int bottomLeft = 0;
        for (int x = 5; x >= 0; x--) {
            for (int y = size - 9; y >= size - 11; y--) bottomLeft = (bottomLeft << 1) | bit(m, x, y);
        }
        int best = -1;
        int bestDistance = Integer.MAX_VALUE;
        for (int v = 7; v <= 40; v++) {
            int code = versionCode(v);
            int distance = Math.min(Integer.bitCount(code ^ topRight), Integer.bitCount(code ^ bottomLeft));
            if (distance < bestDistance) {
                best = v;
                bestDistance = distance;
            }
        }
        // The version must also fit the size we counted; otherwise the grid was misjudged.
        if (bestDistance > 3 || best != version) throw new Unreadable("version information");
        return best;
    }

    static int versionCode(int version) {
        int rem = version;
        for (int i = 0; i < 12; i++) rem = (rem << 1) ^ ((rem >>> 11) * 0x1f25);
        return (version << 12) | rem;
    }

    private static int bit(boolean[][] m, int x, int y) {
        return m[y][x] ? 1 : 0;
    }

    // ------------------------------------------------------------------------ codewords
    static int[] alignmentPositions(int version) {
        if (version == 1) return new int[0];
        int count = version / 7 + 2;
        int step = (version * 8 + count * 3 + 5) / (count * 4 - 4) * 2;
        int[] result = new int[count];
        result[0] = 6;
        for (int i = count - 1, pos = version * 4 + 17 - 7; i >= 1; i--, pos -= step) result[i] = pos;
        return result;
    }

    /** True for modules that are not data: finders, timing, alignment, format and version. */
    static boolean[][] functionModules(int version) {
        int size = version * 4 + 17;
        boolean[][] f = new boolean[size][size];
        fill(f, 0, 0, 9, 9);
        fill(f, size - 8, 0, 8, 9);
        fill(f, 0, size - 8, 9, 8);
        fill(f, 6, 0, 1, size);
        fill(f, 0, 6, size, 1);
        int[] align = alignmentPositions(version);
        int last = align.length - 1;
        for (int i = 0; i <= last; i++) {
            for (int j = 0; j <= last; j++) {
                if ((i == 0 && j == 0) || (i == 0 && j == last) || (i == last && j == 0)) continue;
                fill(f, align[i] - 2, align[j] - 2, 5, 5);
            }
        }
        if (version >= 7) {
            fill(f, size - 11, 0, 3, 6);
            fill(f, 0, size - 11, 6, 3);
        }
        return f;
    }

    private static void fill(boolean[][] f, int left, int top, int width, int height) {
        for (int y = top; y < top + height; y++) {
            for (int x = left; x < left + width; x++) f[y][x] = true;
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

    static int rawCodewords(int version) {
        int modules = (16 * version + 128) * version + 64;
        if (version >= 2) {
            int align = version / 7 + 2;
            modules -= (25 * align - 10) * align - 55;
            if (version >= 7) modules -= 36;
        }
        return modules / 8;
    }

    private static byte[] readCodewords(boolean[][] m, boolean[][] function, int mask) {
        int size = m.length;
        int version = (size - 17) / 4;
        byte[] result = new byte[rawCodewords(version)];
        int bits = 0;
        for (int right = size - 1; right >= 1; right -= 2) {
            if (right == 6) right = 5;
            boolean upward = ((right + 1) & 2) == 0;
            for (int vert = 0; vert < size; vert++) {
                int y = upward ? size - 1 - vert : vert;
                for (int j = 0; j < 2; j++) {
                    int x = right - j;
                    if (function[y][x] || bits >= result.length * 8) continue;
                    if (m[y][x] ^ masked(mask, x, y)) result[bits >>> 3] |= (byte) (0x80 >>> (bits & 7));
                    bits++;
                }
            }
        }
        return result;
    }

    /** De-interleave the blocks, correct each and return the data codewords in order. */
    private static byte[] correct(byte[] raw, int version, int level) throws Unreadable {
        int blocks = BLOCKS[level][version];
        int ecc = ECC_PER_BLOCK[level][version];
        int shortBlocks = blocks - raw.length % blocks;
        int shortData = raw.length / blocks - ecc;
        int[][] block = new int[blocks][];
        for (int b = 0; b < blocks; b++) block[b] = new int[shortData + (b < shortBlocks ? 0 : 1) + ecc];
        int k = 0;
        for (int i = 0; i < shortData; i++) {
            for (int b = 0; b < blocks; b++) block[b][i] = raw[k++] & 0xff;
        }
        for (int b = shortBlocks; b < blocks; b++) block[b][shortData] = raw[k++] & 0xff;
        for (int i = 0; i < ecc; i++) {
            for (int b = 0; b < blocks; b++) {
                int dataLength = shortData + (b < shortBlocks ? 0 : 1);
                block[b][dataLength + i] = raw[k++] & 0xff;
            }
        }
        int total = blocks * shortData + (blocks - shortBlocks);
        byte[] data = new byte[total];
        int out = 0;
        for (int b = 0; b < blocks; b++) {
            ReedSolomon.correct(block[b], ecc);
            int dataLength = block[b].length - ecc;
            for (int i = 0; i < dataLength; i++) data[out++] = (byte) block[b][i];
        }
        return data;
    }

    // ------------------------------------------------------------------------- segments
    private static String parse(byte[] data, int version) throws Unreadable {
        Bits in = new Bits(data);
        StringBuilder text = new StringBuilder();
        Charset charset = null; // from an ECI segment; otherwise UTF-8 when it is valid UTF-8
        while (in.left() >= 4) {
            int mode = in.read(4);
            if (mode == 0) break;
            int sizeClass = version <= 9 ? 0 : version <= 26 ? 1 : 2;
            switch (mode) {
                case 1: { // numeric
                    int count = in.read(new int[] {10, 12, 14}[sizeClass]);
                    for (; count >= 3; count -= 3) text.append(digits(in.read(10), 3));
                    if (count == 2) text.append(digits(in.read(7), 2));
                    else if (count == 1) text.append(digits(in.read(4), 1));
                    break;
                }
                case 2: { // alphanumeric
                    int count = in.read(new int[] {9, 11, 13}[sizeClass]);
                    for (; count >= 2; count -= 2) {
                        int pair = in.read(11);
                        text.append(alphanumeric(pair / 45)).append(alphanumeric(pair % 45));
                    }
                    if (count == 1) text.append(alphanumeric(in.read(6)));
                    break;
                }
                case 4: { // bytes
                    int count = in.read(new int[] {8, 16, 16}[sizeClass]);
                    byte[] bytes = new byte[count];
                    for (int i = 0; i < count; i++) bytes[i] = (byte) in.read(8);
                    text.append(bytesToText(bytes, charset));
                    break;
                }
                case 7: { // ECI: which character set the following bytes use
                    int first = in.read(8);
                    int designator;
                    if ((first & 0x80) == 0) designator = first;
                    else if ((first & 0xc0) == 0x80) designator = ((first & 0x3f) << 8) | in.read(8);
                    else designator = ((first & 0x1f) << 16) | in.read(16);
                    charset = eciCharset(designator);
                    break;
                }
                case 8: { // kanji, as Shift JIS
                    int count = in.read(new int[] {8, 10, 12}[sizeClass]);
                    byte[] bytes = new byte[count * 2];
                    for (int i = 0; i < count; i++) {
                        int value = in.read(13);
                        int assembled = (value / 0xc0) << 8 | (value % 0xc0);
                        assembled += assembled < 0x1f00 ? 0x8140 : 0xc140;
                        bytes[2 * i] = (byte) (assembled >> 8);
                        bytes[2 * i + 1] = (byte) assembled;
                    }
                    text.append(new String(bytes, Charset.forName("Shift_JIS")));
                    break;
                }
                case 3: // structured append: which part of how many; one code is all we read
                    in.read(16);
                    break;
                case 5: // FNC1, first position
                    break;
                case 9: // FNC1, second position
                    in.read(8);
                    break;
                default:
                    throw new Unreadable("mode " + mode);
            }
        }
        return text.toString();
    }

    private static String digits(int value, int count) throws Unreadable {
        if (value >= (count == 3 ? 1000 : count == 2 ? 100 : 10)) throw new Unreadable("numeric");
        String s = Integer.toString(value);
        while (s.length() < count) s = "0" + s;
        return s;
    }

    private static char alphanumeric(int value) throws Unreadable {
        if (value >= ALPHANUMERIC.length()) throw new Unreadable("alphanumeric");
        return ALPHANUMERIC.charAt(value);
    }

    private static Charset eciCharset(int designator) {
        switch (designator) {
            case 26: return StandardCharsets.UTF_8;
            case 25: return StandardCharsets.UTF_16BE;
            case 27: return StandardCharsets.US_ASCII;
            case 20: return Charset.forName("Shift_JIS");
            case 28: return Charset.forName("Big5");
            case 29: return Charset.forName("GB18030");
            default: return StandardCharsets.ISO_8859_1;
        }
    }

    private static String bytesToText(byte[] bytes, Charset charset) {
        if (charset != null) return new String(bytes, charset);
        try {
            return StandardCharsets.UTF_8.newDecoder()
                    .onMalformedInput(CodingErrorAction.REPORT)
                    .onUnmappableCharacter(CodingErrorAction.REPORT)
                    .decode(ByteBuffer.wrap(bytes))
                    .toString();
        } catch (CharacterCodingException notUtf8) {
            return new String(bytes, StandardCharsets.ISO_8859_1); // what the standard says
        }
    }

    /** Reads bits, most significant first. */
    private static final class Bits {
        private final byte[] data;
        private int position;

        Bits(byte[] data) {
            this.data = data;
        }

        int left() {
            return data.length * 8 - position;
        }

        int read(int count) throws Unreadable {
            if (count > left()) throw new Unreadable("data ended early");
            int value = 0;
            for (int i = 0; i < count; i++, position++) {
                value = (value << 1) | ((data[position >>> 3] >>> (7 - (position & 7))) & 1);
            }
            return value;
        }
    }

    // ---------------------------------------------------------------- Reed-Solomon
    /** Reed-Solomon over GF(256) with the QR polynomial x^8+x^4+x^3+x^2+1, roots α^0..α^(n-1). */
    static final class ReedSolomon {
        private static final int[] EXP = new int[512];
        private static final int[] LOG = new int[256];

        static {
            int x = 1;
            for (int i = 0; i < 255; i++) {
                EXP[i] = x;
                LOG[x] = i;
                x <<= 1;
                if (x >= 256) x ^= 0x11d;
            }
            for (int i = 255; i < 512; i++) EXP[i] = EXP[i - 255];
        }

        private ReedSolomon() {}

        static int multiply(int a, int b) {
            return a == 0 || b == 0 ? 0 : EXP[LOG[a] + LOG[b]];
        }

        private static int divide(int a, int b) {
            if (b == 0) throw new ArithmeticException();
            return a == 0 ? 0 : EXP[LOG[a] + 255 - LOG[b]];
        }

        private static int power(int exponent) {
            return EXP[((exponent % 255) + 255) % 255];
        }

        /** The value at x of a polynomial with coefficients from the lowest degree up. */
        private static int evaluate(int[] lowFirst, int x) {
            int result = 0;
            for (int i = lowFirst.length - 1; i >= 0; i--) result = multiply(result, x) ^ lowFirst[i];
            return result;
        }

        /**
         * Correct a block in place: {@code block[0]} is the highest-degree coefficient, the last
         * {@code ecc} values are the error correction codewords.
         */
        static void correct(int[] block, int ecc) throws Unreadable {
            int n = block.length;
            int[] syndromes = new int[ecc];
            boolean clean = true;
            for (int j = 0; j < ecc; j++) {
                int s = 0;
                int root = power(j);
                for (int value : block) s = multiply(s, root) ^ value;
                syndromes[j] = s;
                if (s != 0) clean = false;
            }
            if (clean) return;

            // Berlekamp-Massey: the error locator, lowest degree first.
            int[] locator = new int[ecc + 1];
            int[] previous = new int[ecc + 1];
            locator[0] = 1;
            previous[0] = 1;
            int errors = 0;
            int shift = 1;
            int lastDiscrepancy = 1;
            for (int step = 0; step < ecc; step++) {
                int discrepancy = syndromes[step];
                for (int i = 1; i <= errors; i++) discrepancy ^= multiply(locator[i], syndromes[step - i]);
                if (discrepancy == 0) {
                    shift++;
                    continue;
                }
                int factor = divide(discrepancy, lastDiscrepancy);
                if (2 * errors <= step) {
                    int[] saved = locator.clone();
                    for (int i = 0; i + shift <= ecc; i++) locator[i + shift] ^= multiply(factor, previous[i]);
                    errors = step + 1 - errors;
                    previous = saved;
                    lastDiscrepancy = discrepancy;
                    shift = 1;
                } else {
                    for (int i = 0; i + shift <= ecc; i++) locator[i + shift] ^= multiply(factor, previous[i]);
                    shift++;
                }
            }
            if (2 * errors > ecc) throw new Unreadable("too many errors");

            // Chien search: an error at degree p when the locator is 0 at α^-p.
            int[] positions = new int[errors];
            int found = 0;
            for (int p = 0; p < n && found <= errors; p++) {
                if (evaluate(locator, power(-p)) == 0) {
                    if (found == errors) throw new Unreadable("too many errors");
                    positions[found++] = p;
                }
            }
            if (found != errors) throw new Unreadable("too many errors");

            // Forney: the evaluator Ω = S·Λ mod x^ecc, and the locator's formal derivative.
            int[] evaluator = new int[ecc];
            for (int i = 0; i < ecc; i++) {
                int sum = 0;
                for (int j = 0; j <= i; j++) sum ^= multiply(syndromes[i - j], locator[j]);
                evaluator[i] = sum;
            }
            int[] derivative = new int[ecc];
            for (int i = 1; i <= ecc; i += 2) derivative[i - 1] = locator[i];
            for (int p : positions) {
                int inverse = power(-p);
                int denominator = evaluate(derivative, inverse);
                if (denominator == 0) throw new Unreadable("too many errors");
                int magnitude = multiply(power(p), divide(evaluate(evaluator, inverse), denominator));
                block[n - 1 - p] ^= magnitude;
            }
            for (int j = 0; j < ecc; j++) {
                int s = 0;
                int root = power(j);
                for (int value : block) s = multiply(s, root) ^ value;
                if (s != 0) throw new Unreadable("too many errors");
            }
        }
    }
}
