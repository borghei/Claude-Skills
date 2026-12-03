"""Tests for the sample Users API that assert on every response body (sound input for coverage_analyzer.py)."""
import httpx

BASE_URL = "http://localhost:8000"
AUTH = {"Authorization": "Bearer test-token"}


def test_list_users_returns_users():
    response = httpx.get(f"{BASE_URL}/users")
    assert response.status_code == 200
    assert response.json()[0]["email"]


def test_get_user_by_id():
    response = httpx.get(f"{BASE_URL}/users/1")
    assert response.status_code == 200
    assert response.json()["id"] == 1


def test_create_user_returns_created_record():
    response = httpx.post(f"{BASE_URL}/users", json={"email": "new@example.com"}, headers=AUTH)
    assert response.status_code == 201
    assert response.json()["email"] == "new@example.com"


def test_delete_user_leaves_no_body():
    response = httpx.delete(f"{BASE_URL}/users/1", headers=AUTH)
    assert response.status_code == 204
    assert response.headers["content-length"] == "0"
