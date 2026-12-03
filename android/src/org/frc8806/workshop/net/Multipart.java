package org.frc8806.workshop.net;

import java.io.ByteArrayOutputStream;
import java.nio.charset.StandardCharsets;
import java.security.SecureRandom;
import java.util.Locale;

/** A multipart/form-data body: text fields and JPEG photos, as the server's forms expect. */
public final class Multipart {
    private final String boundary;
    private final ByteArrayOutputStream out = new ByteArrayOutputStream();

    public Multipart() {
        boundary = "----FCguestsys" + Long.toHexString(new SecureRandom().nextLong());
    }

    /** Adds a text field; null or blank values are left out. */
    public Multipart field(String name, String value) {
        if (value == null || value.trim().isEmpty()) return this;
        write("--" + boundary + "\r\n");
        write("Content-Disposition: form-data; name=\"" + name + "\"\r\n\r\n");
        write(value.trim());
        write("\r\n");
        return this;
    }

    public Multipart file(String name, String filename, String type, byte[] data) {
        write("--" + boundary + "\r\n");
        write(String.format(Locale.ROOT, "Content-Disposition: form-data; name=\"%s\"; filename=\"%s\"\r\n", name, filename));
        write("Content-Type: " + type + "\r\n\r\n");
        out.write(data, 0, data.length);
        write("\r\n");
        return this;
    }

    public Multipart jpeg(String name, byte[] data, int index) {
        return file(name, "photo-" + index + ".jpg", "image/jpeg", data);
    }

    String contentType() {
        return "multipart/form-data; boundary=" + boundary;
    }

    byte[] bytes() {
        ByteArrayOutputStream copy = new ByteArrayOutputStream(out.size() + 64);
        byte[] body = out.toByteArray();
        copy.write(body, 0, body.length);
        byte[] end = ("--" + boundary + "--\r\n").getBytes(StandardCharsets.UTF_8);
        copy.write(end, 0, end.length);
        return copy.toByteArray();
    }

    private void write(String text) {
        byte[] bytes = text.getBytes(StandardCharsets.UTF_8);
        out.write(bytes, 0, bytes.length);
    }
}
