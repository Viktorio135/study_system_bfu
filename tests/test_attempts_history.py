from __future__ import annotations

from datetime import datetime, timedelta

from fastapi.testclient import TestClient

from app.db.models import Attempt, AttemptStatus, Lab, Student


def _student(session, last_name: str, group_name: str) -> Student:
    student = Student(
        last_name=last_name,
        first_name="Иван",
        middle_name="Иванович",
        group_name=group_name,
    )
    session.add(student)
    session.commit()
    return student


def _lab(session, number: int, title: str) -> Lab:
    lab = Lab(number=number, title=title)
    session.add(lab)
    session.commit()
    return lab


def _attempt(
    session,
    student: Student,
    lab: Lab,
    number: int,
    grade: int | None,
    *,
    status: AttemptStatus = AttemptStatus.completed,
    needs_review: bool = False,
    hour: int = 0,
) -> Attempt:
    attempt = Attempt(
        student_id=student.id,
        lab_id=lab.id,
        attempt_number=number,
        status=status,
        final_grade=grade,
        needs_review=needs_review,
        datetime_start=datetime(2026, 1, 1) + timedelta(hours=hour),
        datetime_end=datetime(2026, 1, 1) + timedelta(hours=hour, minutes=30),
    )
    session.add(attempt)
    session.commit()
    return attempt


def _seed(session) -> dict:
    student_a = _student(session, "Иванов", "ИУ7-11Б")
    student_b = _student(session, "Петрова", "ИУ7-12Б")
    lab_1 = _lab(session, 1, "Алгоритмы")
    lab_2 = _lab(session, 2, "Базы данных")

    first = _attempt(session, student_a, lab_1, 1, 3, hour=1)
    second = _attempt(
        session,
        student_a,
        lab_1,
        2,
        5,
        needs_review=True,
        hour=2,
    )
    third = _attempt(session, student_b, lab_2, 1, 4, hour=3)
    fourth = _attempt(
        session,
        student_a,
        lab_2,
        1,
        None,
        status=AttemptStatus.in_progress,
        hour=4,
    )

    return {
        "student_a": student_a,
        "student_b": student_b,
        "lab_1": lab_1,
        "lab_2": lab_2,
        "first": first,
        "second": second,
        "third": third,
        "fourth": fourth,
    }


def test_attempts_filters_sorting_and_pagination(client: TestClient, session):
    data = _seed(session)

    all_attempts = client.get("/api/attempts").json()
    assert all_attempts["total"] == 4
    assert all_attempts["items"][0]["id"] == data["fourth"].id

    by_name = client.get("/api/attempts", params={"q": "петрова"}).json()
    assert by_name["total"] == 1
    assert by_name["items"][0]["id"] == data["third"].id

    by_group = client.get(
        "/api/attempts", params={"group": "ИУ7-11Б"}
    ).json()
    assert by_group["total"] == 3

    by_lab = client.get(
        "/api/attempts", params={"lab_id": data["lab_2"].id}
    ).json()
    assert by_lab["total"] == 2

    completed = client.get(
        "/api/attempts", params={"status": "completed"}
    ).json()
    assert completed["total"] == 3

    review = client.get(
        "/api/attempts", params={"needs_review": "true"}
    ).json()
    assert review["total"] == 1
    assert review["items"][0]["id"] == data["second"].id

    grade_desc = client.get(
        "/api/attempts", params={"sort": "grade_desc"}
    ).json()["items"]
    assert [item["final_grade"] for item in grade_desc] == [5, 4, 3, None]

    grade_asc = client.get(
        "/api/attempts", params={"sort": "grade_asc"}
    ).json()["items"]
    assert [item["final_grade"] for item in grade_asc] == [3, 4, 5, None]

    page = client.get("/api/attempts", params={"limit": 2}).json()
    assert len(page["items"]) == 2
    assert page["total"] == 4


def test_attempt_stats(client: TestClient, session):
    _seed(session)

    stats = client.get("/api/attempts/stats").json()
    assert stats["total_attempts"] == 4
    assert stats["completed"] == 3
    assert stats["needs_review"] == 1

    labs = {item["lab_number"]: item for item in stats["labs"]}
    assert labs[1]["attempts"] == 2
    assert labs[1]["completed"] == 2
    assert labs[1]["average_grade"] == 4.0

    assert labs[2]["attempts"] == 2
    assert labs[2]["completed"] == 1
    assert labs[2]["average_grade"] == 4.0


def test_grade_dynamics(client: TestClient, session):
    data = _seed(session)

    response = client.get(
        "/api/attempts/dynamics",
        params={
            "student_id": data["student_a"].id,
            "lab_id": data["lab_1"].id,
        },
    )
    assert response.status_code == 200
    points = response.json()["points"]
    assert [point["final_grade"] for point in points] == [3, 5]
    assert [point["attempt_number"] for point in points] == [1, 2]

    all_labs = client.get(
        "/api/attempts/dynamics",
        params={"student_id": data["student_a"].id},
    ).json()["points"]
    assert [point["final_grade"] for point in all_labs] == [3, 5]

    missing = client.get(
        "/api/attempts/dynamics", params={"student_id": 999}
    )
    assert missing.status_code == 404
