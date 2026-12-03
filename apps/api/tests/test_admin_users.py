from tests.conftest import PASSWORD, register


def two_users(client):
    register(client)  # the admin (first account)
    client.post("/api/auth/logout")
    other = register(client, email="max@example.org", name="Max").json()["id"]
    client.post("/api/auth/logout")
    client.post("/api/auth/login", json={"email": "eva@example.org", "password": PASSWORD})
    return other


def test_list_block_unblock_and_the_blocked_user_cannot_sign_in(client):
    other = two_users(client)
    rows = client.get("/api/admin/users").json()
    assert [r["you"] for r in rows] == [True, False] and rows[1]["email"] == "max@example.org"
    assert client.post(f"/api/admin/users/{other}/block").json()["status"] == "disabled"
    client.post("/api/auth/logout")
    r = client.post("/api/auth/login", json={"email": "max@example.org", "password": PASSWORD})
    assert r.status_code == 403 and r.json()["error"]["code"] == "account_disabled"
    client.post("/api/auth/login", json={"email": "eva@example.org", "password": PASSWORD})
    assert client.post(f"/api/admin/users/{other}/unblock").json()["status"] == "active"


def test_new_password_and_delete(client):
    other = two_users(client)
    assert client.post(f"/api/admin/users/{other}/password", json={"password": "short"}).status_code == 422
    assert client.post(f"/api/admin/users/{other}/password", json={"password": "a-new-one-123"}).status_code == 204
    client.post("/api/auth/logout")
    ok = client.post("/api/auth/login", json={"email": "max@example.org", "password": "a-new-one-123"})
    assert ok.status_code == 200
    client.post("/api/auth/logout")
    client.post("/api/auth/login", json={"email": "eva@example.org", "password": PASSWORD})
    assert client.delete(f"/api/admin/users/{other}").status_code == 204
    assert len(client.get("/api/admin/users").json()) == 1


def test_the_admin_cannot_act_on_their_own_account_and_others_cannot_act_at_all(client):
    register(client)
    me = client.get("/api/me").json()["id"]
    r = client.post(f"/api/admin/users/{me}/block")
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_on_yourself"
    assert client.delete(f"/api/admin/users/{me}").status_code == 409
    client.post("/api/auth/logout")
    register(client, email="max@example.org", name="Max")
    assert client.get("/api/admin/users").status_code == 403
