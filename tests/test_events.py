import json
import uuid

from backend.events import Broker
from backend.routes.events import format_event


async def test_broker_delivers_to_each_subscriber_of_that_user():
    broker = Broker()
    ada, bob = uuid.uuid4(), uuid.uuid4()
    q1, q2 = broker.subscribe(ada), broker.subscribe(ada)
    q3 = broker.subscribe(bob)
    broker.publish(ada, "cards_ready", {"project_id": "p"})
    assert q1.get_nowait() == ("cards_ready", {"project_id": "p"})
    assert q2.get_nowait() == ("cards_ready", {"project_id": "p"})
    assert q3.empty()

    broker.unsubscribe(ada, q1)
    assert broker.subscriber_count(ada) == 1
    broker.unsubscribe(ada, q2)
    assert broker.subscriber_count(ada) == 0
    broker.unsubscribe(ada, q2)  # twice is fine


async def test_full_queue_drops_events_instead_of_blocking():
    broker = Broker()
    user = uuid.uuid4()
    q = broker.subscribe(user)
    for i in range(150):
        broker.publish(user, "cards_ready", {"n": i})
    assert q.qsize() == 100


def test_format_event():
    text = format_event("document_ready", {"project_id": "x"})
    assert text.startswith("event: document_ready\ndata: ")
    assert text.endswith("\n\n")
    assert json.loads(text.split("data: ", 1)[1]) == {"project_id": "x"}


async def test_events_endpoint_needs_auth(client):
    assert (await client.get("/events")).status_code == 401


async def test_events_preflight_allows_the_sse_client_headers(client):
    r = await client.options(
        "/events",
        headers={
            "Origin": "http://localhost:8081",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "authorization,cache-control,x-requested-with",
        },
    )
    assert r.status_code == 200
