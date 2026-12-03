package org.frc8806.workshop.ui;

import android.app.Activity;
import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Rect;
import android.graphics.RectF;
import android.view.View;

import java.util.Locale;

/** A square face photo, or the person's initials while there is none. */
public class Avatar extends View {
    private final Paint fill = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint letters = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint frame = new Paint();
    private final Paint image = new Paint(Paint.FILTER_BITMAP_FLAG);
    private final Rect source = new Rect();
    private final RectF target = new RectF();
    private Bitmap bitmap;
    private String initials = "";
    private String key;
    private final int size;

    public Avatar(Context context, int sizeDp) {
        super(context);
        size = Ui.dp(context, sizeDp);
        fill.setColor(Ui.SURFACE_2);
        letters.setColor(Ui.MUTED);
        letters.setTypeface(Ui.MEDIUM);
        letters.setTextAlign(Paint.Align.CENTER);
        letters.setTextSize(size * 0.36f);
        frame.setStyle(Paint.Style.STROKE);
        frame.setColor(Ui.RULE_2);
        frame.setStrokeWidth(Math.max(1, Ui.dp(context, 1)));
    }

    @Override
    protected void onMeasure(int widthMeasureSpec, int heightMeasureSpec) {
        setMeasuredDimension(resolveSize(size, widthMeasureSpec), resolveSize(size, heightMeasureSpec));
    }

    /** Show the initials of {@code name}, then the photo behind {@code photoKey} once loaded. */
    public void show(Activity owner, String name, String photoKey) {
        initials = initialsOf(name);
        key = photoKey;
        bitmap = photoKey == null ? null : Photos.cached(photoKey);
        invalidate();
        if (photoKey != null && bitmap == null) {
            Photos.load(owner, photoKey, loaded -> {
                if (photoKey.equals(key)) {
                    bitmap = loaded;
                    invalidate();
                }
            });
        }
    }

    public void show(Bitmap photo) {
        key = null;
        bitmap = photo;
        invalidate();
    }

    @Override
    protected void onDraw(Canvas canvas) {
        int w = getWidth();
        int h = getHeight();
        target.set(0, 0, w, h);
        if (bitmap != null) {
            // Centre-crop the photo into the square.
            float scale = Math.max((float) w / bitmap.getWidth(), (float) h / bitmap.getHeight());
            int sw = Math.round(w / scale);
            int sh = Math.round(h / scale);
            int sx = (bitmap.getWidth() - sw) / 2;
            int sy = (bitmap.getHeight() - sh) / 2;
            source.set(sx, sy, sx + sw, sy + sh);
            canvas.drawBitmap(bitmap, source, target, image);
        } else {
            canvas.drawRect(target, fill);
            float y = h / 2f - (letters.descent() + letters.ascent()) / 2f;
            canvas.drawText(initials, w / 2f, y, letters);
        }
        float half = frame.getStrokeWidth() / 2f;
        canvas.drawRect(half, half, w - half, h - half, frame);
    }

    static String initialsOf(String name) {
        if (name == null || name.trim().isEmpty()) return "?";
        String trimmed = name.trim();
        // Chinese names: the first character is the family name; show the given name instead.
        if (Character.UnicodeScript.of(trimmed.codePointAt(0)) == Character.UnicodeScript.HAN) {
            return trimmed.length() >= 3 ? trimmed.substring(trimmed.length() - 2) : trimmed;
        }
        String[] words = trimmed.split("\\s+");
        StringBuilder out = new StringBuilder();
        out.appendCodePoint(words[0].codePointAt(0));
        if (words.length > 1) out.appendCodePoint(words[words.length - 1].codePointAt(0));
        return out.toString().toUpperCase(Locale.ROOT);
    }
}
