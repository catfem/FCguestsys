"""Machine-readable codes the web UI uses to show messages in the visitor's language."""

from sqlalchemy import text

from app.database import create_db_engine, upgrade_schema
from tests.conftest import ADMIN, BLACK, RED, register, scan


def test_kiosk_config_exposes_default_language(client):
    assert client.get("/api/kiosk/config").json()["default_language"] == "auto"
    client.app.state.settings.default_language = "zh-Hant"
    assert client.get("/api/kiosk/config").json()["default_language"] == "zh-Hant"


def test_errors_carry_code_and_params(client):
    register(client, RED, full_name="林怡君")
    duplicate = register(client, RED, full_name="Someone else").json()
    assert duplicate["code"] == "face_registered"
    assert duplicate["params"] == {"name": "林怡君"}

    no_face = register(client, BLACK, full_name="Nobody").json()
    assert no_face["code"] == "no_face"

    files = {"image": ("x.png", b"not an image", "image/png")}
    assert client.post("/api/kiosk/scan", files=files).json()["code"] == "invalid_image"


def test_auth_errors_carry_codes(client):
    assert client.get("/api/admin/people").json()["code"] == "login_required"
    wrong = client.post("/api/auth/login", json={**ADMIN, "password": "nope"}).json()
    assert wrong["code"] == "invalid_credentials"
    for _ in range(5):
        client.post("/api/auth/login", json={**ADMIN, "password": "nope"})
    assert client.post("/api/auth/login", json=ADMIN).json()["code"] == "too_many_attempts"


def test_member_id_conflict_code(admin_client):
    person = register(admin_client, RED, member_id="EMP-1").json()["person"]
    other = register(admin_client, (0, 255, 0), member_id="EMP-2").json()["person"]
    body = admin_client.patch(
        f"/api/admin/people/{other['id']}", json={"member_id": "EMP-1"}
    ).json()
    assert body["code"] == "member_id_taken" and body["params"] == {"member_id": "EMP-1"}
    assert person["member_id"] == "EMP-1"


def test_refusals_store_a_reason_code(admin_client):
    person = register(admin_client, RED).json()["person"]
    admin_client.patch(f"/api/admin/people/{person['id']}", json={"status": "disabled"})
    scan(admin_client, RED)
    event = admin_client.get("/api/admin/events").json()["items"][0]
    assert event["granted"] is False and event["reason_code"] == "disabled"


def test_upgrade_schema_adds_new_columns_to_old_databases(tmp_path):
    engine = create_db_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with engine.begin() as conn:  # access_events as created by the first release
        conn.execute(
            text(
                "CREATE TABLE access_events (id INTEGER PRIMARY KEY, person_id INTEGER, "
                "person_name VARCHAR(120) NOT NULL, person_type VARCHAR(5) NOT NULL, "
                "direction VARCHAR(3) NOT NULL, granted BOOLEAN NOT NULL, reason VARCHAR(255), "
                "similarity FLOAT, source VARCHAR(20) NOT NULL, created_at DATETIME NOT NULL)"
            )
        )
        conn.execute(
            text(
                "INSERT INTO access_events (person_name, person_type, direction, granted, source, "
                "created_at) VALUES ('Old row', 'user', 'in', 1, 'kiosk', '2026-01-01 09:00:00')"
            )
        )

    assert upgrade_schema(engine) == [
        f"access_events.{column}"
        for column in (
            "reason_code",
            "camera",
            "runner_up_id",
            "runner_up_name",
            "runner_up_similarity",
            "mistaken_id",
            "mistaken_name",
            "corrected_by",
            "corrected_at",
        )
    ]
    assert upgrade_schema(engine) == []  # idempotent
    with engine.connect() as conn:
        old_row = text("SELECT person_name, reason_code, camera FROM access_events")
        assert conn.execute(old_row).one() == ("Old row", None, None)
