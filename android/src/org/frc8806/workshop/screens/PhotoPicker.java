package org.frc8806.workshop.screens;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.ClipData;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Matrix;
import android.media.ExifInterface;
import android.net.Uri;
import android.provider.MediaStore;

import org.frc8806.workshop.Async;
import org.frc8806.workshop.BaseActivity;
import org.frc8806.workshop.PhotoFiles;
import org.frc8806.workshop.R;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.IOException;
import java.io.InputStream;
import java.util.ArrayList;
import java.util.List;

/**
 * Face photos from the phone's camera app or its gallery, as JPEGs ready to upload: upright
 * (EXIF rotation applied) and at most 1280 px on the long side.
 */
public final class PhotoPicker {
    public interface Picked {
        void picked(List<byte[]> photos);
    }

    private static final int REQ_CAMERA = 41;
    private static final int REQ_GALLERY = 42;
    private static final int MAX_SIDE = 1280;
    private static final int MAX_PHOTOS = 10;

    private final BaseActivity activity;
    private final Picked onPicked;

    public PhotoPicker(BaseActivity activity, Picked onPicked) {
        this.activity = activity;
        this.onPicked = onPicked;
    }

    /**
     * One photo with the camera app. The app declares the camera permission (for scanning QR
     * codes), and Android then lets it open the camera app only once that permission is granted.
     */
    public void takePhotos() {
        activity.withPermission(android.Manifest.permission.CAMERA, this::openCamera,
                () -> activity.toast(R.string.camera_denied_photos));
    }

    private void openCamera() {
        File file = PhotoFiles.cameraFile(activity);
        if (file.exists() && !file.delete()) return;
        Intent intent = new Intent(MediaStore.ACTION_IMAGE_CAPTURE)
                .putExtra(MediaStore.EXTRA_OUTPUT, PhotoFiles.uri(activity))
                .addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_READ_URI_PERMISSION);
        try {
            activity.startActivityForResult(intent, REQ_CAMERA);
        } catch (ActivityNotFoundException | SecurityException e) {
            activity.toast(R.string.no_camera_app);
        }
    }

    public void choosePhotos() {
        Intent intent = new Intent(Intent.ACTION_GET_CONTENT)
                .setType("image/*")
                .addCategory(Intent.CATEGORY_OPENABLE)
                .putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
        try {
            activity.startActivityForResult(Intent.createChooser(intent, activity.getString(R.string.choose_photos)), REQ_GALLERY);
        } catch (ActivityNotFoundException e) {
            activity.toast(R.string.no_gallery_app);
        }
    }

    /** Forwarded from the activity; ignores results that are not ours. */
    public void onActivityResult(int requestCode, int resultCode, Intent data) {
        if (resultCode != Activity.RESULT_OK || (requestCode != REQ_CAMERA && requestCode != REQ_GALLERY)) return;
        List<Uri> uris = new ArrayList<>();
        if (requestCode == REQ_CAMERA) {
            uris.add(Uri.fromFile(PhotoFiles.cameraFile(activity)));
        } else if (data != null) {
            ClipData clip = data.getClipData();
            if (clip != null) {
                for (int i = 0; i < clip.getItemCount() && uris.size() < MAX_PHOTOS; i++) uris.add(clip.getItemAt(i).getUri());
            } else if (data.getData() != null) {
                uris.add(data.getData());
            }
        }
        if (uris.isEmpty()) return;
        Async.run(activity, () -> {
            List<byte[]> photos = new ArrayList<>();
            for (Uri uri : uris) {
                byte[] jpeg = prepare(uri);
                if (jpeg != null) photos.add(jpeg);
            }
            return photos;
        }, photos -> {
            if (photos.isEmpty()) activity.toast(R.string.photos_unreadable);
            else onPicked.picked(photos);
        }, activity::showError);
    }

    private InputStream open(Uri uri) throws IOException {
        if ("file".equals(uri.getScheme())) return new java.io.FileInputStream(uri.getPath());
        InputStream in = activity.getContentResolver().openInputStream(uri);
        if (in == null) throw new IOException("Cannot open " + uri);
        return in;
    }

    /** Decode (downsampled), turn upright, scale and re-encode; null when it is not an image. */
    private byte[] prepare(Uri uri) throws IOException {
        BitmapFactory.Options bounds = new BitmapFactory.Options();
        bounds.inJustDecodeBounds = true;
        try (InputStream in = open(uri)) {
            BitmapFactory.decodeStream(in, null, bounds);
        }
        if (bounds.outWidth <= 0 || bounds.outHeight <= 0) return null;
        BitmapFactory.Options options = new BitmapFactory.Options();
        int longest = Math.max(bounds.outWidth, bounds.outHeight);
        while (longest / (options.inSampleSize * 2) >= MAX_SIDE) options.inSampleSize = Math.max(1, options.inSampleSize) * 2;
        Bitmap bitmap;
        try (InputStream in = open(uri)) {
            bitmap = BitmapFactory.decodeStream(in, null, options);
        }
        if (bitmap == null) return null;

        int rotation = 0;
        try (InputStream in = open(uri)) {
            int orientation = new ExifInterface(in).getAttributeInt(ExifInterface.TAG_ORIENTATION, ExifInterface.ORIENTATION_NORMAL);
            if (orientation == ExifInterface.ORIENTATION_ROTATE_90) rotation = 90;
            else if (orientation == ExifInterface.ORIENTATION_ROTATE_180) rotation = 180;
            else if (orientation == ExifInterface.ORIENTATION_ROTATE_270) rotation = 270;
        } catch (IOException ignored) {
            // No EXIF: keep it as it is.
        }
        float scale = Math.min(1f, (float) MAX_SIDE / Math.max(bitmap.getWidth(), bitmap.getHeight()));
        if (rotation != 0 || scale < 1f) {
            Matrix matrix = new Matrix();
            matrix.postScale(scale, scale);
            matrix.postRotate(rotation);
            Bitmap turned = Bitmap.createBitmap(bitmap, 0, 0, bitmap.getWidth(), bitmap.getHeight(), matrix, true);
            if (turned != bitmap) bitmap.recycle();
            bitmap = turned;
        }
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        bitmap.compress(Bitmap.CompressFormat.JPEG, 90, out);
        bitmap.recycle();
        return out.toByteArray();
    }
}
