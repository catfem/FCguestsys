package org.frc8806.workshop.qr;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

/**
 * Finds and reads a QR code in a grayscale picture, such as a camera frame's Y plane.
 *
 * <p>The steps are the usual ones: a local-average threshold (so a screen with glare or a shadow
 * still works), the three finder patterns (dark-light-dark-light-dark in the ratio 1:1:3:1:1 across
 * rows and columns), the alignment pattern near the fourth corner, a perspective transform from
 * those four points, then one sample per module. {@link QrDecoder} reads the result.
 *
 * <p>Plain Java, no Android classes, so it can be tested on any JVM. Not thread-safe; use one
 * reader per thread.
 */
public final class QrReader {
    private static final int BLOCK = 8;
    private static final int MIN_DYNAMIC_RANGE = 24;
    private static final int MAX_CANDIDATES = 24;

    private int width;
    private int height;
    private boolean[] black = new boolean[0];
    private final List<Pattern> centers = new ArrayList<>();
    /** Why the last {@link #read} found nothing: for tests and troubleshooting. */
    String why = "";

    /** A finder or alignment pattern: its centre, module size, and how often it was seen. */
    static final class Pattern {
        float x;
        float y;
        float size;
        int count = 1;

        Pattern(float x, float y, float size) {
            this.x = x;
            this.y = y;
            this.size = size;
        }

        boolean near(float px, float py, float psize) {
            if (Math.abs(py - y) > psize || Math.abs(px - x) > psize) return false;
            float diff = Math.abs(psize - size);
            return diff <= 1f || diff <= size;
        }

        void merge(float px, float py, float psize) {
            int total = count + 1;
            x = (count * x + px) / total;
            y = (count * y + py) / total;
            size = (count * size + psize) / total;
            count = total;
        }
    }

    /**
     * The text of the QR code in the picture, or null when there is none or it cannot be read.
     *
     * @param luminance one byte per pixel, 0 black to 255 white, rows {@code rowStride} apart
     */
    public String read(byte[] luminance, int width, int height, int rowStride) {
        why = "";
        if (width < 21 || height < 21) return fail("picture too small");
        binarize(luminance, width, height, rowStride);
        Pattern[] corners = findFinders();
        if (corners == null) return fail("fewer than three finder patterns (" + centers.size() + ")");
        Pattern bottomLeft = corners[0];
        Pattern topLeft = corners[1];
        Pattern topRight = corners[2];
        float module = (moduleSizeAlong(topLeft, topRight) + moduleSizeAlong(topLeft, bottomLeft)) / 2f;
        if (!(module >= 1f)) return fail("module size " + module);
        int size = estimateSize(topLeft, topRight, bottomLeft, module);
        // Blur, noise or tiny modules can put the estimate one version out: the format, version
        // and error correction checks reject a wrong size, so the neighbours are worth a try.
        String first = null;
        for (int candidate : new int[] {size, size + 4, size - 4}) {
            if (candidate < 21 || candidate > 177) continue;
            boolean[][] grid = sample(bottomLeft, topLeft, topRight, module, candidate);
            if (grid == null) continue;
            try {
                return QrDecoder.decode(grid);
            } catch (QrDecoder.Unreadable notThisWay) {
                if (first == null) first = notThisWay.getMessage() + " (" + candidate + " modules)";
            }
            // Seen in a mirror (a front camera, or through glass): the same grid, transposed.
            try {
                return QrDecoder.decode(transpose(grid));
            } catch (QrDecoder.Unreadable unreadable) {
                // the next size
            }
        }
        return fail(first != null ? first : "outside the picture");
    }

    /** Modules across, from the finder patterns' distances: 21, 25, … 177. */
    private static int estimateSize(Pattern topLeft, Pattern topRight, Pattern bottomLeft, float module) {
        int across = Math.round(distance(topLeft, topRight) / module);
        int down = Math.round(distance(topLeft, bottomLeft) / module);
        int size = (across + down) / 2 + 7;
        switch (size & 3) {
            case 0:
                return size + 1;
            case 2:
                return size - 1;
            case 3:
                return size + 2;
            default:
                return size;
        }
    }

    private String fail(String reason) {
        why = reason;
        return null;
    }

    private static boolean[][] transpose(boolean[][] grid) {
        int n = grid.length;
        boolean[][] result = new boolean[n][n];
        for (int y = 0; y < n; y++) {
            for (int x = 0; x < n; x++) result[x][y] = grid[y][x];
        }
        return result;
    }

    private boolean isBlack(int x, int y) {
        return black[y * width + x];
    }

    // ---------------------------------------------------------------------- threshold
    /** Each 8×8 block's threshold is the average of the 5×5 blocks around it. */
    private void binarize(byte[] lum, int w, int h, int stride) {
        width = w;
        height = h;
        if (black.length < w * h) black = new boolean[w * h];
        int blocksX = (w + BLOCK - 1) / BLOCK;
        int blocksY = (h + BLOCK - 1) / BLOCK;
        if (blocksX < 5 || blocksY < 5) {
            globalThreshold(lum, stride);
            return;
        }
        int[][] points = new int[blocksY][blocksX];
        for (int by = 0; by < blocksY; by++) {
            int top = Math.min(by * BLOCK, h - BLOCK);
            for (int bx = 0; bx < blocksX; bx++) {
                int left = Math.min(bx * BLOCK, w - BLOCK);
                int sum = 0;
                int min = 255;
                int max = 0;
                for (int y = top; y < top + BLOCK; y++) {
                    int row = y * stride;
                    for (int x = left; x < left + BLOCK; x++) {
                        int v = lum[row + x] & 0xff;
                        sum += v;
                        if (v < min) min = v;
                        if (v > max) max = v;
                    }
                }
                int average = sum / (BLOCK * BLOCK);
                if (max - min <= MIN_DYNAMIC_RANGE) {
                    // A flat block: light, unless its neighbours say it is part of something dark.
                    average = min / 2;
                    if (by > 0 && bx > 0) {
                        int neighbours = (points[by - 1][bx] + 2 * points[by][bx - 1] + points[by - 1][bx - 1]) / 4;
                        if (min < neighbours) average = neighbours;
                    }
                }
                points[by][bx] = average;
            }
        }
        for (int by = 0; by < blocksY; by++) {
            int top = Math.min(by * BLOCK, h - BLOCK);
            int cy = Math.max(2, Math.min(by, blocksY - 3));
            for (int bx = 0; bx < blocksX; bx++) {
                int left = Math.min(bx * BLOCK, w - BLOCK);
                int cx = Math.max(2, Math.min(bx, blocksX - 3));
                int sum = 0;
                for (int dy = -2; dy <= 2; dy++) {
                    int[] row = points[cy + dy];
                    for (int dx = -2; dx <= 2; dx++) sum += row[cx + dx];
                }
                int threshold = sum / 25;
                for (int y = top; y < top + BLOCK; y++) {
                    int row = y * stride;
                    for (int x = left; x < left + BLOCK; x++) black[y * w + x] = (lum[row + x] & 0xff) <= threshold;
                }
            }
        }
    }

    private void globalThreshold(byte[] lum, int stride) {
        long sum = 0;
        for (int y = 0; y < height; y++) {
            for (int x = 0; x < width; x++) sum += lum[y * stride + x] & 0xff;
        }
        int threshold = (int) (sum / ((long) width * height));
        for (int y = 0; y < height; y++) {
            for (int x = 0; x < width; x++) black[y * width + x] = (lum[y * stride + x] & 0xff) < threshold;
        }
    }

    // ------------------------------------------------------------------ finder patterns
    /** Bottom-left, top-left and top-right finder patterns, or null. */
    private Pattern[] findFinders() {
        centers.clear();
        int skip = Math.max(2, (3 * height) / (4 * 97));
        int[] counts = new int[5];
        for (int y = skip - 1; y < height; y += skip) {
            java.util.Arrays.fill(counts, 0);
            int state = 0;
            for (int x = 0; x < width; x++) {
                if (isBlack(x, y)) {
                    if ((state & 1) == 1) state++;
                    counts[state]++;
                } else if ((state & 1) == 0) {
                    if (state == 4) {
                        if (isFinderRatio(counts) && foundCenter(counts, y, x)) {
                            java.util.Arrays.fill(counts, 0);
                            state = 0;
                        } else {
                            shiftTwo(counts);
                            state = 3;
                        }
                    } else {
                        counts[++state]++;
                    }
                } else {
                    counts[state]++;
                }
            }
            if (isFinderRatio(counts)) foundCenter(counts, y, width);
        }
        return chooseThree();
    }

    private static void shiftTwo(int[] c) {
        c[0] = c[2];
        c[1] = c[3];
        c[2] = c[4];
        c[3] = 1;
        c[4] = 0;
    }

    private static boolean isFinderRatio(int[] c) {
        int total = 0;
        for (int v : c) {
            if (v == 0) return false;
            total += v;
        }
        if (total < 7) return false;
        float module = total / 7f;
        float variance = module / 2f;
        return Math.abs(module - c[0]) < variance
                && Math.abs(module - c[1]) < variance
                && Math.abs(3f * module - c[2]) < 3f * variance
                && Math.abs(module - c[3]) < variance
                && Math.abs(module - c[4]) < variance;
    }

    private static boolean isDiagonalRatio(int[] c) {
        int total = 0;
        for (int v : c) {
            if (v == 0) return false;
            total += v;
        }
        if (total < 7) return false;
        float module = total / 7f;
        float variance = module / 1.333f;
        return Math.abs(module - c[0]) < variance
                && Math.abs(module - c[1]) < variance
                && Math.abs(3f * module - c[2]) < 3f * variance
                && Math.abs(module - c[3]) < variance
                && Math.abs(module - c[4]) < variance;
    }

    private static float centerFromEnd(int[] c, int end) {
        return (end - c[4] - c[3]) - c[2] / 2f;
    }

    private boolean foundCenter(int[] c, int row, int end) {
        int total = c[0] + c[1] + c[2] + c[3] + c[4];
        float cx = centerFromEnd(c, end);
        float cy = crossCheck((int) cx, row, c[2], total, true);
        if (Float.isNaN(cy)) return false;
        cx = crossCheck((int) cx, (int) cy, c[2], total, false);
        if (Float.isNaN(cx) || !crossCheckDiagonal((int) cx, (int) cy)) return false;
        float module = total / 7f;
        for (Pattern p : centers) {
            if (p.near(cx, cy, module)) {
                p.merge(cx, cy, module);
                return true;
            }
        }
        centers.add(new Pattern(cx, cy, module));
        return true;
    }

    /** Count the 1:1:3:1:1 runs through (x, y) up and down (or left and right); the centre, or NaN. */
    private float crossCheck(int x, int y, int maxCount, int originalTotal, boolean vertical) {
        int limit = vertical ? height : width;
        int start = vertical ? y : x;
        int[] c = new int[5];
        int i = start;
        while (i >= 0 && black(x, y, i, vertical)) {
            c[2]++;
            i--;
        }
        if (i < 0) return Float.NaN;
        while (i >= 0 && !black(x, y, i, vertical) && c[1] <= maxCount) {
            c[1]++;
            i--;
        }
        if (i < 0 || c[1] > maxCount) return Float.NaN;
        while (i >= 0 && black(x, y, i, vertical) && c[0] <= maxCount) {
            c[0]++;
            i--;
        }
        if (c[0] > maxCount) return Float.NaN;
        i = start + 1;
        while (i < limit && black(x, y, i, vertical)) {
            c[2]++;
            i++;
        }
        if (i == limit) return Float.NaN;
        while (i < limit && !black(x, y, i, vertical) && c[3] < maxCount) {
            c[3]++;
            i++;
        }
        if (i == limit || c[3] >= maxCount) return Float.NaN;
        while (i < limit && black(x, y, i, vertical) && c[4] < maxCount) {
            c[4]++;
            i++;
        }
        if (c[4] >= maxCount) return Float.NaN;
        int total = c[0] + c[1] + c[2] + c[3] + c[4];
        if (5 * Math.abs(total - originalTotal) >= 2 * originalTotal) return Float.NaN;
        return isFinderRatio(c) ? centerFromEnd(c, i) : Float.NaN;
    }

    private boolean black(int x, int y, int i, boolean vertical) {
        return vertical ? isBlack(x, i) : isBlack(i, y);
    }

    private boolean crossCheckDiagonal(int cx, int cy) {
        int[] c = new int[5];
        int i = 0;
        while (cy >= i && cx >= i && isBlack(cx - i, cy - i)) {
            c[2]++;
            i++;
        }
        if (c[2] == 0) return false;
        while (cy >= i && cx >= i && !isBlack(cx - i, cy - i)) {
            c[1]++;
            i++;
        }
        if (c[1] == 0) return false;
        while (cy >= i && cx >= i && isBlack(cx - i, cy - i)) {
            c[0]++;
            i++;
        }
        if (c[0] == 0) return false;
        i = 1;
        while (cy + i < height && cx + i < width && isBlack(cx + i, cy + i)) {
            c[2]++;
            i++;
        }
        while (cy + i < height && cx + i < width && !isBlack(cx + i, cy + i)) {
            c[3]++;
            i++;
        }
        if (c[3] == 0) return false;
        while (cy + i < height && cx + i < width && isBlack(cx + i, cy + i)) {
            c[4]++;
            i++;
        }
        if (c[4] == 0) return false;
        return isDiagonalRatio(c);
    }

    /**
     * The three candidates most like the corners of a square of finder patterns (a right
     * isosceles triangle, similar module sizes), ordered bottom-left, top-left, top-right.
     */
    private Pattern[] chooseThree() {
        List<Pattern> candidates = new ArrayList<>(centers);
        int confirmed = 0;
        for (Pattern p : candidates) if (p.count >= 2) confirmed++;
        if (confirmed >= 3) candidates.removeIf(p -> p.count < 2);
        if (candidates.size() < 3) return null;
        if (candidates.size() > MAX_CANDIDATES) {
            candidates.sort((a, b) -> Integer.compare(b.count, a.count));
            candidates = new ArrayList<>(candidates.subList(0, MAX_CANDIDATES));
        }
        Collections.sort(candidates, (a, b) -> Float.compare(a.size, b.size));
        double bestDistortion = Double.MAX_VALUE;
        Pattern[] best = null;
        int n = candidates.size();
        for (int i = 0; i < n - 2; i++) {
            Pattern a = candidates.get(i);
            for (int j = i + 1; j < n - 1; j++) {
                Pattern b = candidates.get(j);
                double ab = squaredDistance(a, b);
                for (int k = j + 1; k < n; k++) {
                    Pattern c = candidates.get(k);
                    if (c.size > a.size * 1.4f) continue;
                    double[] sides = {ab, squaredDistance(b, c), squaredDistance(a, c)};
                    java.util.Arrays.sort(sides);
                    // A right isosceles triangle: the two short sides equal, the long one their sum.
                    double distortion = Math.abs(sides[2] - 2 * sides[1]) + Math.abs(sides[2] - 2 * sides[0]);
                    if (distortion < bestDistortion) {
                        bestDistortion = distortion;
                        best = new Pattern[] {a, b, c};
                    }
                }
            }
        }
        return best == null ? null : order(best);
    }

    private static double squaredDistance(Pattern a, Pattern b) {
        double dx = a.x - b.x;
        double dy = a.y - b.y;
        return dx * dx + dy * dy;
    }

    private static Pattern[] order(Pattern[] p) {
        double d01 = squaredDistance(p[0], p[1]);
        double d12 = squaredDistance(p[1], p[2]);
        double d02 = squaredDistance(p[0], p[2]);
        Pattern topLeft;
        Pattern a;
        Pattern c;
        if (d12 >= d01 && d12 >= d02) {
            topLeft = p[0];
            a = p[1];
            c = p[2];
        } else if (d02 >= d12 && d02 >= d01) {
            topLeft = p[1];
            a = p[0];
            c = p[2];
        } else {
            topLeft = p[2];
            a = p[0];
            c = p[1];
        }
        // Clockwise from bottom-left: bottom-left, top-left, top-right (y grows downwards).
        double cross = (c.x - topLeft.x) * (a.y - topLeft.y) - (c.y - topLeft.y) * (a.x - topLeft.x);
        if (cross < 0) {
            Pattern swap = a;
            a = c;
            c = swap;
        }
        return new Pattern[] {a, topLeft, c};
    }

    // ------------------------------------------------------------------------- sampling
    /** One sample per module, for a code {@code size} modules across; null if it leaves the picture. */
    private boolean[][] sample(Pattern bottomLeft, Pattern topLeft, Pattern topRight, float module, int size) {
        int version = (size - 17) / 4;
        double far = size - 3.5;
        // First guess: a parallelogram, the fourth corner opposite the top-left finder pattern.
        double[] h = homography(
                new double[] {3.5, 3.5, far, 3.5, far, far, 3.5, far},
                new double[] {topLeft.x, topLeft.y, topRight.x, topRight.y,
                    topRight.x - topLeft.x + bottomLeft.x, topRight.y - topLeft.y + bottomLeft.y,
                    bottomLeft.x, bottomLeft.y});
        if (h == null) return null;
        // Then the alignment patterns along the diagonal, out to the bottom-right one: each is
        // looked for where the transform so far puts it and makes the next guess better, so a
        // big code seen at a slant is followed step by step.
        double[] from = new double[16];
        double[] to = new double[16];
        int points = 0;
        for (double[] p : new double[][] {
            {3.5, 3.5, topLeft.x, topLeft.y}, {far, 3.5, topRight.x, topRight.y}, {3.5, far, bottomLeft.x, bottomLeft.y},
        }) {
            from[2 * points] = p[0];
            from[2 * points + 1] = p[1];
            to[2 * points] = p[2];
            to[2 * points + 1] = p[3];
            points++;
        }
        boolean offTheLine = false; // a point not on the line from top-right to bottom-left
        Pattern middle = null; // the middle alignment pattern, while it is the only one found
        int[] align = QrDecoder.alignmentPositions(version);
        for (int k = 1; k < align.length; k++) {
            double c = align[k] + 0.5;
            double[] at = apply(h, c, c);
            double[] right = apply(h, c + 1, c);
            double[] below = apply(h, c, c + 1);
            float ux = (float) (right[0] - at[0]);
            float uy = (float) (right[1] - at[1]);
            float vx = (float) (below[0] - at[0]);
            float vy = (float) (below[1] - at[1]);
            if (!offTheLine && middle != null) {
                // The middle one cannot fix the slant, but it is on the diagonal from the top-left
                // corner: look along that line.
                double t = (c - 3.5) / (size / 2.0 - 3.5);
                at = new double[] {topLeft.x + (middle.x - topLeft.x) * t, topLeft.y + (middle.y - topLeft.y) * t};
            }
            float local = (float) (Math.hypot(ux, uy) + Math.hypot(vx, vy)) / 2f;
            if (!(local >= 1f)) local = module;
            // A lone alignment pattern may be far from a parallelogram's guess; with several, a
            // narrower search keeps to the one wanted.
            int widest = align.length == 2 ? 16 : 8;
            Pattern found = null;
            for (int allowance = 4; allowance <= widest && found == null; allowance <<= 1) {
                found = findAlignment(local, (int) at[0], (int) at[1], allowance, ux, uy, vx, vy);
            }
            if (found == null) continue;
            from[2 * points] = c;
            from[2 * points + 1] = c;
            to[2 * points] = found.x;
            to[2 * points + 1] = found.y;
            points++;
            if (2 * align[k] + 1 != size) offTheLine = true;
            if (!offTheLine) {
                middle = found; // in line with two corners, it fixes nothing on its own
                continue;
            }
            double[] better = homography(java.util.Arrays.copyOf(from, 2 * points), java.util.Arrays.copyOf(to, 2 * points));
            if (better != null) h = better;
        }

        boolean[][] grid = new boolean[size][size];
        for (int y = 0; y < size; y++) {
            for (int x = 0; x < size; x++) {
                double[] at = apply(h, x + 0.5, y + 0.5);
                int px = (int) Math.floor(at[0]);
                int py = (int) Math.floor(at[1]);
                // A point just outside the picture is nudged in; one far outside means a misreading.
                if (px < -1 || py < -1 || px > width || py > height) return null;
                px = Math.max(0, Math.min(width - 1, px));
                py = Math.max(0, Math.min(height - 1, py));
                grid[y][x] = isBlack(px, py);
            }
        }
        return grid;
    }

    /** Where module coordinates (u, v) land in the picture. */
    private static double[] apply(double[] h, double u, double v) {
        double w = h[6] * u + h[7] * v + 1;
        return new double[] {(h[0] * u + h[1] * v + h[2]) / w, (h[3] * u + h[4] * v + h[5]) / w};
    }

    private static float distance(Pattern a, Pattern b) {
        return (float) Math.sqrt(squaredDistance(a, b));
    }

    /**
     * The map from module coordinates (u, v) to the picture: x = (h0 u + h1 v + h2) / (h6 u + h7 v + 1)
     * and y = (h3 u + h4 v + h5) / (h6 u + h7 v + 1), from four or more point pairs (least squares
     * beyond four). Null when the points do not pin it down, such as three in a line.
     */
    static double[] homography(double[] from, double[] to) {
        int n = from.length / 2;
        double[][] m = new double[8][9]; // the normal equations, with the right-hand side
        for (int i = 0; i < n; i++) {
            double u = from[2 * i];
            double v = from[2 * i + 1];
            double x = to[2 * i];
            double y = to[2 * i + 1];
            accumulate(m, new double[] {u, v, 1, 0, 0, 0, -u * x, -v * x}, x);
            accumulate(m, new double[] {0, 0, 0, u, v, 1, -u * y, -v * y}, y);
        }
        double largest = 0;
        for (double[] row : m) for (int k = 0; k < 8; k++) largest = Math.max(largest, Math.abs(row[k]));
        for (int col = 0; col < 8; col++) {
            int pivot = col;
            for (int r = col + 1; r < 8; r++) if (Math.abs(m[r][col]) > Math.abs(m[pivot][col])) pivot = r;
            if (Math.abs(m[pivot][col]) <= 1e-12 * largest) return null;
            double[] swap = m[col];
            m[col] = m[pivot];
            m[pivot] = swap;
            for (int r = 0; r < 8; r++) {
                if (r == col) continue;
                double f = m[r][col] / m[col][col];
                if (f == 0) continue;
                for (int k = col; k < 9; k++) m[r][k] -= f * m[col][k];
            }
        }
        double[] h = new double[8];
        for (int i = 0; i < 8; i++) h[i] = m[i][8] / m[i][i];
        return h;
    }

    private static void accumulate(double[][] m, double[] row, double value) {
        for (int i = 0; i < 8; i++) {
            if (row[i] == 0) continue;
            for (int j = 0; j < 8; j++) m[i][j] += row[i] * row[j];
            m[i][8] += row[i] * value;
        }
    }

    /** Module size from the black-white-black run across a finder pattern toward another one. */
    private float moduleSizeAlong(Pattern from, Pattern to) {
        float one = runBothWays((int) from.x, (int) from.y, (int) to.x, (int) to.y);
        float two = runBothWays((int) to.x, (int) to.y, (int) from.x, (int) from.y);
        if (Float.isNaN(one)) return two / 7f;
        if (Float.isNaN(two)) return one / 7f;
        return (one + two) / 14f;
    }

    private float runBothWays(int fromX, int fromY, int toX, int toY) {
        float result = run(fromX, fromY, toX, toY);
        float scale = 1f;
        int otherX = fromX - (toX - fromX);
        if (otherX < 0) {
            scale = fromX / (float) (fromX - otherX);
            otherX = 0;
        } else if (otherX >= width) {
            scale = (width - 1 - fromX) / (float) (otherX - fromX);
            otherX = width - 1;
        }
        int otherY = (int) (fromY - (toY - fromY) * scale);
        scale = 1f;
        if (otherY < 0) {
            scale = fromY / (float) (fromY - otherY);
            otherY = 0;
        } else if (otherY >= height) {
            scale = (height - 1 - fromY) / (float) (otherY - fromY);
            otherY = height - 1;
        }
        otherX = (int) (fromX + (otherX - fromX) * scale);
        result += run(fromX, fromY, otherX, otherY);
        return result - 1f; // the start pixel was counted twice
    }

    /** Length of the first black-white-black run along a line (Bresenham), or NaN. */
    private float run(int fromX, int fromY, int toX, int toY) {
        boolean steep = Math.abs(toY - fromY) > Math.abs(toX - fromX);
        if (steep) {
            int t = fromX;
            fromX = fromY;
            fromY = t;
            t = toX;
            toX = toY;
            toY = t;
        }
        int dx = Math.abs(toX - fromX);
        int dy = Math.abs(toY - fromY);
        int error = -dx / 2;
        int xstep = fromX < toX ? 1 : -1;
        int ystep = fromY < toY ? 1 : -1;
        int state = 0;
        int xLimit = toX + xstep;
        for (int x = fromX, y = fromY; x != xLimit; x += xstep) {
            int realX = steep ? y : x;
            int realY = steep ? x : y;
            if (realX < 0 || realY < 0 || realX >= width || realY >= height) break;
            if ((state == 1) == isBlack(realX, realY)) {
                if (state == 2) return (float) Math.hypot(x - fromX, y - fromY);
                state++;
            }
            error += dy;
            if (error > 0) {
                if (y == toY) break;
                y += ystep;
                error -= dx;
            }
        }
        if (state == 2) return (float) Math.hypot(toX + xstep - fromX, toY - fromY);
        return Float.NaN;
    }

    // ---------------------------------------------------------------- alignment pattern
    /**
     * The alignment pattern near (estX, estY): the candidate closest to the estimate whose 5×5
     * modules look like one (dark centre, light ring, dark ring), or null. {@code ux, uy} and
     * {@code vx, vy} are one module across and down, from the finder patterns.
     */
    private Pattern findAlignment(float module, int estX, int estY, int allowanceFactor,
            float ux, float uy, float vx, float vy) {
        int allowance = (int) (allowanceFactor * module);
        int left = Math.max(0, estX - allowance);
        int right = Math.min(width - 1, estX + allowance);
        int top = Math.max(0, estY - allowance);
        int bottom = Math.min(height - 1, estY + allowance);
        if (right - left < module * 3 || bottom - top < module * 3) return null;
        List<Pattern> seen = new ArrayList<>();
        int[] c = new int[3];
        for (int y = top; y <= bottom; y++) {
            c[0] = 0;
            c[1] = 0;
            c[2] = 0;
            int x = left;
            while (x < right && !isBlack(x, y)) x++;
            int state = 0;
            for (; x < right; x++) {
                if (isBlack(x, y)) {
                    if (state == 1) {
                        c[1]++;
                    } else if (state == 2) {
                        if (isAlignmentRatio(c, module)) alignmentCandidate(c, y, x, module, seen);
                        c[0] = c[2];
                        c[1] = 1;
                        c[2] = 0;
                        state = 1;
                    } else {
                        c[++state]++;
                    }
                } else {
                    if (state == 1) state++;
                    c[state]++;
                }
            }
            if (isAlignmentRatio(c, module)) alignmentCandidate(c, y, right, module, seen);
        }
        Pattern best = null;
        double bestDistance = Double.MAX_VALUE;
        for (Pattern p : seen) {
            double dx = p.x - estX;
            double dy = p.y - estY;
            double d = dx * dx + dy * dy;
            if (d < bestDistance && looksLikeAlignment(p.x, p.y, ux, uy, vx, vy)) {
                best = p;
                bestDistance = d;
            }
        }
        return best;
    }

    private static boolean isAlignmentRatio(int[] c, float module) {
        // Up to √2 modules per run: a pattern turned 45° is crossed along its diagonal.
        for (int v : c) if (v < module * 0.5f || v > module * 1.75f) return false;
        return true;
    }

    private void alignmentCandidate(int[] c, int y, int end, float module, List<Pattern> seen) {
        float cx = (end - c[2]) - c[1] / 2f;
        int maxCount = 2 * (c[0] + c[1] + c[2]) / 3 + 1;
        float cy = alignmentCrossCheck((int) cx, y, maxCount, module, true);
        if (Float.isNaN(cy)) return;
        float refinedX = alignmentCrossCheck((int) cx, (int) cy, maxCount, module, false);
        if (!Float.isNaN(refinedX)) cx = refinedX;
        float size = (c[0] + c[1] + c[2]) / 3f;
        for (Pattern p : seen) {
            if (p.near(cx, cy, size)) {
                p.merge(cx, cy, size);
                return;
            }
        }
        seen.add(new Pattern(cx, cy, size));
    }

    /** Light-dark-light through (x, y), up and down or left and right: the dark run's centre, or NaN. */
    private float alignmentCrossCheck(int x, int y, int maxCount, float module, boolean vertical) {
        int limit = vertical ? height : width;
        int start = vertical ? y : x;
        int[] c = new int[3];
        int i = start;
        while (i >= 0 && black(x, y, i, vertical) && c[1] <= maxCount) {
            c[1]++;
            i--;
        }
        if (i < 0 || c[1] > maxCount) return Float.NaN;
        while (i >= 0 && !black(x, y, i, vertical) && c[0] <= maxCount) {
            c[0]++;
            i--;
        }
        if (c[0] > maxCount) return Float.NaN;
        i = start + 1;
        while (i < limit && black(x, y, i, vertical) && c[1] <= maxCount) {
            c[1]++;
            i++;
        }
        if (i == limit || c[1] > maxCount) return Float.NaN;
        while (i < limit && !black(x, y, i, vertical) && c[2] <= maxCount) {
            c[2]++;
            i++;
        }
        if (c[2] > maxCount) return Float.NaN;
        return isAlignmentRatio(c, module) ? (i - c[2]) - c[1] / 2f : Float.NaN;
    }

    /** At most two of the 25 modules around (x, y) differ from an alignment pattern. */
    private boolean looksLikeAlignment(float x, float y, float ux, float uy, float vx, float vy) {
        int wrong = 0;
        for (int j = -2; j <= 2; j++) {
            for (int i = -2; i <= 2; i++) {
                int px = Math.round(x + i * ux + j * vx);
                int py = Math.round(y + i * uy + j * vy);
                if (px < 0 || py < 0 || px >= width || py >= height) return false;
                boolean dark = Math.max(Math.abs(i), Math.abs(j)) != 1;
                if (isBlack(px, py) != dark && ++wrong > 2) return false;
            }
        }
        return true;
    }
}
