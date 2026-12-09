import httpx2 as httpx
from conftest import answer_all, create_project, mock_wikipedia, rss_feed, signup

from backend.routes import wikipedia as wiki_routes


async def feed(client, headers) -> list[dict]:
    resp = await client.get("/feed", headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()


async def test_empty_feed(client, user):
    assert await feed(client, user) == []


async def test_project_cards_are_interleaved_across_projects(client, user):
    a = await create_project(client, user, title="Alpha project")
    b = await create_project(client, user, title="Bravo project")
    items = await feed(client, user)
    assert all(i["source"] == "question" for i in items)
    assert len(items) == 8
    # Round robin: alternate between the two projects.
    assert [i["project_id"] for i in items[:4]] == [a["id"], b["id"], a["id"], b["id"]]


async def test_skipped_cards_come_first(client, user):
    project = await create_project(client, user)
    cards = (await client.get(f"/projects/{project['id']}/cards", headers=user)).json()
    last = cards[-1]
    await client.patch(f"/projects/{project['id']}/cards/{last['id']}/skip", headers=user)
    items = await feed(client, user)
    assert items[0]["id"] == last["id"]
    assert items[0]["status"] == "skipped"


async def test_completion_card_leads_until_document_or_dismissal(client, user):
    project = await create_project(client, user)
    await answer_all(client, user, project["id"])
    await answer_all(client, user, project["id"])
    items = await feed(client, user)
    assert items[0]["source"] == "completion"
    assert items[0]["project_id"] == project["id"]

    await client.post(f"/projects/{project['id']}/completion/dismiss", headers=user)
    assert all(i["source"] != "completion" for i in await feed(client, user))


async def test_rss_every_fifth_card(client, user, web):
    web.add("https://blog.example/feed", httpx.Response(200, content=rss_feed("Blog", 5)))
    added = await client.post("/rss/feeds", json={"url": "https://blog.example/feed"}, headers=user)
    assert added.status_code == 201
    await create_project(client, user)
    await create_project(client, user, title="Second one")
    items = await feed(client, user)
    sources = [i["source"] for i in items]
    assert sources[4] == "rss" and sources[9] == "rss"
    rss_item = items[4]
    assert rss_item["feed_source"] == "Blog"
    assert rss_item["title"] == "Post 5"  # newest first
    assert "<" not in rss_item["summary"]


async def test_broken_feed_does_not_break_the_feed(client, user, web):
    web.add("https://blog.example/feed", httpx.Response(200, content=rss_feed()))
    await client.post("/rss/feeds", json={"url": "https://blog.example/feed"}, headers=user)
    await create_project(client, user)
    from backend.services import rss

    rss.clear_cache()
    web.add("https://blog.example/feed", httpx.Response(500))
    items = await feed(client, user)
    assert [i["source"] for i in items] == ["question"] * 4


async def test_wikipedia_interest_articles_and_questions(client, user, web):
    mock_wikipedia(
        web,
        pages={"Category:Science": ["Photosynthesis", "Plate tectonics", "Entropy"]},
        subcats={"Category:Science": {"Category:Physics": 900, "Category:Biology": 1200}},
    )
    await client.post("/users/interests", json={"interests": ["Science"]}, headers=user)
    items = await feed(client, user)
    articles = [i for i in items if i["source"] == "wikipedia"]
    questions = [i for i in items if i["source"] == "wikipedia_interest_question"]
    assert len(articles) == 1
    assert articles[0]["source_term"] == "Science"
    assert articles[0]["url"].startswith("https://en.m.wikipedia.org/wiki/")
    assert len(questions) == 1
    # Biggest sub-category first, shown without the "Category:" prefix.
    assert questions[0]["options"] == ["Biology", "Physics"]
    assert questions[0]["title"] == "Science"

    # An article isn't shown again within the exclusion window.
    shown = articles[0]["title"]
    for _ in range(3):
        again = [i["title"] for i in await feed(client, user) if i["source"] == "wikipedia"]
        assert shown not in again

    # Answering the question drills down into the chosen sub-category.
    qid = questions[0]["id"]
    bad = await client.post(
        f"/wikipedia/interest-questions/{qid}/answer",
        json={"selected_options": ["Not an option"]},
        headers=user,
    )
    assert bad.status_code == 400
    ok = await client.post(
        f"/wikipedia/interest-questions/{qid}/answer",
        json={"selected_options": ["Biology"]},
        headers=user,
    )
    assert ok.status_code == 200
    mock_wikipedia(
        web,
        pages={"Category:Biology": ["Cell (biology)"], "Category:Science": []},
        subcats={"Category:Science": {"Category:Biology": 1200}},
    )
    from backend.services import wikipedia

    wikipedia.clear_caches()
    items = await feed(client, user)
    assert all(i["source"] != "wikipedia_interest_question" for i in items)
    articles = [i for i in items if i["source"] == "wikipedia"]
    assert [a["source_term"] for a in articles] == ["Biology"]


async def test_skipped_interest_question_waits_a_week(client, user, web):
    mock_wikipedia(web, subcats={"Category:History": {"Category:Wars": 10}})
    await client.post("/users/interests", json={"interests": ["History"]}, headers=user)
    q = next(i for i in await feed(client, user) if i["source"] == "wikipedia_interest_question")
    skip = await client.patch(f"/wikipedia/interest-questions/{q['id']}/skip", headers=user)
    assert skip.status_code == 200
    items = await feed(client, user)
    assert all(i["source"] != "wikipedia_interest_question" for i in items)


async def test_project_keywords_match_articles(client, user, web):
    mock_wikipedia(web)
    await create_project(client, user, title="Portfolio website")
    items = await feed(client, user)
    articles = [i for i in items if i["source"] == "wikipedia"]
    assert {a["source_term"] for a in articles} == {"Portfolio", "website"}


async def test_slow_wikipedia_only_costs_wikipedia_cards(client, user, web, monkeypatch):
    import asyncio

    async def hang(request):
        await asyncio.sleep(5)
        return httpx.Response(200, json={})

    web.add("https://en.wikipedia.org/", hang)
    monkeypatch.setattr(wiki_routes, "NETWORK_BUDGET_SECONDS", 0.2)
    await client.post("/users/interests", json={"interests": ["Science"]}, headers=user)
    await create_project(client, user)
    items = await feed(client, user)
    assert [i["source"] for i in items] == ["question"] * 4


async def test_saved_flag(client, user):
    await create_project(client, user)
    first = (await feed(client, user))[0]
    assert first["saved"] is False
    await client.post(
        "/saved",
        json={"item_type": "question", "ref_id": first["id"], "title": first["question"]},
        headers=user,
    )
    again = await feed(client, user)
    assert next(i for i in again if i["id"] == first["id"])["saved"] is True


async def test_feed_is_per_user(client, user):
    await create_project(client, user)
    other = await signup(client, "bob@example.com")
    assert await feed(client, other) == []
