async def test_interest_options(client):
    options = (await client.get("/users/interests/options")).json()
    assert "Science" in options and "Space" in options


async def test_set_and_read_interests(client, user):
    assert (await client.get("/users/interests", headers=user)).json() == []
    r = await client.post(
        "/users/interests", json={"interests": ["Science", "Space", "Science", " "]}, headers=user
    )
    assert r.status_code == 200
    assert (await client.get("/users/interests", headers=user)).json() == ["Science", "Space"]
    # Replaces, not appends. Custom topics are allowed.
    await client.post("/users/interests", json={"interests": ["Board games"]}, headers=user)
    assert (await client.get("/users/interests", headers=user)).json() == ["Board games"]
