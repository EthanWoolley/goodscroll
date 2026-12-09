from conftest import create_project, signup


async def test_save_list_unsave(client, user):
    body = {
        "item_type": "wikipedia",
        "ref_id": "abc",
        "title": "Entropy",
        "body": "A measure of disorder.",
        "url": "https://en.wikipedia.org/wiki/Entropy",
    }
    first = await client.post("/saved", json=body, headers=user)
    assert first.status_code == 201
    # Saving the same thing twice is a no-op that returns the same row.
    second = await client.post("/saved", json=body, headers=user)
    assert second.json()["id"] == first.json()["id"]

    items = (await client.get("/saved", headers=user)).json()
    assert len(items) == 1
    assert items[0]["title"] == "Entropy"
    assert items[0]["url"].endswith("/Entropy")

    bob = await signup(client, "bob@example.com")
    assert (await client.get("/saved", headers=bob)).json() == []
    assert (await client.delete(f"/saved/{items[0]['id']}", headers=bob)).status_code == 404

    assert (await client.delete(f"/saved/{items[0]['id']}", headers=user)).status_code == 200
    assert (await client.get("/saved", headers=user)).json() == []
    assert (await client.delete("/saved/not-a-uuid", headers=user)).status_code == 404


async def test_saved_rejects_unsafe_links(client, user):
    r = await client.post(
        "/saved",
        json={"item_type": "rss", "ref_id": "x", "title": "t", "url": "javascript:alert(1)"},
        headers=user,
    )
    assert r.status_code == 422
    r = await client.post(
        "/saved", json={"item_type": "nope", "ref_id": "x", "title": "t"}, headers=user
    )
    assert r.status_code == 422


async def test_saved_question_survives_project_deletion(client, user):
    project = await create_project(client, user)
    card = (await client.get(f"/projects/{project['id']}/cards", headers=user)).json()[0]
    await client.post(
        "/saved",
        json={
            "item_type": "question",
            "ref_id": card["id"],
            "title": card["question"],
            "project_id": project["id"],
            "project_title": project["title"],
        },
        headers=user,
    )
    await client.delete(f"/projects/{project['id']}", headers=user)
    items = (await client.get("/saved", headers=user)).json()
    assert [i["title"] for i in items] == [card["question"]]
