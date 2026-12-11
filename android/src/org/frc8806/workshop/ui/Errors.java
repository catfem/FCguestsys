package org.frc8806.workshop.ui;

import android.content.Context;

import org.frc8806.workshop.R;
import org.frc8806.workshop.net.ApiException;
import org.frc8806.workshop.net.Http;

import java.net.SocketTimeoutException;

/** What went wrong, in the phone's language. */
public final class Errors {
    private Errors() {}

    public static String message(Context context, Throwable error) {
        if (error instanceof ApiException) return server(context, (ApiException) error);
        if (error instanceof Http.UntrustedServer) return context.getString(R.string.cert_changed);
        if (error instanceof SocketTimeoutException) return context.getString(R.string.error_timeout);
        if (error instanceof java.io.IOException) return context.getString(R.string.error_offline);
        return context.getString(R.string.error_unexpected);
    }

    private static String server(Context context, ApiException e) {
        switch (e.code) {
            case "forbidden": return context.getString(R.string.error_forbidden);
            case "view_only": return context.getString(R.string.error_view_only);
            case "admin_only": return context.getString(R.string.error_admin_only);
            case "signin_expired": return context.getString(R.string.error_signin_expired);
            case "password_change_required": return context.getString(R.string.error_password_change_required);
            case "placeholder_password_remote": return context.getString(R.string.error_placeholder_password_remote);
            case "kiosk_not_paired": return context.getString(R.string.error_kiosk_not_paired);
            case "cloudflare_ip": return context.getString(R.string.error_cloudflare_ip);
            case "tunnel_down": return context.getString(R.string.error_tunnel_down);
            case "quick_tunnel_gone": return context.getString(R.string.error_quick_tunnel_gone);
            case "quick_tunnel_off": return context.getString(R.string.error_quick_tunnel_off);
            case "cloudflare_blocked": return context.getString(R.string.error_cloudflare_blocked);
            case "update_unsupervised": return context.getString(R.string.error_update_unsupervised);
            case "update_blocked": return context.getString(R.string.error_update_blocked);
            case "update_none": return context.getString(R.string.error_update_none);
            case "update_pending": return context.getString(R.string.error_update_pending);
            case "username_taken": return context.getString(R.string.error_username_taken, e.params.optString("username"));
            case "invalid_username": return context.getString(R.string.error_invalid_username);
            case "last_admin": return context.getString(R.string.error_last_admin);
            case "own_account": return context.getString(R.string.error_own_account);
            case "wrong_password": return context.getString(R.string.error_wrong_password);
            case "same_password": return context.getString(R.string.error_same_password);
            case "weak_password": return context.getString(R.string.error_weak_password, e.params.optInt("min", 10));
            case "account_not_found": return context.getString(R.string.error_account_not_found);
            case "device_not_found": return context.getString(R.string.error_device_not_found);
            case "camera_not_found": return context.getString(R.string.error_camera_not_found);
            case "camera_needed": return context.getString(R.string.error_camera_needed);
            case "too_many_cameras": return context.getString(R.string.error_too_many_cameras, e.params.optInt("max", 4));
            case "export_not_found": return context.getString(R.string.error_export_not_found);
            case "capture_not_found": return context.getString(R.string.error_capture_not_found);
            case "access_photo_not_found": return context.getString(R.string.error_access_photo_not_found);
            case "access_event_not_found": return context.getString(R.string.error_access_event_not_found);
            case "not_a_kiosk_name": return context.getString(R.string.error_not_a_kiosk_name);
            case "card_id_taken": return context.getString(R.string.error_card_id_taken, e.params.optString("card_id"));
            case "invalid_input": return context.getString(R.string.error_invalid_input);
            case "no_member_card": return context.getString(R.string.error_no_member_card);
            case "card_invalid": return context.getString(R.string.error_card_invalid);
            case "card_photo_invalid": return context.getString(R.string.error_card_photo_invalid);
            case "card_kind_unknown": return context.getString(R.string.error_card_kind_unknown);
            case "card_already_made": return context.getString(R.string.error_card_already_made);
            case "no_student_login": return context.getString(R.string.error_no_student_login);
            case "no_workshop_record": return context.getString(R.string.error_no_workshop_record);
            case "server_error": return context.getString(R.string.error_server_error);
            case "session_ended": return context.getString(R.string.error_session_ended);
            case "student_has_login": return context.getString(R.string.error_student_has_login, e.params.optString("name"));
            case "student_login": return context.getString(R.string.error_student_login);
            case "student_role_fixed": return context.getString(R.string.error_student_role_fixed);
            case "unknown_call": return context.getString(R.string.error_unknown_call);
            case "website_not_set_up": return context.getString(R.string.error_website_not_set_up);
            case "website_url": return context.getString(R.string.error_website_url);
            case "adjustment_not_found": return context.getString(R.string.error_adjustment_not_found);
            case "face_registered": return context.getString(R.string.error_face_registered, e.params.optString("name"));
            case "member_id_taken": return context.getString(R.string.error_member_id_taken, e.params.optString("member_id"));
            case "no_face": return context.getString(R.string.error_no_face);
            case "images_required": return context.getString(R.string.error_images_required);
            case "too_many_images": return context.getString(R.string.error_too_many_images, e.params.optInt("max", 10));
            case "invalid_image": return context.getString(R.string.error_invalid_image);
            case "image_too_large":
                return context.getString(R.string.error_image_too_large, e.params.optString("filename"), e.params.optInt("limit_mb", 8));
            case "person_not_found": return context.getString(R.string.error_person_not_found);
            case "sample_not_found": return context.getString(R.string.error_sample_not_found);
            case "invalid_credentials": return context.getString(R.string.error_invalid_credentials);
            case "too_many_attempts": return context.getString(R.string.error_too_many_attempts);
            case "login_required": return context.getString(R.string.error_login_required);
            case "role_mismatch": return context.getString(R.string.error_role_mismatch);
            case "link_code_invalid": return context.getString(R.string.error_link_code_invalid);
            case "link_code_not_found": return context.getString(R.string.error_link_code_not_found);
            case "account_disabled": return context.getString(R.string.error_account_disabled);
            case "not_a_student": return context.getString(R.string.error_not_a_student);
            case "student_not_active": return context.getString(R.string.error_student_not_active);
            case "phone_not_linked": return context.getString(R.string.error_phone_not_linked);
            case "class_not_found": return context.getString(R.string.error_class_not_found);
            case "class_times": return context.getString(R.string.error_class_times);
            case "class_until_before_start": return context.getString(R.string.error_class_until_before_start);
            case "class_not_that_day": return context.getString(R.string.error_class_not_that_day);
            case "absence_day": return context.getString(R.string.error_absence_day, e.params.optInt("days", 90));
            case "absence_not_found": return context.getString(R.string.error_absence_not_found);
            case "absence_past": return context.getString(R.string.error_absence_past);
            case "announcement_not_found": return context.getString(R.string.error_announcement_not_found);
            case "phone_not_found": return context.getString(R.string.error_phone_not_found);
            case "mentors_only": return context.getString(R.string.error_mentors_only);
            case "message_empty": return context.getString(R.string.error_message_empty);
            case "message_too_long": return context.getString(R.string.error_message_too_long, 1000);
            case "too_many_messages": return context.getString(R.string.error_too_many_messages);
            default:
                return e.status >= 500 ? context.getString(R.string.error_server, e.status) : e.detail;
        }
    }
}
