package org.frc8806.workshop.net;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.IOException;
import java.util.List;
import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * The server answered with an error: {@code {"detail": message, "code": code, "params": {...}}}.
 * {@link #code} is stable and is what the app translates; {@link #detail} is the server's English.
 */
public final class ApiException extends IOException {
    private static final long serialVersionUID = 1L;

    public final int status;
    public final String code;
    public final String detail;
    public final transient JSONObject params;

    ApiException(int status, String code, String detail, JSONObject params) {
        super(status + " " + code + ": " + detail);
        this.status = status;
        this.code = code;
        this.detail = detail;
        this.params = params == null ? new JSONObject() : params;
    }

    /** The session ended (or never started): sign in again. */
    public boolean signedOut() {
        return status == 401;
    }

    static ApiException from(Http.Response response) {
        String code = "error";
        String detail = "HTTP " + response.code;
        JSONObject params = null;
        try {
            JSONObject body = new JSONObject(response.text());
            Object raw = body.opt("detail");
            if (raw instanceof String) {
                detail = (String) raw;
            } else if (raw instanceof JSONArray && ((JSONArray) raw).length() > 0) {
                // FastAPI's own validation errors: a list of problems, no code.
                detail = ((JSONArray) raw).optJSONObject(0) != null
                        ? ((JSONArray) raw).optJSONObject(0).optString("msg", detail) : detail;
                code = "invalid_input";
            }
            code = body.optString("code", code);
            params = body.optJSONObject("params");
        } catch (Exception ignored) {
            if (response.code == 404) code = "not_found";
            String cloudflare = cloudflare(response);
            if (cloudflare != null) code = cloudflare;
        }
        return new ApiException(response.code, code, detail, params);
    }

    // Cloudflare's own error pages say "Error 1003" (HTML) or "error code: 1003" (plain text).
    private static final Pattern CLOUDFLARE_ERROR = Pattern.compile(
            "(?:Error|error code:?)\\s*(1\\d{3})\\b|cf-error-code[^>]*>\\s*(1\\d{3})\\b");

    /** A code for an answer Cloudflare wrote in place of the server (a tunnel), or null. */
    static String cloudflare(Http.Response response) {
        String text = response.text();
        if (text.length() > 200_000) text = text.substring(0, 200_000);
        Matcher match = CLOUDFLARE_ERROR.matcher(text);
        String number = match.find() ? (match.group(1) != null ? match.group(1) : match.group(2)) : "";
        // A quick tunnel's temporary address answers 530 with error 1033 or 1003 once nothing is
        // connected to it: never an IP number there, so not "cloudflare_ip".
        boolean quick = response.host.toLowerCase(Locale.ROOT).endsWith(".trycloudflare.com");
        if (quick && (number.equals("1003") || number.equals("1033") || response.code == 530)) {
            return "quick_tunnel_gone";
        }
        if (number.equals("1003")) return "cloudflare_ip";
        if (number.equals("1033") || response.code == 530) return "tunnel_down";
        List<String> mitigated = response.header("cf-mitigated");
        boolean challenge = mitigated != null && mitigated.contains("challenge");
        if (challenge || ((response.code == 403 || response.code == 429)
                && text.contains("challenge-platform"))) {
            return "cloudflare_blocked";
        }
        return null;
    }
}
