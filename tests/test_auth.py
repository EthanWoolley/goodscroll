from conftest import signup


async def test_signup_login_me_logout(client):
    resp = await client.post(
        "/auth/signup", json={"email": "  Ada@Example.com ", "password": "correct horse"}
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["user"]["email"] == "ada@example.com"
    assert body["user"]["ai_consent"] is False
    assert body["user"]["onboarded"] is False
    token = body["token"]

    me = await client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["email"] == "ada@example.com"

    login = await client.post(
        "/auth/login", json={"email": "ADA@example.com", "password": "correct horse"}
    )
    assert login.status_code == 200
    second = login.json()["token"]
    assert second != token

    out = await client.post("/auth/logout", headers={"Authorization": f"Bearer {token}"})
    assert out.status_code == 200
    gone = await client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert gone.status_code == 401
    assert gone.json()["code"] == "unauthorised"
    # The other device is still signed in.
    still = await client.get("/auth/me", headers={"Authorization": f"Bearer {second}"})
    assert still.status_code == 200


async def test_signup_validation(client):
    bad_email = await client.post("/auth/signup", json={"email": "nope", "password": "longenough"})
    assert bad_email.status_code == 400
    assert bad_email.json()["code"] == "invalid_email"

    short = await client.post("/auth/signup", json={"email": "a@b.co", "password": "short"})
    assert short.status_code == 400
    assert short.json()["code"] == "weak_password"
    assert "8 characters" in short.json()["message"]

    await signup(client, "dup@example.com")
    dup = await client.post(
        "/auth/signup", json={"email": "DUP@example.com", "password": "longenough"}
    )
    assert dup.status_code == 409
    assert dup.json()["code"] == "email_taken"


async def test_wrong_password_and_unknown_email_look_the_same(client):
    await signup(client, "ada@example.com")
    wrong = await client.post("/auth/login", json={"email": "ada@example.com", "password": "x" * 9})
    unknown = await client.post(
        "/auth/login", json={"email": "who@example.com", "password": "x" * 9}
    )
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


async def test_requests_without_valid_token_are_rejected(client):
    for path in ("/auth/me", "/projects", "/feed", "/saved", "/rss/feeds", "/users/interests"):
        resp = await client.get(path)
        assert resp.status_code == 401, path
        bad = await client.get(path, headers={"Authorization": "Bearer not-a-token"})
        assert bad.status_code == 401, path


async def test_login_is_rate_limited(client):
    await signup(client, "ada@example.com")
    for _ in range(10):
        await client.post("/auth/login", json={"email": "ada@example.com", "password": "wrong!!!"})
    blocked = await client.post(
        "/auth/login", json={"email": "ada@example.com", "password": "correct horse"}
    )
    assert blocked.status_code == 429
    assert blocked.json()["code"] == "rate_limited"
    assert "Retry-After" in blocked.headers


async def test_consent_and_onboarding_flags(client):
    headers = await signup(client, consent=False)
    r = await client.patch(
        "/auth/me", json={"ai_consent": True, "onboarded": True}, headers=headers
    )
    assert r.json()["ai_consent"] is True
    assert r.json()["onboarded"] is True
    r = await client.patch("/auth/me", json={"ai_consent": False}, headers=headers)
    assert r.json()["ai_consent"] is False
    assert r.json()["onboarded"] is True


async def test_change_password_signs_out_other_devices(client):
    headers = await signup(client, "ada@example.com", "first password")
    other = (
        await client.post(
            "/auth/login", json={"email": "ada@example.com", "password": "first password"}
        )
    ).json()["token"]

    wrong = await client.post(
        "/auth/change-password",
        json={"current_password": "nope nope", "new_password": "second password"},
        headers=headers,
    )
    assert wrong.status_code == 401

    ok = await client.post(
        "/auth/change-password",
        json={"current_password": "first password", "new_password": "second password"},
        headers=headers,
    )
    assert ok.status_code == 200
    assert (await client.get("/auth/me", headers=headers)).status_code == 200
    assert (
        await client.get("/auth/me", headers={"Authorization": f"Bearer {other}"})
    ).status_code == 401
    login = await client.post(
        "/auth/login", json={"email": "ada@example.com", "password": "second password"}
    )
    assert login.status_code == 200


async def test_password_reset_flow(client, outbox):
    headers = await signup(client, "ada@example.com", "old password")

    # Unknown emails get the same reply and no email.
    r = await client.post("/auth/password-reset/request", json={"email": "who@example.com"})
    assert r.status_code == 200 and outbox == []

    r = await client.post("/auth/password-reset/request", json={"email": "Ada@example.com"})
    assert r.status_code == 200
    assert len(outbox) == 1
    code = next(w for w in outbox[0].get_content().split() if w.rstrip(".").isdigit()).rstrip(".")
    assert len(code) == 6

    wrong = await client.post(
        "/auth/password-reset/confirm",
        json={
            "email": "ada@example.com",
            "code": "000000" if code != "000000" else "111111",
            "new_password": "new password",
        },
    )
    assert wrong.status_code == 400
    assert wrong.json()["code"] == "invalid_code"

    ok = await client.post(
        "/auth/password-reset/confirm",
        json={"email": "ada@example.com", "code": code, "new_password": "new password"},
    )
    assert ok.status_code == 200
    assert ok.json()["token"]
    # Old sessions are gone, the code can't be reused, the new password works.
    assert (await client.get("/auth/me", headers=headers)).status_code == 401
    again = await client.post(
        "/auth/password-reset/confirm",
        json={"email": "ada@example.com", "code": code, "new_password": "another one"},
    )
    assert again.status_code == 400
    login = await client.post(
        "/auth/login", json={"email": "ada@example.com", "password": "new password"}
    )
    assert login.status_code == 200


async def test_reset_code_locks_after_too_many_guesses(client, outbox):
    await signup(client, "ada@example.com")
    await client.post("/auth/password-reset/request", json={"email": "ada@example.com"})
    code = next(w for w in outbox[0].get_content().split() if w.rstrip(".").isdigit()).rstrip(".")
    wrong = "123456" if code != "123456" else "654321"
    for _ in range(5):
        await client.post(
            "/auth/password-reset/confirm",
            json={"email": "ada@example.com", "code": wrong, "new_password": "new password"},
        )
    locked = await client.post(
        "/auth/password-reset/confirm",
        json={"email": "ada@example.com", "code": code, "new_password": "new password"},
    )
    assert locked.status_code in (400, 429)


async def test_delete_account_removes_everything(client, web):
    from conftest import create_project

    headers = await signup(client, "ada@example.com", "my password")
    project = await create_project(client, headers)
    await client.post("/users/interests", json={"interests": ["Science"]}, headers=headers)

    wrong = await client.request(
        "DELETE", "/auth/me", json={"password": "not mine"}, headers=headers
    )
    assert wrong.status_code == 401

    ok = await client.request(
        "DELETE", "/auth/me", json={"password": "my password"}, headers=headers
    )
    assert ok.status_code == 200
    assert (await client.get("/auth/me", headers=headers)).status_code == 401

    # The email is free again and the new account sees none of the old data.
    fresh = await signup(client, "ada@example.com")
    assert (await client.get("/projects", headers=fresh)).json() == []
    assert (await client.get(f"/projects/{project['id']}", headers=fresh)).status_code == 404
    assert (await client.get("/users/interests", headers=fresh)).json() == []


async def test_check_key(client, user):
    ok = await client.post("/auth/check-key", headers=user)
    assert ok.status_code == 200
    bad = await client.post("/auth/check-key", headers={**user, "X-Anthropic-Key": "bad-key"})
    assert bad.status_code == 400
    assert bad.json()["code"] == "anthropic_key_invalid"
    missing = await client.post("/auth/check-key", headers={"Authorization": user["Authorization"]})
    assert missing.status_code == 400
    assert missing.json()["code"] == "anthropic_key_missing"
