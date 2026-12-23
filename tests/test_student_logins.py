"""Students' own logins: for the team website and the app's student mode, never the admin panel."""

from __future__ import annotations

from app.services.phone_links import STUDENT_COOKIE
from tests.conftest import BLUE, GREEN, RED
from tests.test_accounts import login, make_account, second_client
from tests.test_phone_links import approved_student, code_of

NEW_PASSWORD = "my own password 1"


def give_login(admin_client, person) -> tuple[dict, str]:
    made = admin_client.post(f"/api/admin/people/{person['id']}/login")
    assert made.status_code == 201, made.text
    body = made.json()
    return body["account"], body["temporary_password"]


def test_an_admin_gives_a_student_a_login_named_after_them(admin_client):
    person = approved_student(admin_client, RED, name="Amy Lin")
    assert admin_client.get(f"/api/admin/people/{person['id']}/login").json()["username"] is None
    account, password = give_login(admin_client, person)
    assert account["username"] == "amy.lin" and account["role"] == "student"
    assert account["display_name"] == "Amy Lin" and account["must_change_password"]
    assert len(password) == 14
    shown = admin_client.get(f"/api/admin/people/{person['id']}/login").json()
    assert shown["username"] == "amy.lin" and shown["must_change_password"]

    # One login each.
    again = admin_client.post(f"/api/admin/people/{person['id']}/login")
    assert again.status_code == 409 and again.json()["code"] == "student_has_login"
    # A Chinese name has no letters for a username: the member ID instead.
    other = approved_student(admin_client, GREEN, name="林怡君")
    account, _ = give_login(admin_client, other)
    assert account["username"] == other["member_id"].lower()


def test_a_student_login_opens_student_mode_in_the_app_after_a_new_password(admin_client):
    person = approved_student(admin_client, RED, name="Amy Lin")
    _, temporary = give_login(admin_client, person)
    phone = second_client(admin_client)

    # The admin panel (no device name) refuses a student's login.
    refused = login(phone, "amy.lin", temporary)
    assert refused.status_code == 403 and refused.json()["code"] == "student_login"

    first = phone.post(
        "/api/auth/login",
        json={"username": "amy.lin", "password": temporary, "device_name": "Amy's phone"},
    ).json()
    assert first["role"] == "student" and first["must_change_password"]
    assert first["student"] is None and STUDENT_COOKIE not in phone.cookies

    changed = phone.post(
        "/api/auth/password",
        json={
            "current_password": temporary,
            "new_password": NEW_PASSWORD,
            "device_name": "Amy's phone",
        },
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["student"]["full_name"] == "Amy Lin"
    assert phone.get("/api/student/me").json()["id"] == person["id"]
    phones = admin_client.get(f"/api/admin/people/{person['id']}/phones").json()
    assert [p["name"] for p in phones] == ["Amy's phone"]

    # Never the admin panel, whatever it asks.
    assert phone.get("/api/admin/stats").status_code in (401, 403)

    # Next time, straight into student mode.
    again = second_client(admin_client)
    body = again.post(
        "/api/auth/login",
        json={"username": "AMY.LIN", "password": NEW_PASSWORD, "device_name": "Tablet"},
    ).json()
    assert body["student"]["id"] == person["id"] and not body["must_change_password"]
    assert again.get("/api/student/home").status_code == 200
    assert again.get("/api/admin/people").status_code in (401, 403)


def test_a_student_session_never_passes_as_an_account(admin_client):
    person = approved_student(admin_client, RED, name="Amy Lin")
    _, temporary = give_login(admin_client, person)
    phone = second_client(admin_client)
    phone.post(
        "/api/auth/login",
        json={"username": "amy.lin", "password": temporary, "device_name": "Phone"},
    )
    # Signed in (to change the temporary password), but not as anyone the admin panel serves.
    assert phone.get("/api/auth/session").json()["role"] == "student"
    for path in ("/api/admin/stats", "/api/auth/alerts", "/api/admin/accounts"):
        response = phone.get(path)
        assert response.status_code == 403 and response.json()["code"] == "student_login", path
    assert phone.post("/api/auth/link-code").json()["code"] == "student_login"


def test_a_turned_off_student_cannot_sign_in(admin_client):
    person = approved_student(admin_client, RED, name="Amy Lin")
    _, temporary = give_login(admin_client, person)
    admin_client.patch(f"/api/admin/people/{person['id']}", json={"status": "disabled"})
    phone = second_client(admin_client)
    refused = phone.post(
        "/api/auth/login",
        json={"username": "amy.lin", "password": temporary, "device_name": "Phone"},
    )
    assert refused.status_code == 403 and refused.json()["code"] == "student_not_active"


def test_only_active_students_get_a_student_login(admin_client):
    mentor = approved_student(admin_client, RED, name="Coach Wu")
    admin_client.patch(f"/api/admin/people/{mentor['id']}", json={"role": "mentor"})
    refused = admin_client.post(f"/api/admin/people/{mentor['id']}/login")
    assert refused.status_code == 422 and refused.json()["code"] == "not_a_student"

    # A login stays a student's login, of the same student.
    person = approved_student(admin_client, GREEN, name="Amy Lin")
    account, _ = give_login(admin_client, person)
    changed = admin_client.patch(f"/api/admin/accounts/{account['id']}", json={"role": "admin"})
    assert changed.status_code == 422 and changed.json()["code"] == "student_role_fixed"
    moved = admin_client.patch(
        f"/api/admin/accounts/{account['id']}", json={"person_id": mentor["id"]}
    )
    assert moved.json()["code"] == "student_role_fixed"
    renamed = admin_client.patch(f"/api/admin/accounts/{account['id']}", json={"username": "amy"})
    assert renamed.status_code == 200 and renamed.json()["username"] == "amy"


def test_logins_for_every_student_at_once(admin_client):
    first = approved_student(admin_client, RED, name="Amy Lin")
    approved_student(admin_client, GREEN, name="Bo Chen")
    give_login(admin_client, first)
    made = admin_client.post("/api/admin/accounts/students")
    assert made.status_code == 201
    assert [(m["full_name"], m["username"]) for m in made.json()] == [("Bo Chen", "bo.chen")]
    assert made.json()[0]["temporary_password"]
    assert admin_client.post("/api/admin/accounts/students").json() == []


def test_a_linked_phone_makes_its_own_login_and_changes_it(admin_client):
    person = approved_student(admin_client, BLUE, name="Amy Lin")
    code = admin_client.post(f"/api/admin/people/{person['id']}/link-code").json()["payload"]
    phone = second_client(admin_client)
    token = code.split("t=")[1].split("&")[0]
    assert phone.post("/api/auth/link", json={"code": token}).json()["mode"] == "student"

    assert phone.get("/api/student/login").json() == {
        "username": None,
        "must_change_password": False,
    }
    made = phone.post("/api/student/login", json={"username": "amy", "password": NEW_PASSWORD})
    assert made.status_code == 201 and made.json()["username"] == "amy"
    # Their own choice: no temporary password to change.
    assert not made.json()["must_change_password"]
    taken = phone.post("/api/student/login", json={"username": "amy2", "password": NEW_PASSWORD})
    assert taken.json()["code"] == "student_has_login"

    wrong = phone.patch(
        "/api/student/login", json={"current_password": "nope", "username": "amy.l"}
    )
    assert wrong.json()["code"] == "wrong_password"
    changed = phone.patch(
        "/api/student/login",
        json={
            "current_password": NEW_PASSWORD,
            "username": "amy.l",
            "new_password": "another password 2",
        },
    )
    assert changed.status_code == 200 and changed.json()["username"] == "amy.l"
    other = second_client(admin_client)
    signed = other.post(
        "/api/auth/login",
        json={"username": "amy.l", "password": "another password 2", "device_name": "Laptop"},
    )
    assert signed.json()["student"]["id"] == person["id"]


def test_usernames_can_be_chosen_by_their_owner(admin_client):
    _, password = make_account(admin_client, "coach", "mentor")
    mentor = second_client(admin_client)
    login(mentor, "coach", password)
    mentor.post(
        "/api/auth/password", json={"current_password": password, "new_password": NEW_PASSWORD}
    )
    wrong = mentor.post("/api/auth/username", json={"username": "coach.wu", "password": "x"})
    assert wrong.json()["code"] == "wrong_password"
    taken = mentor.post("/api/auth/username", json={"username": "admin", "password": NEW_PASSWORD})
    assert taken.status_code == 409 and taken.json()["code"] == "username_taken"
    bad = mentor.post("/api/auth/username", json={"username": "Coach Wu", "password": NEW_PASSWORD})
    assert bad.json()["code"] == "invalid_username"
    done = mentor.post(
        "/api/auth/username", json={"username": "Coach.Wu", "password": NEW_PASSWORD}
    )
    assert done.status_code == 200 and done.json()["username"] == "coach.wu"
    assert mentor.get("/api/admin/stats").status_code == 200  # still signed in
    assert login(second_client(admin_client), "coach.wu", NEW_PASSWORD).status_code == 200


def test_deleting_a_student_deletes_their_login(admin_client):
    person = approved_student(admin_client, RED, name="Amy Lin")
    account, _ = give_login(admin_client, person)
    assert admin_client.delete(f"/api/admin/people/{person['id']}").status_code == 204
    accounts = admin_client.get("/api/admin/accounts").json()
    assert account["id"] not in [a["id"] for a in accounts]


def test_a_new_password_signs_out_phones_that_used_the_old_one(admin_client):
    person = approved_student(admin_client, RED, name="Amy Lin")
    account, temporary = give_login(admin_client, person)
    first = second_client(admin_client)
    first.post(
        "/api/auth/login",
        json={"username": "amy.lin", "password": temporary, "device_name": "Old phone"},
    )
    first.post(
        "/api/auth/password",
        json={"current_password": temporary, "new_password": NEW_PASSWORD, "device_name": "Old"},
    )
    assert first.get("/api/student/me").status_code == 200
    # A phone a mentor linked with a QR code is not signed in with the password.
    code = admin_client.post(f"/api/admin/people/{person['id']}/link-code").json()
    linked = second_client(admin_client)
    linked.post("/api/auth/link", json={"code": code_of(code), "device_name": "Linked"})
    assert linked.get("/api/student/me").status_code == 200

    # Another phone changes the password: the old phone is out, the linked one stays.
    second = second_client(admin_client)
    second.post(
        "/api/auth/login",
        json={"username": "amy.lin", "password": NEW_PASSWORD, "device_name": "New phone"},
    )
    changed = second.patch(
        "/api/student/login",
        json={"current_password": NEW_PASSWORD, "new_password": "another password 2"},
    )
    assert changed.status_code == 200, changed.text
    assert first.get("/api/student/me").status_code == 401
    assert second.get("/api/student/me").status_code == 200
    assert linked.get("/api/student/me").status_code == 200

    # A mentor resets the password: phones signed in with it are out too.
    reset = admin_client.post(f"/api/admin/accounts/{account['id']}/reset-password")
    assert reset.status_code == 200
    assert second.get("/api/student/me").status_code == 401
    assert linked.get("/api/student/me").status_code == 200


def test_only_temporary_passwords_for_the_admin_panel_raise_its_warning(admin_client):
    def warned() -> bool:
        return admin_client.get("/api/admin/system").json()["default_admin_password"]

    give_login(admin_client, approved_student(admin_client, RED, name="Amy Lin"))
    assert not warned()  # a student's login can't open the panel
    make_account(admin_client, "coach", "mentor")
    assert warned()
