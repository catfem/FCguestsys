import Foundation

/// The server answered with an error: {"detail": message, "code": code, "params": {...}}. The
/// code is stable and is what the app translates; detail is the server's English.
struct APIError: Error {
    let status: Int
    let code: String
    let detail: String
    let params: JSON

    /// The session ended (or never started): sign in again.
    var signedOut: Bool { status == 401 }

    static func from(_ response: HTTP.Response) -> APIError {
        var code = "error"
        var detail = "HTTP \(response.status)"
        var params = JSON(nil)
        if let body = try? JSON(data: response.body), body.isObject {
            if let text = body["detail"].string {
                detail = text
            } else if let first = body["detail"].array.first {
                // FastAPI's own validation errors: a list of problems, no code.
                detail = first["msg"].text(detail)
                code = "invalid_input"
            }
            code = body["code"].text(code)
            params = body["params"]
        } else {
            if response.status == 404 { code = "not_found" }
            if let cloudflare = cloudflare(response) { code = cloudflare }
        }
        return APIError(status: response.status, code: code, detail: detail, params: params)
    }

    /// A code for an answer Cloudflare wrote in place of the server (through a tunnel), or nil.
    /// Its error pages say "Error 1003" (HTML) or "error code: 1003" (plain text).
    static func cloudflare(_ response: HTTP.Response) -> String? {
        let text = String(response.text.prefix(200_000))
        let pattern = #"(?:Error|error code:?)\s*(1\d{3})\b|cf-error-code[^>]*>\s*(1\d{3})\b"#
        var number = ""
        if let regex = try? NSRegularExpression(pattern: pattern),
           let match = regex.firstMatch(in: text, range: NSRange(text.startIndex..., in: text)) {
            for group in 1...2 {
                if let range = Range(match.range(at: group), in: text) { number = String(text[range]) }
            }
        }
        // A quick tunnel's temporary address answers 530 with error 1033 or 1003 once nothing is
        // connected to it: never an IP number there, so not "cloudflare_ip".
        let host = response.response.url?.host?.lowercased() ?? ""
        if host.hasSuffix(".trycloudflare.com") && (["1003", "1033"].contains(number) || response.status == 530) {
            return "quick_tunnel_gone"
        }
        if number == "1003" { return "cloudflare_ip" }
        if number == "1033" || response.status == 530 { return "tunnel_down" }
        let challenge = (response.header("cf-mitigated") ?? "").contains("challenge")
        if challenge || ((response.status == 403 || response.status == 429) && text.contains("challenge-platform")) {
            return "cloudflare_blocked"
        }
        return nil
    }
}

/// What went wrong, in the phone's language.
enum Errors {
    static func message(_ error: Error) -> String {
        if let api = error as? APIError { return server(api) }
        if error is HTTP.UntrustedServer { return L("cert_changed") }
        if let url = error as? URLError {
            if url.code == .timedOut { return L("error_timeout") }
            return L("error_offline")
        }
        if error is CancellationError { return L("error_offline") }
        if (error as NSError).domain == NSURLErrorDomain { return L("error_offline") }
        return L("error_unexpected")
    }

    private static func server(_ e: APIError) -> String {
        let p = e.params
        switch e.code {
        case "forbidden": return L("error_forbidden")
        case "view_only": return L("error_view_only")
        case "admin_only": return L("error_admin_only")
        case "signin_expired": return L("error_signin_expired")
        case "password_change_required": return L("error_password_change_required")
        case "placeholder_password_remote": return L("error_placeholder_password_remote")
        case "kiosk_not_paired": return L("error_kiosk_not_paired")
        case "cloudflare_ip": return L("error_cloudflare_ip")
        case "tunnel_down": return L("error_tunnel_down")
        case "quick_tunnel_gone": return L("error_quick_tunnel_gone")
        case "quick_tunnel_off": return L("error_quick_tunnel_off")
        case "cloudflare_blocked": return L("error_cloudflare_blocked")
        case "update_unsupervised": return L("error_update_unsupervised")
        case "update_blocked": return L("error_update_blocked")
        case "update_none": return L("error_update_none")
        case "update_pending": return L("error_update_pending")
        case "username_taken": return L("error_username_taken", p["username"].text)
        case "invalid_username": return L("error_invalid_username")
        case "last_admin": return L("error_last_admin")
        case "own_account": return L("error_own_account")
        case "wrong_password": return L("error_wrong_password")
        case "same_password": return L("error_same_password")
        case "weak_password": return L("error_weak_password", p["min"].int ?? 10)
        case "account_not_found": return L("error_account_not_found")
        case "device_not_found": return L("error_device_not_found")
        case "camera_not_found": return L("error_camera_not_found")
        case "camera_needed": return L("error_camera_needed")
        case "too_many_cameras": return L("error_too_many_cameras", p["max"].int ?? 4)
        case "export_not_found": return L("error_export_not_found")
        case "capture_not_found": return L("error_capture_not_found")
        case "access_photo_not_found": return L("error_access_photo_not_found")
        case "access_event_not_found": return L("error_access_event_not_found")
        case "not_a_kiosk_name": return L("error_not_a_kiosk_name")
        case "card_id_taken": return L("error_card_id_taken", p["card_id"].text)
        case "invalid_input": return L("error_invalid_input")
        case "no_member_card": return L("error_no_member_card")
        case "card_invalid": return L("error_card_invalid")
        case "card_photo_invalid": return L("error_card_photo_invalid")
        case "card_kind_unknown": return L("error_card_kind_unknown")
        case "card_already_made": return L("error_card_already_made")
        case "no_student_login": return L("error_no_student_login")
        case "no_workshop_record": return L("error_no_workshop_record")
        case "server_error": return L("error_server_error")
        case "session_ended": return L("error_session_ended")
        case "student_has_login": return L("error_student_has_login", p["name"].text)
        case "student_login": return L("error_student_login")
        case "student_role_fixed": return L("error_student_role_fixed")
        case "unknown_call": return L("error_unknown_call")
        case "website_not_set_up": return L("error_website_not_set_up")
        case "website_url": return L("error_website_url")
        case "adjustment_not_found": return L("error_adjustment_not_found")
        case "face_registered": return L("error_face_registered", p["name"].text)
        case "member_id_taken": return L("error_member_id_taken", p["member_id"].text)
        case "no_face": return L("error_no_face")
        case "images_required": return L("error_images_required")
        case "too_many_images": return L("error_too_many_images", p["max"].int ?? 10)
        case "invalid_image": return L("error_invalid_image")
        case "image_too_large": return L("error_image_too_large", p["filename"].text, p["limit_mb"].int ?? 8)
        case "person_not_found": return L("error_person_not_found")
        case "sample_not_found": return L("error_sample_not_found")
        case "invalid_credentials": return L("error_invalid_credentials")
        case "too_many_attempts": return L("error_too_many_attempts")
        case "login_required": return L("error_login_required")
        case "role_mismatch": return L("error_role_mismatch")
        case "link_code_invalid": return L("error_link_code_invalid")
        case "link_code_not_found": return L("error_link_code_not_found")
        case "account_disabled": return L("error_account_disabled")
        case "not_a_student": return L("error_not_a_student")
        case "student_not_active": return L("error_student_not_active")
        case "phone_not_linked": return L("error_phone_not_linked")
        case "class_not_found": return L("error_class_not_found")
        case "class_times": return L("error_class_times")
        case "class_until_before_start": return L("error_class_until_before_start")
        case "class_not_that_day": return L("error_class_not_that_day")
        case "absence_day": return L("error_absence_day", p["days"].int ?? 90)
        case "absence_not_found": return L("error_absence_not_found")
        case "absence_past": return L("error_absence_past")
        case "announcement_not_found": return L("error_announcement_not_found")
        case "phone_not_found": return L("error_phone_not_found")
        case "mentors_only": return L("error_mentors_only")
        case "message_empty": return L("error_message_empty")
        case "message_too_long": return L("error_message_too_long", 1000)
        case "too_many_messages": return L("error_too_many_messages")
        default:
            return e.status >= 500 ? L("error_server", e.status) : e.detail
        }
    }
}
