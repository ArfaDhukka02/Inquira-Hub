"""Integration tests: the FastAPI app against a real MySQL database."""
import hashlib

import httpx
import pytest

from conftest import make_user


def ask(client, headers, title="How do I exit vim?", body="Stuck.", tags="vim,editors"):
    resp = client.post("/questions", json={"title": title, "body": body, "tags": tags},
                       headers=headers)
    assert resp.status_code == 200
    return resp.json()["id"]


# Health

def test_health_and_ready(client):
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/ready").json() == {"status": "ready"}


# Auth

def test_signup_then_duplicate_is_rejected(client):
    user = {"username": "bob", "email": "bob@example.com", "password": "long-enough"}
    assert client.post("/signup", json=user).status_code == 200
    resp = client.post("/signup", json=user)
    assert resp.status_code == 400
    assert resp.json()["detail"] == "Username or email already exists"


def test_short_password_gives_readable_error(client):
    resp = client.post("/signup", json={"username": "bob", "email": "bob@example.com",
                                        "password": "short"})
    assert resp.status_code == 422
    assert isinstance(resp.json()["detail"], str)
    assert resp.json()["detail"].startswith("password:")


def test_wrong_password_is_401(client):
    make_user(client, "carol")
    resp = client.post("/login", json={"email": "carol@example.com", "password": "nope-nope"})
    assert resp.status_code == 401


def test_only_token_hash_is_stored(client, db):
    headers, user_id = make_user(client)
    cur = db.cursor()
    cur.execute("SELECT token_hash FROM users WHERE id=%s", (user_id,))
    stored = cur.fetchone()[0]
    token = headers["Authorization"]
    assert stored != token
    assert stored == hashlib.sha256(token.encode()).hexdigest()


def test_expired_token_is_rejected(client, db):
    headers, user_id = make_user(client)
    cur = db.cursor()
    cur.execute("UPDATE users SET token_expires_at = UTC_TIMESTAMP() - INTERVAL 1 HOUR "
                "WHERE id=%s", (user_id,))
    db.commit()
    assert client.post("/questions", json={"title": "t", "body": "b"},
                       headers=headers).status_code == 401


def test_missing_or_bad_token_is_401(client):
    assert client.post("/questions", json={"title": "t", "body": "b"}).status_code == 401
    assert client.post("/questions", json={"title": "t", "body": "b"},
                       headers={"Authorization": "not-a-token"}).status_code == 401


# Questions and answers

def test_post_list_search_and_filter_questions(client):
    headers, _ = make_user(client)
    ask(client, headers)
    ask(client, headers, title="Docker volumes vs bind mounts", body="Which?", tags="docker")
    assert len(client.get("/questions").json()) == 2
    assert [q["title"] for q in client.get("/questions?search=vim").json()] == [
        "How do I exit vim?"]
    assert [q["tags"] for q in client.get("/questions?tag=docker").json()] == ["docker"]


def test_missing_question_is_404(client):
    assert client.get("/questions/999").status_code == 404


def test_answer_needs_existing_question(client):
    headers, _ = make_user(client)
    resp = client.post("/answers", json={"question_id": 999, "body": "x"}, headers=headers)
    assert resp.status_code == 404


def test_only_author_can_accept_and_only_one_is_accepted(client):
    author, _ = make_user(client, "author")
    other, _ = make_user(client, "other")
    qid = ask(client, author)
    a1 = client.post("/answers", json={"question_id": qid, "body": ":q!"}, headers=other).json()["id"]
    a2 = client.post("/answers", json={"question_id": qid, "body": ":wq"}, headers=other).json()["id"]

    assert client.post("/answers/accept", json={"answer_id": a1}, headers=other).status_code == 403
    assert client.post("/answers/accept", json={"answer_id": a1}, headers=author).status_code == 200
    assert client.post("/answers/accept", json={"answer_id": a2}, headers=author).status_code == 200

    answers = client.get(f"/questions/{qid}").json()["answers"]
    accepted = [a["id"] for a in answers if a["is_accepted"]]
    assert accepted == [a2]


# Votes

def test_vote_toggle_and_switch(client):
    headers, _ = make_user(client)
    qid = ask(client, headers)
    body = {"target_type": "question", "target_id": qid, "value": 1}
    assert client.post("/vote", json=body, headers=headers).json()["score"] == 1
    assert client.post("/vote", json=body, headers=headers).json()["message"] == "Vote removed"
    body["value"] = -1
    assert client.post("/vote", json=body, headers=headers).json()["score"] == -1


def test_vote_validation(client):
    headers, _ = make_user(client)
    bad_type = {"target_type": "user", "target_id": 1, "value": 1}
    assert client.post("/vote", json=bad_type, headers=headers).status_code == 422
    bad_value = {"target_type": "question", "target_id": 1, "value": 5}
    assert client.post("/vote", json=bad_value, headers=headers).status_code == 400


# AI answers (the Anthropic API is faked; no key or network needed)

class FakeResponse:
    def __init__(self, status_code, payload):
        self.status_code = status_code
        self._payload = payload
        self.text = str(payload)

    def json(self):
        return self._payload


def fake_client(response):
    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def post(self, url, **kwargs):
            FakeClient.sent = kwargs["json"]
            return response
    return FakeClient


def test_ai_answer_without_key_is_503(client, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    headers, _ = make_user(client)
    qid = ask(client, headers)
    assert client.post("/ai-answer", json={"question_id": qid}, headers=headers).status_code == 503


def test_ai_answer_is_saved(client, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    reply = FakeResponse(200, {"content": [{"type": "text", "text": "Press Esc, type :q!"}]})
    FakeClient = fake_client(reply)
    monkeypatch.setattr(httpx, "Client", FakeClient)
    headers, _ = make_user(client)
    qid = ask(client, headers)

    resp = client.post("/ai-answer", json={"question_id": qid}, headers=headers)
    assert resp.status_code == 200
    assert "How do I exit vim?" in FakeClient.sent["messages"][0]["content"]
    answers = client.get(f"/questions/{qid}").json()["answers"]
    assert answers[0]["body"] == "Press Esc, type :q!" and answers[0]["ai_generated"] == 1


def test_ai_upstream_error_is_not_leaked(client, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    upstream = FakeResponse(401, {"error": {"message": "invalid x-api-key test-key"}})
    monkeypatch.setattr(httpx, "Client", fake_client(upstream))
    headers, _ = make_user(client)
    qid = ask(client, headers)

    resp = client.post("/ai-answer", json={"question_id": qid}, headers=headers)
    assert resp.status_code == 502
    assert "test-key" not in resp.text
