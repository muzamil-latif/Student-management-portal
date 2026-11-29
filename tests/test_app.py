import pytest

import app as app_module


@pytest.fixture()
def client(tmp_path):
    app_module.app.config["DATABASE"] = str(tmp_path / "nested" / "test.db")
    app_module.app.config["TESTING"] = True
    app_module.init_db()
    with app_module.app.test_client() as client:
        with client.session_transaction() as sess:
            sess["_csrf"] = "test-token"
        yield client


def add(client, **overrides):
    data = {
        "name": "Ada Lovelace",
        "email": "ada@example.com",
        "course": "Computer Science",
        "semester": "3",
        "_csrf": "test-token",
    }
    data.update(overrides)
    return client.post("/", data=data)


def test_healthz_ok(client):
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.get_json() == {"status": "ok"}


def test_database_folder_is_created_automatically(client):
    assert client.get("/").status_code == 200


def test_dashboard_starts_empty(client):
    page = client.get("/")
    assert page.status_code == 200
    assert b"Total Students" in page.data


def test_add_and_list_student(client):
    assert add(client).status_code == 302
    page = client.get("/students")
    assert b"Ada Lovelace" in page.data
    assert b"Computer Science" in page.data


@pytest.mark.parametrize(
    "overrides",
    [
        {"name": "   "},
        {"email": "not-an-email"},
        {"email": "missing@dot"},
        {"course": ""},
        {"semester": "x" * 21},
        {"name": "n" * 101},
    ],
)
def test_invalid_input_is_rejected(client, overrides):
    assert add(client, **overrides).status_code == 400


def test_duplicate_email_is_rejected_case_insensitively(client):
    assert add(client).status_code == 302
    response = add(client, email="ADA@example.com", name="Someone Else")
    assert response.status_code == 400
    assert b"already exists" in response.data


def test_post_without_csrf_token_is_rejected(client):
    assert add(client, _csrf="wrong").status_code == 400


def test_delete_requires_post(client):
    add(client)
    assert client.get("/delete/1").status_code == 405


def test_delete_student(client):
    add(client)
    response = client.post("/delete/1", data={"_csrf": "test-token"})
    assert response.status_code == 302
    assert b"Ada Lovelace" not in client.get("/students").data


def test_delete_unknown_student_returns_404(client):
    assert client.post("/delete/999", data={"_csrf": "test-token"}).status_code == 404


def test_delete_without_csrf_token_is_rejected(client):
    add(client)
    assert client.post("/delete/1", data={}).status_code == 400
    assert b"Ada Lovelace" in client.get("/students").data


def test_search_filters_students(client):
    add(client)
    add(client, name="Grace Hopper", email="grace@example.com", course="Mathematics")
    page = client.get("/students?q=math")
    assert b"Grace Hopper" in page.data
    assert b"Ada Lovelace" not in page.data


def test_html_is_escaped(client):
    add(client, name="<script>alert(1)</script>")
    assert b"<script>alert(1)</script>" not in client.get("/students").data
