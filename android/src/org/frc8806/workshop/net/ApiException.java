package org.frc8806.workshop.net;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.IOException;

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
        }
        return new ApiException(response.code, code, detail, params);
    }
}
