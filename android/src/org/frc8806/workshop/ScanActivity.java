package org.frc8806.workshop;

import android.Manifest;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Canvas;
import android.graphics.ImageFormat;
import android.graphics.Matrix;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.RectF;
import android.graphics.SurfaceTexture;
import android.hardware.camera2.CameraAccessException;
import android.hardware.camera2.CameraCaptureSession;
import android.hardware.camera2.CameraCharacteristics;
import android.hardware.camera2.CameraDevice;
import android.hardware.camera2.CameraManager;
import android.hardware.camera2.CaptureRequest;
import android.hardware.camera2.params.StreamConfigurationMap;
import android.media.Image;
import android.media.ImageReader;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.HandlerThread;
import android.provider.Settings;
import android.util.Size;
import android.view.Gravity;
import android.view.HapticFeedbackConstants;
import android.view.Surface;
import android.view.TextureView;
import android.view.View;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.frc8806.workshop.qr.QrReader;
import org.frc8806.workshop.ui.Ui;

import java.nio.ByteBuffer;
import java.util.Arrays;

/**
 * Reads the QR code the admin panel shows (Link my phone, or a student's Phones section) with
 * the back camera, then hands it to {@link LinkActivity}. Frames are read on the phone and
 * never stored or sent anywhere.
 */
public class ScanActivity extends BaseActivity implements TextureView.SurfaceTextureListener {
    /** Enough to read a code across a room's width of screen; small enough to read every frame. */
    private static final long MAX_PIXELS = 1280L * 720L;
    private static final String PREFIX = "fcguestsys://link";

    private TextureView preview;
    private TextView hint;
    private TextView torch;
    private LinearLayout problem;
    private TextView problemText;
    private TextView problemSettings;
    private TextView problemClose;

    private boolean permitted;
    private boolean running;
    private boolean done;
    private boolean torchOn;

    private HandlerThread thread;
    private Handler frames;
    private CameraDevice camera;
    private CameraCaptureSession session;
    private ImageReader reader;
    private Surface previewSurface;
    private Size size;
    private int sensorOrientation = 90;
    private boolean continuousFocus;

    /** Used on the frame thread only. */
    private final QrReader qr = new QrReader();
    private byte[] luminance = new byte[0];
    private final Runnable resetHint = () -> {
        if (hint != null) hint.setText(R.string.scan_hint);
    };

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(0xFF000000);
        preview = new TextureView(this);
        preview.setSurfaceTextureListener(this);
        root.addView(preview, new FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));
        root.addView(new Viewfinder(this), new FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));

        LinearLayout top = Ui.row(this);
        top.setGravity(Gravity.CENTER_VERTICAL);
        int pad = Ui.dp(this, 8);
        ImageView back = Ui.icon(this, R.drawable.ic_back, Ui.FG, 24);
        back.setPadding(pad, pad, pad, pad);
        back.setBackground(Ui.pressable());
        back.setContentDescription(getString(R.string.cancel));
        back.setOnClickListener(v -> finish());
        LinearLayout.LayoutParams backParams = new LinearLayout.LayoutParams(Ui.dp(this, 48), Ui.dp(this, 48));
        top.addView(back, backParams);
        top.addView(Ui.text(this, getString(R.string.scan_title), 18, Ui.FG, Ui.MEDIUM), Ui.left(this, 4));
        LinearLayout topFrame = Ui.column(this);
        topFrame.setPadding(pad, pad, pad, pad);
        topFrame.addView(top, Ui.matchWrap());
        Ui.padForSystemBars(topFrame, true, false);
        root.addView(topFrame, new FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.WRAP_CONTENT, Gravity.TOP));

        LinearLayout bottom = Ui.column(this);
        bottom.setGravity(Gravity.CENTER_HORIZONTAL);
        int side = Ui.dp(this, 24);
        bottom.setPadding(side, side, side, Ui.dp(this, 32));
        hint = Ui.body(this, getString(R.string.scan_hint));
        hint.setTextColor(Ui.FG);
        hint.setGravity(Gravity.CENTER_HORIZONTAL);
        hint.setShadowLayer(Ui.dp(this, 6), 0, 0, 0xE6000000); // readable over any picture
        bottom.addView(hint, Ui.matchWrap());
        torch = Ui.button(this, getString(R.string.scan_torch), Ui.Tone.NEUTRAL);
        torch.setVisibility(View.GONE);
        torch.setOnClickListener(v -> toggleTorch());
        showTorch();
        bottom.addView(torch, Ui.wrapTop(this, 16));
        FrameLayout.LayoutParams bottomParams = new FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.WRAP_CONTENT, Gravity.BOTTOM);
        Ui.padForSystemBars(bottom, false, true);
        root.addView(bottom, bottomParams);

        problem = Ui.column(this);
        problem.setGravity(Gravity.CENTER_VERTICAL);
        problem.setPadding(side, side, side, side);
        problem.setBackgroundColor(Ui.BG);
        problem.addView(Ui.eyebrow(this, getString(R.string.scan_title)));
        problemText = Ui.body(this, "");
        problem.addView(problemText, Ui.top(this, 12));
        LinearLayout buttons = Ui.row(this);
        problemSettings = Ui.button(this, getString(R.string.scan_open_settings), Ui.Tone.ACCENT);
        problemSettings.setOnClickListener(v -> startActivity(new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                Uri.fromParts("package", getPackageName(), null))));
        buttons.addView(problemSettings);
        problemClose = Ui.button(this, getString(R.string.cancel), Ui.Tone.NEUTRAL);
        problemClose.setOnClickListener(v -> finish());
        buttons.addView(problemClose, Ui.left(this, 12));
        problem.addView(buttons, Ui.top(this, 24));
        problem.setVisibility(View.GONE);
        problem.setClickable(true); // nothing behind it reacts
        root.addView(problem, new FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));
        setContentView(root);

        if (!getPackageManager().hasSystemFeature(PackageManager.FEATURE_CAMERA_ANY)) {
            showProblem(R.string.scan_no_camera, false);
            return;
        }
        withPermission(Manifest.permission.CAMERA, () -> {
            permitted = true;
            start();
        }, () -> showProblem(R.string.scan_camera_denied, true));
    }

    @Override
    protected void onResume() {
        super.onResume();
        // Back from the app's settings, where the camera may have been allowed.
        if (!permitted && checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) {
            permitted = true;
            problem.setVisibility(View.GONE);
        }
        start();
    }

    @Override
    protected void onPause() {
        stop();
        super.onPause();
    }

    @Override
    protected void onDestroy() {
        Async.cancel(resetHint);
        super.onDestroy();
    }

    private void showProblem(int message, boolean withSettings) {
        stop();
        problemText.setText(message);
        problemSettings.setVisibility(withSettings ? View.VISIBLE : View.GONE);
        ((LinearLayout.LayoutParams) problemClose.getLayoutParams()).leftMargin = withSettings ? Ui.dp(this, 12) : 0;
        problemClose.requestLayout();
        problem.setVisibility(View.VISIBLE);
    }

    /* -------------------------------------------------------------------- camera */

    private void start() {
        if (running || done || !permitted || !inFront() || !preview.isAvailable()) return;
        CameraManager manager = getSystemService(CameraManager.class);
        try {
            String id = backCamera(manager);
            if (id == null) {
                showProblem(R.string.scan_no_camera, false);
                return;
            }
            CameraCharacteristics info = manager.getCameraCharacteristics(id);
            StreamConfigurationMap map = info.get(CameraCharacteristics.SCALER_STREAM_CONFIGURATION_MAP);
            size = map == null ? null : chooseSize(map);
            if (size == null) {
                showProblem(R.string.scan_no_camera, false);
                return;
            }
            Integer orientation = info.get(CameraCharacteristics.SENSOR_ORIENTATION);
            sensorOrientation = orientation == null ? 90 : orientation;
            Boolean flash = info.get(CameraCharacteristics.FLASH_INFO_AVAILABLE);
            torch.setVisibility(flash != null && flash ? View.VISIBLE : View.GONE);
            int[] focusModes = info.get(CameraCharacteristics.CONTROL_AF_AVAILABLE_MODES);
            continuousFocus = false;
            if (focusModes != null) {
                for (int mode : focusModes) if (mode == CaptureRequest.CONTROL_AF_MODE_CONTINUOUS_PICTURE) continuousFocus = true;
            }

            running = true;
            thread = new HandlerThread("qr-frames");
            thread.start();
            frames = new Handler(thread.getLooper());
            reader = ImageReader.newInstance(size.getWidth(), size.getHeight(), ImageFormat.YUV_420_888, 2);
            reader.setOnImageAvailableListener(this::onFrame, frames);
            fitPreview();
            // Callbacks on the main thread (null handler), where start() and stop() run too.
            manager.openCamera(id, new CameraDevice.StateCallback() {
                @Override
                public void onOpened(CameraDevice device) {
                    if (!running) {
                        device.close();
                        return;
                    }
                    camera = device;
                    startSession();
                }

                @Override
                public void onDisconnected(CameraDevice device) {
                    device.close();
                    if (camera == device) camera = null;
                }

                @Override
                public void onError(CameraDevice device, int error) {
                    device.close();
                    if (camera == device) camera = null;
                    if (running) showProblem(R.string.scan_no_camera, false);
                }
            }, null);
        } catch (CameraAccessException | SecurityException | IllegalArgumentException e) {
            showProblem(R.string.scan_no_camera, false);
        }
    }

    private void startSession() {
        try {
            SurfaceTexture texture = preview.getSurfaceTexture();
            if (texture == null) return;
            texture.setDefaultBufferSize(size.getWidth(), size.getHeight());
            previewSurface = new Surface(texture);
            camera.createCaptureSession(Arrays.asList(previewSurface, reader.getSurface()), new CameraCaptureSession.StateCallback() {
                @Override
                public void onConfigured(CameraCaptureSession configured) {
                    if (!running || camera == null) {
                        configured.close();
                        return;
                    }
                    session = configured;
                    repeat();
                }

                @Override
                public void onConfigureFailed(CameraCaptureSession failed) {
                    if (running) showProblem(R.string.scan_no_camera, false);
                }
            }, null);
        } catch (CameraAccessException | IllegalStateException | IllegalArgumentException e) {
            showProblem(R.string.scan_no_camera, false);
        }
    }

    /** (Re)start the stream to the screen and the reader, with the light on or off. */
    private void repeat() {
        if (session == null || camera == null) return;
        try {
            CaptureRequest.Builder request = camera.createCaptureRequest(CameraDevice.TEMPLATE_PREVIEW);
            request.addTarget(previewSurface);
            request.addTarget(reader.getSurface());
            request.set(CaptureRequest.CONTROL_MODE, CaptureRequest.CONTROL_MODE_AUTO);
            if (continuousFocus) request.set(CaptureRequest.CONTROL_AF_MODE, CaptureRequest.CONTROL_AF_MODE_CONTINUOUS_PICTURE);
            request.set(CaptureRequest.CONTROL_AE_MODE, CaptureRequest.CONTROL_AE_MODE_ON);
            request.set(CaptureRequest.FLASH_MODE, torchOn ? CaptureRequest.FLASH_MODE_TORCH : CaptureRequest.FLASH_MODE_OFF);
            session.setRepeatingRequest(request.build(), null, null);
        } catch (CameraAccessException | IllegalStateException e) {
            showProblem(R.string.scan_no_camera, false);
        }
    }

    private void toggleTorch() {
        torchOn = !torchOn;
        showTorch();
        repeat();
    }

    private void showTorch() {
        torch.setSelected(torchOn);
        torch.setBackground(Ui.ripple(Ui.box(torchOn ? Ui.ACCENT : 0x99000000, torchOn ? Ui.ACCENT : Ui.RULE_3, Ui.dp(this, 1))));
    }

    private void stop() {
        running = false;
        if (session != null) {
            session.close();
            session = null;
        }
        if (camera != null) {
            camera.close();
            camera = null;
        }
        if (thread != null) {
            thread.quitSafely();
            try {
                thread.join(500);
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
            }
            thread = null;
            frames = null;
        }
        if (reader != null) {
            reader.close();
            reader = null;
        }
        if (previewSurface != null) {
            previewSurface.release();
            previewSurface = null;
        }
    }

    private static String backCamera(CameraManager manager) throws CameraAccessException {
        String any = null;
        for (String id : manager.getCameraIdList()) {
            Integer facing = manager.getCameraCharacteristics(id).get(CameraCharacteristics.LENS_FACING);
            if (facing != null && facing == CameraCharacteristics.LENS_FACING_BACK) return id;
            if (any == null) any = id;
        }
        return any;
    }

    /** The largest size up to {@link #MAX_PIXELS} that both the screen and the reader can take. */
    private static Size chooseSize(StreamConfigurationMap map) {
        Size[] readable = map.getOutputSizes(ImageFormat.YUV_420_888);
        Size[] showable = map.getOutputSizes(SurfaceTexture.class);
        if (readable == null || readable.length == 0) return null;
        Size best = null;
        Size smallest = null;
        for (Size candidate : readable) {
            long pixels = (long) candidate.getWidth() * candidate.getHeight();
            if (showable != null && !Arrays.asList(showable).contains(candidate)) continue;
            if (smallest == null || pixels < (long) smallest.getWidth() * smallest.getHeight()) smallest = candidate;
            if (pixels <= MAX_PIXELS && (best == null || pixels > (long) best.getWidth() * best.getHeight())) best = candidate;
        }
        return best != null ? best : smallest != null ? smallest : readable[readable.length - 1];
    }

    /** Fill the screen with the camera's picture in its own shape (cropping what does not fit). */
    private void fitPreview() {
        if (size == null) return;
        int viewWidth = preview.getWidth();
        int viewHeight = preview.getHeight();
        if (viewWidth == 0 || viewHeight == 0) return;
        int rotation = getWindowManager().getDefaultDisplay().getRotation();
        float cx = viewWidth / 2f;
        float cy = viewHeight / 2f;
        Matrix matrix = new Matrix();
        if (rotation == Surface.ROTATION_90 || rotation == Surface.ROTATION_270) {
            RectF view = new RectF(0, 0, viewWidth, viewHeight);
            RectF buffer = new RectF(0, 0, size.getHeight(), size.getWidth());
            buffer.offset(cx - buffer.centerX(), cy - buffer.centerY());
            matrix.setRectToRect(view, buffer, Matrix.ScaleToFit.FILL);
            float scale = Math.max((float) viewHeight / size.getHeight(), (float) viewWidth / size.getWidth());
            matrix.postScale(scale, scale, cx, cy);
            matrix.postRotate(90 * (rotation - 2), cx, cy);
        } else {
            // Android turns the picture upright and stretches it to the view: undo the stretch.
            boolean sideways = sensorOrientation % 180 != 0;
            float pictureWidth = sideways ? size.getHeight() : size.getWidth();
            float pictureHeight = sideways ? size.getWidth() : size.getHeight();
            float scale = Math.max(viewWidth / pictureWidth, viewHeight / pictureHeight);
            matrix.setScale(pictureWidth * scale / viewWidth, pictureHeight * scale / viewHeight, cx, cy);
            if (rotation == Surface.ROTATION_180) matrix.postRotate(180, cx, cy);
        }
        preview.setTransform(matrix);
    }

    /* -------------------------------------------------------------------- frames */

    /** On the frame thread: read the brightness plane and look for a QR code in it. */
    private void onFrame(ImageReader source) {
        Image image = null;
        String text = null;
        try {
            image = source.acquireLatestImage();
            if (image == null) return;
            Image.Plane plane = image.getPlanes()[0]; // Y: one byte per pixel
            ByteBuffer buffer = plane.getBuffer();
            int width = image.getWidth();
            int height = image.getHeight();
            int stride = plane.getRowStride();
            int length = buffer.remaining();
            if (luminance.length < length) luminance = new byte[length];
            buffer.get(luminance, 0, length);
            image.close();
            image = null;
            text = qr.read(luminance, width, height, stride);
        } catch (IllegalStateException e) {
            return; // the reader closed while we were at it
        } finally {
            if (image != null) image.close();
        }
        if (text != null) {
            String found = text;
            Async.post(this, () -> found(found));
        }
    }

    private void found(String text) {
        if (done) return;
        if (text.regionMatches(true, 0, PREFIX, 0, PREFIX.length())) {
            done = true;
            preview.performHapticFeedback(HapticFeedbackConstants.VIRTUAL_KEY);
            stop();
            startActivity(new Intent(this, LinkActivity.class)
                    .setData(Uri.parse(text))
                    .putExtra(LinkActivity.EXTRA_FROM_SCANNER, true));
            finish();
            return;
        }
        if (text.regionMatches(true, 0, SignInActivity.PREFIX, 0, SignInActivity.PREFIX.length())) {
            // The admin panel's sign-in page: sign that computer in as this app's account.
            done = true;
            preview.performHapticFeedback(HapticFeedbackConstants.VIRTUAL_KEY);
            stop();
            startActivity(new Intent(this, SignInActivity.class).setData(Uri.parse(text)));
            finish();
            return;
        }
        hint.setText(R.string.scan_not_ours);
        Async.cancel(resetHint);
        Async.later(resetHint, 4000);
    }

    /* ------------------------------------------------------------ TextureView */

    @Override
    public void onSurfaceTextureAvailable(SurfaceTexture texture, int width, int height) {
        start();
    }

    @Override
    public void onSurfaceTextureSizeChanged(SurfaceTexture texture, int width, int height) {
        fitPreview();
    }

    @Override
    public boolean onSurfaceTextureDestroyed(SurfaceTexture texture) {
        stop();
        return true;
    }

    @Override
    public void onSurfaceTextureUpdated(SurfaceTexture texture) {}

    /** Darkens all but a square in the middle, with corner marks: where to put the code. */
    private static final class Viewfinder extends View {
        private final Paint shade = new Paint();
        private final Paint corners = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Path path = new Path();
        private final RectF hole = new RectF();

        Viewfinder(Context context) {
            super(context);
            shade.setColor(0x8C000000);
            corners.setColor(Ui.FG);
            corners.setStyle(Paint.Style.STROKE);
            corners.setStrokeWidth(Ui.dp(context, 3));
            corners.setStrokeCap(Paint.Cap.SQUARE);
            setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO);
        }

        @Override
        protected void onDraw(Canvas canvas) {
            float side = Math.min(getWidth(), getHeight()) * 0.72f;
            float left = (getWidth() - side) / 2f;
            float top = (getHeight() - side) / 2f - getHeight() * 0.04f;
            hole.set(left, top, left + side, top + side);
            path.reset();
            path.setFillType(Path.FillType.EVEN_ODD);
            path.addRect(0, 0, getWidth(), getHeight(), Path.Direction.CW);
            path.addRect(hole, Path.Direction.CW);
            canvas.drawPath(path, shade);
            float arm = side * 0.12f;
            float[][] marks = {{hole.left, hole.top, 1, 1}, {hole.right, hole.top, -1, 1},
                {hole.left, hole.bottom, 1, -1}, {hole.right, hole.bottom, -1, -1}};
            for (float[] m : marks) {
                canvas.drawLine(m[0], m[1], m[0] + arm * m[2], m[1], corners);
                canvas.drawLine(m[0], m[1], m[0], m[1] + arm * m[3], corners);
            }
        }
    }
}
