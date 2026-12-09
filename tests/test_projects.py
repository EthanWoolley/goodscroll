from conftest import API_KEY, answer_all, create_project, signup

from backend.events import broker


async def test_create_project_generates_first_round(client, user, ai):
    project = await create_project(client, user, end_goal="A live site", deadline="2027-01-31")
    # The response comes back before generation, in status "generating"...
    assert project["status"] == "generating"
    assert project["end_goal"] == "A live site"
    # ...and the background job has finished by the time we look again.
    fresh = (await client.get(f"/projects/{project['id']}", headers=user)).json()
    assert fresh["status"] == "active"
    assert fresh["pending_cards"] == 4
    cards = (await client.get(f"/projects/{project['id']}/cards", headers=user)).json()
    assert [c["round"] for c in cards] == [1, 1, 1, 1]
    assert {c["type"] for c in cards} == {"multiple_choice", "open_ended"}
    mc = next(c for c in cards if c["type"] == "multiple_choice")
    assert len(mc["options"]) >= 2
    assert ai.calls[:2] == ["questions", "keywords"]


async def test_create_requires_key_and_consent(client):
    headers = await signup(client, consent=False)
    no_consent = await client.post(
        "/projects",
        json={"title": "T", "description": "D", "project_type": "creating"},
        headers=headers,
    )
    assert no_consent.status_code == 403
    assert no_consent.json()["code"] == "ai_consent_required"

    await client.patch("/auth/me", json={"ai_consent": True}, headers=headers)
    no_key = await client.post(
        "/projects",
        json={"title": "T", "description": "D", "project_type": "creating"},
        headers={"Authorization": headers["Authorization"]},
    )
    assert no_key.status_code == 400
    assert no_key.json()["code"] == "anthropic_key_missing"
    assert "Settings" in no_key.json()["message"]


async def test_create_validates_input(client, user):
    blank = await client.post(
        "/projects",
        json={"title": "  ", "description": "D", "project_type": "creating"},
        headers=user,
    )
    assert blank.status_code == 422
    assert blank.json()["code"] == "invalid"
    wrong_type = await client.post(
        "/projects",
        json={"title": "T", "description": "D", "project_type": "other"},
        headers=user,
    )
    assert wrong_type.status_code == 422


async def test_users_cannot_see_each_others_projects(client):
    ada = await signup(client, "ada@example.com")
    bob = await signup(client, "bob@example.com")
    project = await create_project(client, ada)
    pid = project["id"]

    assert [p["id"] for p in (await client.get("/projects", headers=ada)).json()] == [pid]
    assert (await client.get("/projects", headers=bob)).json() == []
    for method, path, body in [
        ("GET", f"/projects/{pid}", None),
        ("GET", f"/projects/{pid}/cards", None),
        ("GET", f"/projects/{pid}/context", None),
        ("GET", f"/projects/{pid}/document", None),
        ("PATCH", f"/projects/{pid}", {"title": "Mine now"}),
        ("POST", f"/projects/{pid}/notes", {"text": "hello"}),
        ("POST", f"/projects/{pid}/more-questions", None),
        ("PUT", f"/projects/{pid}/context", {"context": "x"}),
        ("DELETE", f"/projects/{pid}", None),
    ]:
        resp = await client.request(method, path, json=body, headers=bob)
        assert resp.status_code == 404, (method, path, resp.text)

    card = (await client.get(f"/projects/{pid}/cards", headers=ada)).json()[0]
    steal = await client.post(
        f"/projects/{pid}/answers",
        json={"answers": [{"card_id": card["id"], "answer": "x"}]},
        headers=bob,
    )
    assert steal.status_code == 404
    assert (await client.get(f"/projects/{pid}", headers=ada)).json()["title"] == "Portfolio site"


async def test_answer_card_from_another_project_is_rejected(client, user):
    a = await create_project(client, user)
    b = await create_project(client, user, title="Other")
    card_b = (await client.get(f"/projects/{b['id']}/cards", headers=user)).json()[0]
    resp = await client.post(
        f"/projects/{a['id']}/answers",
        json={"answers": [{"card_id": card_b["id"], "answer": "x"}]},
        headers=user,
    )
    assert resp.status_code == 404


async def test_full_loop_to_completion_and_document(client, user, ai):
    project = await create_project(client, user)
    pid = project["id"]

    # Answering part of a round doesn't trigger anything.
    cards = (await client.get(f"/projects/{pid}/cards", headers=user)).json()
    partial = await client.post(
        f"/projects/{pid}/answers",
        json={"answers": [{"card_id": cards[0]["id"], "answer": "First"}]},
        headers=user,
    )
    assert partial.json() == {"status": "active", "remaining": 3}
    assert "evaluation" not in ai.calls

    # Answering the rest triggers round 2 in the background.
    result = await answer_all(client, user, pid)
    assert result["remaining"] == 0
    after = (await client.get(f"/projects/{pid}", headers=user)).json()
    assert after["status"] == "active"
    round2 = (await client.get(f"/projects/{pid}/cards", headers=user)).json()
    assert len(round2) == 3 and all(c["round"] == 2 for c in round2)

    # 7 answers is enough for the fake agent: the project completes.
    await answer_all(client, user, pid)
    done = (await client.get(f"/projects/{pid}", headers=user)).json()
    assert done["status"] == "complete"
    assert done["answered_cards"] == 7

    feed = (await client.get("/feed", headers=user)).json()
    assert feed[0]["source"] == "completion"
    assert feed[0]["project_id"] == pid

    state = (await client.post(f"/projects/{pid}/document", headers=user)).json()
    assert state["generating"] is True
    state = (await client.get(f"/projects/{pid}/document", headers=user)).json()
    assert state["generating"] is False
    assert state["error"] is None
    assert state["document"]["title"] == "Portfolio site: brief"
    assert "Q: Question 1 about Portfolio site" in state["document"]["content"]
    assert (await client.get(f"/projects/{pid}", headers=user)).json()["has_document"] is True

    # Once a document exists the completion card leaves the feed.
    feed = (await client.get("/feed", headers=user)).json()
    assert all(item["source"] != "completion" for item in feed)


async def test_dismiss_completion_card(client, user):
    project = await create_project(client, user)
    await answer_all(client, user, project["id"])
    await answer_all(client, user, project["id"])
    feed = (await client.get("/feed", headers=user)).json()
    assert feed[0]["source"] == "completion"
    await client.post(f"/projects/{project['id']}/completion/dismiss", headers=user)
    feed = (await client.get("/feed", headers=user)).json()
    assert all(item["source"] != "completion" for item in feed)


async def test_document_needs_some_answers(client, user):
    project = await create_project(client, user)
    resp = await client.post(f"/projects/{project['id']}/document", headers=user)
    assert resp.status_code == 400
    assert resp.json()["code"] == "not_enough_context"


async def test_document_failure_is_reported(client, user, ai):
    project = await create_project(client, user)
    await answer_all(client, user, project["id"])
    ai.fail_on.add("document")
    await client.post(f"/projects/{project['id']}/document", headers=user)
    state = (await client.get(f"/projects/{project['id']}/document", headers=user)).json()
    assert state["document"] is None
    assert state["generating"] is False
    assert state["error"] == "The fake AI was told to fail."


async def test_skipping_whole_round_does_not_generate(client, user, ai):
    project = await create_project(client, user)
    pid = project["id"]
    cards = (await client.get(f"/projects/{pid}/cards", headers=user)).json()
    for c in cards:
        r = await client.patch(f"/projects/{pid}/cards/{c['id']}/skip", headers=user)
        assert r.status_code == 200
    assert "evaluation" not in ai.calls
    # Skipped cards come back, first.
    again = (await client.get(f"/projects/{pid}/cards", headers=user)).json()
    assert [c["status"] for c in again] == ["skipped"] * 4


async def test_skip_then_answer_rest_advances(client, user, ai):
    project = await create_project(client, user)
    pid = project["id"]
    cards = (await client.get(f"/projects/{pid}/cards", headers=user)).json()
    await client.patch(f"/projects/{pid}/cards/{cards[0]['id']}/skip", headers=user)
    rest = [{"card_id": c["id"], "answer": "yes"} for c in cards[1:]]
    await client.post(f"/projects/{pid}/answers", json={"answers": rest}, headers=user)
    assert "evaluation" in ai.calls
    pending = (await client.get(f"/projects/{pid}/cards", headers=user)).json()
    # The skipped card leads, then round 2.
    assert pending[0]["id"] == cards[0]["id"]
    assert [c["round"] for c in pending[1:]] == [2, 2, 2]


async def test_answering_twice_is_harmless(client, user):
    project = await create_project(client, user)
    pid = project["id"]
    card = (await client.get(f"/projects/{pid}/cards", headers=user)).json()[0]
    body = {"answers": [{"card_id": card["id"], "answer": "Once"}]}
    await client.post(f"/projects/{pid}/answers", json=body, headers=user)
    again = await client.post(f"/projects/{pid}/answers", json=body, headers=user)
    assert again.status_code == 200
    context = (await client.get(f"/projects/{pid}/context", headers=user)).json()["context"]
    assert context.count("A: Once") == 1


async def test_generation_error_then_retry(client, user, ai):
    ai.fail_on.add("questions")
    project = await create_project(client, user)
    failed = (await client.get(f"/projects/{project['id']}", headers=user)).json()
    assert failed["status"] == "error"
    assert failed["last_error"] == "The fake AI was told to fail."

    ai.fail_on.clear()
    retry = await client.post(f"/projects/{project['id']}/retry", headers=user)
    assert retry.status_code == 200
    fixed = (await client.get(f"/projects/{project['id']}", headers=user)).json()
    assert fixed["status"] == "active" and fixed["last_error"] is None
    assert fixed["pending_cards"] == 4

    again = await client.post(f"/projects/{project['id']}/retry", headers=user)
    assert again.status_code == 409


async def test_invalid_key_surfaces_as_project_error(client, user):
    project = await create_project(client, {**user, "X-Anthropic-Key": "bad-key"})
    failed = (await client.get(f"/projects/{project['id']}", headers=user)).json()
    assert failed["status"] == "error"
    assert "rejected your API key" in failed["last_error"]


async def test_more_questions_reopens_a_complete_project(client, user):
    project = await create_project(client, user)
    pid = project["id"]
    await answer_all(client, user, pid)
    await answer_all(client, user, pid)
    assert (await client.get(f"/projects/{pid}", headers=user)).json()["status"] == "complete"
    resp = await client.post(f"/projects/{pid}/more-questions", headers=user)
    assert resp.status_code == 200
    after = (await client.get(f"/projects/{pid}", headers=user)).json()
    assert after["status"] == "active"
    assert after["pending_cards"] == 3


async def test_notes_and_context_override(client, user):
    project = await create_project(client, user)
    pid = project["id"]
    await client.post(f"/projects/{pid}/notes", json={"text": "I prefer dark themes"}, headers=user)
    ctx = (await client.get(f"/projects/{pid}/context", headers=user)).json()
    assert "Q: Note from the user\nA: I prefer dark themes" in ctx["context"]
    assert ctx["is_override"] is False

    put = await client.put(f"/projects/{pid}/context", json={"context": "Edited"}, headers=user)
    assert put.json()["is_override"] is True
    assert (await client.get(f"/projects/{pid}/context", headers=user)).json()[
        "context"
    ] == "Edited"

    await client.delete(f"/projects/{pid}/context/override", headers=user)
    ctx = (await client.get(f"/projects/{pid}/context", headers=user)).json()
    assert ctx["is_override"] is False and "dark themes" in ctx["context"]


async def test_edit_and_delete_project(client, user):
    project = await create_project(client, user, end_goal="Old goal")
    pid = project["id"]
    edited = await client.patch(
        f"/projects/{pid}", json={"title": "New title", "end_goal": ""}, headers=user
    )
    assert edited.status_code == 200
    assert edited.json()["title"] == "New title"
    assert edited.json()["end_goal"] is None
    assert edited.json()["description"] == project["description"]

    blank = await client.patch(f"/projects/{pid}", json={"title": " "}, headers=user)
    assert blank.status_code == 422

    await answer_all(client, user, pid)
    deleted = await client.delete(f"/projects/{pid}", headers=user)
    assert deleted.status_code == 200
    assert (await client.get(f"/projects/{pid}", headers=user)).status_code == 404
    assert (await client.get("/projects", headers=user)).json() == []


async def test_learning_project_gets_snippets_and_flashcards(client, user, ai, web):
    project = await create_project(
        client,
        user,
        title="Learn Spanish",
        description="Conversational Spanish by summer.",
        project_type="learning",
    )
    pid = project["id"]
    await answer_all(client, user, pid)  # round 2 with a knowledge gap
    cards = (await client.get(f"/projects/{pid}/cards", headers=user)).json()
    snippets = [c for c in cards if c["type"] == "snippet"]
    assert len(snippets) == 1
    assert snippets[0]["topic"] == "Spaced repetition"
    assert snippets[0]["source_url"] == "https://example.com/explainer"

    # Reading a snippet removes it.
    await client.post(f"/projects/{pid}/cards/{snippets[0]['id']}/read", headers=user)
    cards = (await client.get(f"/projects/{pid}/cards", headers=user)).json()
    assert not any(c["type"] == "snippet" for c in cards)

    await answer_all(client, user, pid)  # completes; learning projects get flashcards
    cards = (await client.get(f"/projects/{pid}/cards", headers=user)).json()
    flash = [c for c in cards if c["type"] == "flashcard"]
    assert len(flash) == 5
    assert flash[0]["answer"] == "Answer 1."

    # Rating a flashcard schedules it for later.
    r = await client.post(
        f"/projects/{pid}/flashcard-response",
        json={"card_id": flash[0]["id"], "response": "knew"},
        headers=user,
    )
    assert r.status_code == 200
    cards = (await client.get(f"/projects/{pid}/cards", headers=user)).json()
    assert flash[0]["id"] not in {c["id"] for c in cards}
    # A card the user didn't know comes back within minutes, not immediately.
    await client.post(
        f"/projects/{pid}/flashcard-response",
        json={"card_id": flash[1]["id"], "response": "didnt_know"},
        headers=user,
    )
    cards = (await client.get(f"/projects/{pid}/cards", headers=user)).json()
    assert flash[1]["id"] not in {c["id"] for c in cards}


async def test_snippet_falls_back_to_wikipedia(client, user, ai, web):
    import httpx2 as httpx

    ai.fail_on.add("web_snippet")
    web.add(
        "https://en.wikipedia.org/api/rest_v1/page/summary/Spaced_repetition",
        httpx.Response(
            200,
            json={
                "title": "Spaced repetition",
                "extract": "A learning technique.",
                "content_urls": {"mobile": {"page": "https://en.m.wikipedia.org/wiki/SR"}},
            },
        ),
    )
    project = await create_project(client, user, project_type="learning")
    await answer_all(client, user, project["id"])
    cards = (await client.get(f"/projects/{project['id']}/cards", headers=user)).json()
    snippet = next(c for c in cards if c["type"] == "snippet")
    assert snippet["answer"] == "A learning technique."
    assert snippet["source_url"] == "https://en.m.wikipedia.org/wiki/SR"


async def test_flashcard_endpoint_rejects_question_cards(client, user):
    project = await create_project(client, user)
    card = (await client.get(f"/projects/{project['id']}/cards", headers=user)).json()[0]
    r = await client.post(
        f"/projects/{project['id']}/flashcard-response",
        json={"card_id": card["id"], "response": "knew"},
        headers=user,
    )
    assert r.status_code == 400


async def test_events_are_published(client, user):
    me = (await client.get("/auth/me", headers=user)).json()
    import uuid

    queue = broker.subscribe(uuid.UUID(me["id"]))
    try:
        project = await create_project(client, user)
        event, data = queue.get_nowait()
        assert event == "cards_ready"
        assert data == {"project_id": project["id"], "count": 4}
        await answer_all(client, user, project["id"])
        await answer_all(client, user, project["id"])
        events = []
        while not queue.empty():
            events.append(queue.get_nowait()[0])
        assert events == ["cards_ready", "project_complete"]
    finally:
        broker.unsubscribe(uuid.UUID(me["id"]), queue)
    assert broker.subscriber_count(uuid.UUID(me["id"])) == 0


async def test_bad_ids_are_404_not_500(client, user):
    assert (await client.get("/projects/not-a-uuid", headers=user)).status_code == 404
    project = await create_project(client, user)
    r = await client.patch(f"/projects/{project['id']}/cards/nope/skip", headers=user)
    assert r.status_code == 404
    r = await client.post(
        f"/projects/{project['id']}/answers",
        json={"answers": [{"card_id": "nope", "answer": "x"}]},
        headers=user,
    )
    assert r.status_code == 404


async def test_server_key_fallback_is_off_by_default(client, user, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-server")
    resp = await client.post(
        "/projects",
        json={"title": "T", "description": "D", "project_type": "creating"},
        headers={"Authorization": user["Authorization"]},
    )
    assert resp.status_code == 400
    assert API_KEY  # the per-user key is what tests normally send


async def test_interrupted_generation_can_be_retried(client, user):
    from sqlalchemy import update

    from backend.db.models import Project
    from backend.db.session import async_session
    from backend.services import pipeline

    project = await create_project(client, user)
    async with async_session() as db:
        await db.execute(update(Project).values(status="generating"))
        await db.commit()

    assert await pipeline.recover_interrupted() == 1
    fresh = (await client.get(f"/projects/{project['id']}", headers=user)).json()
    assert fresh["status"] == "error"
    assert "interrupted" in fresh["last_error"]
    retry = await client.post(f"/projects/{project['id']}/retry", headers=user)
    assert retry.status_code == 200
