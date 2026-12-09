async def test_health(client):
    r = await client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"ok": True}


async def test_privacy_and_terms_pages(client):
    for path in ("/privacy", "/terms"):
        r = await client.get(path)
        assert r.status_code == 200, path
        assert r.headers["content-type"].startswith("text/html")
        assert "{{" not in r.text
        assert "<h1>" in r.text
    privacy = (await client.get("/privacy")).text
    assert "Anthropic" in privacy
    assert "delete" in privacy.lower()


async def test_unknown_route_has_json_error(client):
    r = await client.get("/nope")
    assert r.status_code == 404
    assert r.json()["code"] == "not_found"
