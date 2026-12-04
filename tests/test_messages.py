"""Students write to the mentors from their phone; mentors and admins answer."""

from __future__ import annotations

from app.models import Message
from tests.conftest import GREEN
from tests.test_accounts import _sign_in_new, second_client
from tests.test_phone_links import approved_student, code_of


def student_phone(admin_client, student) -> object:
    link = admin_client.post(f"/api/admin/people/{student['id']}/link-code").json()
    phone = second_client(admin_client)
    phone.post("/api/auth/link", json={"code": code_of(link), "device_name": "phone"})
    return phone


def test_a_student_and_the_mentors_talk(admin_client):
    student = approved_student(admin_client)
    phone = student_phone(admin_client, student)
    assert phone.get("/api/student/messages").json() == {"messages": []}
    assert admin_client.get("/api/admin/messages").json() == []
    assert admin_client.get("/api/auth/alerts").json()["messages"] is None

    sent = phone.post("/api/student/messages", json={"body": "  Can I come in on Sunday?  \n"})
    assert sent.status_code == 201
    assert sent.json()["body"] == "Can I come in on Sunday?" and sent.json()["from_student"]
    assert sent.json()["author_name"] == "林怡君" and sent.json()["read_at"] is None

    # The mentors' phones hear about it; the inbox shows it unread.
    alert = admin_client.get("/api/auth/alerts").json()["messages"]
    assert alert["unread"] == 1 and alert["full_name"] == "林怡君"
    assert alert["person_id"] == student["id"] and alert["body"] == "Can I come in on Sunday?"
    [conversation] = admin_client.get("/api/admin/messages").json()
    assert conversation["person"]["full_name"] == "林怡君"
    assert (conversation["unread"], conversation["messages"]) == (1, 1)

    # A mentor opens it (read) and answers.
    url = f"/api/admin/people/{student['id']}/messages"
    thread = admin_client.get(url).json()
    assert thread["has_phone"] is True and len(thread["messages"]) == 1
    assert admin_client.get("/api/admin/messages").json()[0]["unread"] == 0
    assert admin_client.get("/api/auth/alerts").json()["messages"] is None
    answer = admin_client.post(url, json={"body": "Yes, 10:00 to 16:00."}).json()
    assert answer["from_student"] is False and answer["author_name"] == "admin"

    # The student's phone sees the answer, unread until they open the conversation.
    me = phone.get("/api/student/me").json()
    assert me["unread_messages"] == 1 and me["latest_reply"]["body"] == "Yes, 10:00 to 16:00."
    messages = phone.get("/api/student/messages").json()["messages"]
    assert [m["from_student"] for m in messages] == [True, False]
    assert messages[0]["read_at"] is not None  # the mentors read it
    assert phone.get("/api/student/me").json()["unread_messages"] == 0


def test_messages_are_checked_and_limited(admin_client):
    student = approved_student(admin_client)
    phone = student_phone(admin_client, student)
    assert phone.post("/api/student/messages", json={"body": "   "}).json()["code"] == (
        "message_empty"
    )
    too_long = phone.post("/api/student/messages", json={"body": "x" * 1001})
    assert too_long.status_code == 422
    for i in range(10):
        assert phone.post("/api/student/messages", json={"body": f"#{i}"}).status_code == 201
    flood = phone.post("/api/student/messages", json={"body": "one more"})
    assert flood.status_code == 429 and flood.json()["code"] == "too_many_messages"
    # A phone that is not linked cannot write at all.
    stranger = second_client(admin_client).post("/api/student/messages", json={"body": "hi"})
    assert stranger.status_code == 401


def test_viewers_do_not_see_students_messages(admin_client):
    student = approved_student(admin_client)
    student_phone(admin_client, student).post("/api/student/messages", json={"body": "Hello"})
    _, viewer = _sign_in_new(admin_client, "watcher", "viewer")
    assert viewer.get("/api/admin/messages").json()["code"] == "mentors_only"
    url = f"/api/admin/people/{student['id']}/messages"
    assert viewer.get(url).status_code == 403
    assert viewer.get("/api/auth/alerts").json()["messages"] is None
    _, mentor = _sign_in_new(admin_client, "mentor1")
    assert mentor.post(url, json={"body": "Hi!"}).json()["author_name"] == "Mentor1"


def test_mentors_write_first_and_messages_go_with_the_student(admin_client):
    student = approved_student(admin_client, GREEN, "Kai")
    url = f"/api/admin/people/{student['id']}/messages"
    assert admin_client.get(url).json() == {
        "person": admin_client.get(url).json()["person"],
        "has_phone": False,  # no linked phone to see it yet
        "messages": [],
    }
    assert admin_client.post(url, json={"body": "Welcome to the team"}).status_code == 201
    guest = admin_client.post("/api/admin/people/9999/messages", json={"body": "x"})
    assert guest.status_code == 404

    admin_client.delete(f"/api/admin/people/{student['id']}")
    with admin_client.app.state.session_factory() as db:
        assert db.query(Message).count() == 0
    assert admin_client.get("/api/admin/messages").json() == []
