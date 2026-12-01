import os
from uuid import uuid4

import pytest

# Defaults match the compose services so `docker compose exec backend pytest`
# works as-is; any variable already exported wins (e.g. a local dev database).
os.environ.setdefault("COMPOSE_PROJECT_NAME", "xuzhe-24-grace-join")
os.environ.setdefault("JWT_SECRET", "xuzhe-24-grace-join-local-demo-signing-secret-only")
os.environ.setdefault("REDIS_URL", "redis://redis:6379/0")
os.environ.setdefault("SEED_DEMO", "false")
os.environ.setdefault("DEMO_PASSWORD", "Xuzhe-lab-2026")
os.environ.setdefault("DB_DRIVER", "mysql+pymysql")
os.environ.setdefault("DB_NAME", "scenario")
os.environ.setdefault("DB_USER", "scenario")
os.environ.setdefault("DB_PASSWORD", "local-scenario-2026")

from fastapi.testclient import TestClient  # noqa: E402

from src.database import engine  # noqa: E402
from src.main import app  # noqa: E402
from src.models import metadata  # noqa: E402
from src.repositories.users import get_user  # noqa: E402
from src.repositories.seed import insert_if_missing  # noqa: E402
from src.models import users  # noqa: E402
from src.security.passwords import hash_password  # noqa: E402
from src.security.tokens import issue  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def schema():
    metadata.create_all(engine)
    with engine.begin() as connection:
        for role in ("operator", "viewer", "admin"):
            insert_if_missing(connection, users, {
                "email": f"{role}@test.local", "role": role,
                "password_hash": hash_password("Xuzhe-lab-2026"),
            }, "email")


@pytest.fixture()
def operator():
    return issue("operator@test.local")


def client():
    return TestClient(app)


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def book(client, token, sides=(1, 1), partition_count=8, build_rows=2):
    key = f"BOOK-{uuid4().hex[:8].upper()}"
    body = {
        "label": f"验收 {key}", "batch_key": key,
        "pages_declared": {"delivery": sides[0], "pickup": sides[1]},
        "partition_count": partition_count, "build_rows": build_rows,
    }
    response = client.post("/api/intakes", json=body, headers=auth(token))
    assert response.status_code == 201, response.text
    return response.json()["booking"]


def delivery(page_number, page_count, slips):
    return {"side": "delivery", "page_number": page_number, "page_count": page_count, "slips": slips}


def pickup(page_number, page_count, slips):
    return {"side": "pickup", "page_number": page_number, "page_count": page_count, "slips": slips}


def slip(side, number, tag="SET-WALL", units=2):
    identifier = f"DLV-{number}" if side == "delivery" else f"RET-{number}"
    row = {"hire_tag": tag, "units": units}
    row[f"{side}_id"] = identifier
    if side == "pickup":
        row["condition"] = "ok"
    return row


def test_booking_waits_then_schedules_exactly_once(operator):
    with client() as http:
        booking = book(http, operator, sides=(2, 1))
        assert booking["state"] == "waiting"
        response = http.post(
            f"/api/intakes/{booking['id']}/pages", headers=auth(operator),
            json=delivery(2, 2, [slip("delivery", 12)]),
        )
        assert response.status_code == 201
        assert response.json()["booking"]["state"] == "waiting"
        assert response.json()["booking"]["reasons"] == [
            "delivery:missing_pages", "pickup:missing_pages",
        ]
        response = http.post(
            f"/api/intakes/{booking['id']}/pages", headers=auth(operator),
            json=delivery(1, 2, [slip("delivery", 11)]),
        )
        assert response.json()["booking"]["state"] == "waiting"  # pickup missing
        body = response.json()
        assert body["booking"]["sides"]["delivery"]["pages_received"] == [1, 2]
        response = http.post(
            f"/api/intakes/{booking['id']}/pages", headers=auth(operator),
            json=pickup(1, 1, [slip("pickup", 21)]),
        )
        body = response.json()["booking"]
        assert body["state"] == "scheduled"
        assert body["run"]["status"] in ("queued", "running", "succeeded")
        assert body["sides"]["delivery"]["slip_count"] == 2

        # A later booking check on a complete batch does not queue a second run.
        again = http.post(f"/api/intakes/{booking['id']}/schedule", headers=auth(operator))
        assert again.status_code == 200
        assert again.json()["scheduled"] is False
        assert again.json()["booking"]["run"]["run_id"] == body["run"]["run_id"]

        # Resending the final page verbatim is not a duplicate receipt.
        replay = http.post(
            f"/api/intakes/{booking['id']}/pages", headers=auth(operator),
            json=pickup(1, 1, [slip("pickup", 21)]),
        )
        assert replay.status_code == 200
        assert replay.json()["duplicate"] is True
        assert replay.json()["booking"]["run"]["run_id"] == body["run"]["run_id"]


def test_page_content_change_is_returned(operator):
    with client() as http:
        booking = book(http, operator)
        first = delivery(1, 1, [slip("delivery", 11)])
        assert http.post(
            f"/api/intakes/{booking['id']}/pages", headers=auth(operator), json=first,
        ).status_code == 201
        changed = delivery(1, 1, [slip("delivery", 11, units=5)])
        response = http.post(
            f"/api/intakes/{booking['id']}/pages", headers=auth(operator), json=changed,
        )
        assert response.status_code == 409
        view = http.get(f"/api/intakes/{booking['id']}", headers=auth(operator)).json()
        assert view["sides"]["delivery"]["slip_count"] == 1
        assert view["state"] == "waiting"


def test_cross_page_duplicate_holds_the_booking(operator):
    with client() as http:
        booking = book(http, operator, sides=(2, 1))
        http.post(
            f"/api/intakes/{booking['id']}/pages", headers=auth(operator),
            json=delivery(1, 2, [slip("delivery", 11)]),
        )
        response = http.post(
            f"/api/intakes/{booking['id']}/pages", headers=auth(operator),
            json=delivery(2, 2, [slip("delivery", 11)]),
        )
        assert response.status_code == 201
        view = response.json()["booking"]
        assert view["state"] == "waiting"
        assert "delivery:duplicate_slip_ids" in view["reasons"]
        assert view["sides"]["delivery"]["duplicate_slip_ids"] == ["DLV-11"]

        # Even when the other side arrives, the duplicate keeps the batch waiting.
        http.post(
            f"/api/intakes/{booking['id']}/pages", headers=auth(operator),
            json=pickup(1, 1, [slip("pickup", 21)]),
        )
        view = http.get(f"/api/intakes/{booking['id']}", headers=auth(operator)).json()
        assert view["state"] == "waiting"
        assert view["run"] is None


def test_booking_is_idempotent_by_batch_key(operator):
    with client() as http:
        booking = book(http, operator, sides=(2, 2))
        repeat = book(http, operator, sides=(2, 2))
        key = booking["batch_key"]
        body = {
            "label": "再次预约", "batch_key": key,
            "pages_declared": {"delivery": 2, "pickup": 2},
            "partition_count": 8, "build_rows": 2,
        }
        response = http.post("/api/intakes", json=body, headers=auth(operator))
        assert response.status_code == 201
        assert response.json()["created"] is False
        assert response.json()["booking"]["id"] == booking["id"]
        assert repeat["id"] != booking["id"]

        conflicting = {**body, "pages_declared": {"delivery": 3, "pickup": 2}}
        rejected = http.post("/api/intakes", json=conflicting, headers=auth(operator))
        assert rejected.status_code == 409


def test_rebooking_a_complete_batch_does_not_queue_twice(operator):
    with client() as http:
        booking = book(http, operator)
        for body in (
            delivery(1, 1, [slip("delivery", 11)]),
            pickup(1, 1, [slip("pickup", 21)]),
        ):
            http.post(f"/api/intakes/{booking['id']}/pages", headers=auth(operator), json=body)
        key = booking["batch_key"]
        view = http.get(f"/api/intakes/{booking['id']}", headers=auth(operator)).json()
        assert view["state"] == "scheduled"
        first_run = view["run"]["run_id"]
        again = http.post("/api/intakes", headers=auth(operator), json={
            "label": "收齐再来", "batch_key": key,
            "pages_declared": {"delivery": 1, "pickup": 1},
            "partition_count": 8, "build_rows": 2,
        })
        assert again.status_code == 201
        assert again.json()["created"] is False
        assert again.json()["booking"]["run"]["run_id"] == first_run


def test_page_count_mismatch_and_out_of_range(operator):
    with client() as http:
        booking = book(http, operator, sides=(2, 1))
        wrong = http.post(
            f"/api/intakes/{booking['id']}/pages", headers=auth(operator),
            json=delivery(1, 3, [slip("delivery", 11)]),
        )
        assert wrong.status_code == 409
        out_of_range = http.post(
            f"/api/intakes/{booking['id']}/pages", headers=auth(operator),
            json=delivery(3, 2, [slip("delivery", 13)]),
        )
        assert out_of_range.status_code == 409


def test_missing_page_count_requires_matching_pages(operator):
    with client() as http:
        booking = book(http, operator)
        # While no count is declared, any page count is stored but not ready.
        response = http.post(
            f"/api/intakes/{booking['id']}/pages", headers=auth(operator),
            json=delivery(1, 1, [slip("delivery", 11)]),
        )
        assert response.status_code == 201
        view = response.json()["booking"]
        assert view["sides"]["delivery"]["issues"] == []
        assert view["state"] == "waiting"


def test_viewer_cannot_receive_pages(operator):
    with client() as http:
        booking = book(http, operator)
        viewer = issue("viewer@test.local")
        response = http.post(
            f"/api/intakes/{booking['id']}/pages", headers=auth(viewer),
            json=delivery(1, 1, [slip("delivery", 11)]),
        )
        assert response.status_code == 403
        assert http.get(f"/api/intakes/{booking['id']}", headers=auth(viewer)).status_code == 200


def test_scheduling_failure_keeps_pages_and_retry_recovers(operator, monkeypatch):
    with client() as http:
        booking = book(http, operator)
        from src.services import intakes as service

        calls = {"count": 0}
        real_record = service.record_schedule

        def flaky(connection, booking_id, label, payload, owner):
            calls["count"] += 1
            if calls["count"] == 1:
                from sqlalchemy.exc import OperationalError
                raise OperationalError("boom", None, None)
            return real_record(connection, booking_id, label, payload, owner)

        monkeypatch.setattr(service, "record_schedule", flaky)
        response = http.post(
            f"/api/intakes/{booking['id']}/pages", headers=auth(operator),
            json=delivery(1, 1, [slip("delivery", 11)]),
        )
        assert response.status_code == 201  # still one side missing, no attempt yet
        response = http.post(
            f"/api/intakes/{booking['id']}/pages", headers=auth(operator),
            json=pickup(1, 1, [slip("pickup", 21)]),
        )
        assert response.status_code == 201
        view = response.json()["booking"]
        assert view["state"] == "scheduling_failed"
        assert view["schedule_error"]
        assert view["sides"]["delivery"]["slip_count"] == 1
        assert view["sides"]["pickup"]["slip_count"] == 1
        assert view["run"] is None

        retried = http.post(f"/api/intakes/{booking['id']}/schedule", headers=auth(operator))
        assert retried.status_code == 200
        assert retried.json()["scheduled"] is True
        run_id = retried.json()["booking"]["run"]["run_id"]
        # Retrying again is the same single run.
        twice = http.post(f"/api/intakes/{booking['id']}/schedule", headers=auth(operator))
        assert twice.json()["scheduled"] is False
        assert twice.json()["booking"]["run"]["run_id"] == run_id


def test_unknown_booking(operator):
    with client() as http:
        assert http.get(f"/api/intakes/{uuid4()}", headers=auth(operator)).status_code == 404


def test_final_two_pages_submitted_together_queue_once(operator):
    import threading

    with client() as http:
        booking = book(http, operator, sides=(2, 1))
        http.post(
            f"/api/intakes/{booking['id']}/pages", headers=auth(operator),
            json=delivery(1, 2, [slip("delivery", 11)]),
        )
        barrier = threading.Barrier(2)
        results = []

        def send(body):
            with TestClient(app) as thread_client:
                barrier.wait()
                response = thread_client.post(
                    f"/api/intakes/{booking['id']}/pages",
                    headers=auth(operator), json=body,
                )
                results.append(response)

        threads = [
            threading.Thread(target=send, args=(delivery(2, 2, [slip("delivery", 12)]),)),
            threading.Thread(target=send, args=(pickup(1, 1, [slip("pickup", 21)]),)),
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert all(response.status_code == 201 for response in results)
        view = http.get(f"/api/intakes/{booking['id']}", headers=auth(operator)).json()
        assert view["state"] == "scheduled"
        # Exactly one run exists for the booking, regardless of arrival order.
        from sqlalchemy import select
        from src.database import engine
        from src.models import intake_runs
        with engine.connect() as connection:
            runs = connection.execute(
                select(intake_runs.c.run_id).where(intake_runs.c.booking_id == view["id"])
            ).all()
        assert len(runs) == 1
        assert view["run"]["run_id"] == runs[0][0]


def test_scheduled_intake_reaches_evidence_and_export(operator):
    with client() as http:
        booking = book(http, operator)
        for body in (
            delivery(1, 1, [slip("delivery", 11)]),
            pickup(1, 1, [slip("pickup", 21)]),
        ):
            assert http.post(
                f"/api/intakes/{booking['id']}/pages", headers=auth(operator), json=body,
            ).status_code == 201
        from src.services.execution import execute_next

        while execute_next():
            pass
        view = http.get(f"/api/intakes/{booking['id']}", headers=auth(operator)).json()
        assert view["run"]["status"] == "succeeded"
        assert view["run"]["evidence"]["reference"]["exact"] is True
        export = http.get(f"/api/runs/{view['run']['run_id']}/export", headers=auth(operator))
        assert export.status_code == 200
        assert export.json()["input_id"] == view["run"]["input_id"]
