#!/usr/bin/env python3
"""End-to-end smoke test for a running Inquira Hub (Compose or Kubernetes).

Waits until the API is ready, then goes through the main user journey via the
frontend's /api proxy: sign up, log in, ask, answer, vote. Exits 1 on failure.

Usage:
    python3 scripts/smoke_test.py                    # http://localhost:8080
    python3 scripts/smoke_test.py http://192.168.49.2
"""
import json
import sys
import time
import urllib.error
import urllib.request
import uuid

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8080").rstrip("/")
WAIT_SECONDS = 180


def call(method, path, body=None, token=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", token)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            raw = resp.read()
            return resp.status, raw
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def wait_until_ready():
    deadline = time.monotonic() + WAIT_SECONDS
    while time.monotonic() < deadline:
        try:
            if call("GET", "/api/ready")[0] == 200:
                return True
        except (urllib.error.URLError, OSError):
            pass
        time.sleep(3)
    return False


def main():
    print(f"Waiting up to {WAIT_SECONDS}s for {BASE}/api/ready ...")
    if not wait_until_ready():
        print("FAIL: API never became ready")
        return 1

    name = f"smoke{uuid.uuid4().hex[:8]}"
    state = {}
    failures = 0

    def step(label, fn):
        nonlocal failures
        try:
            ok = fn()
        except Exception as e:  # keep going so the report shows every step
            ok = False
            label += f" ({e.__class__.__name__}: {e})"
        print(f"{'OK  ' if ok else 'FAIL'} {label}")
        failures += not ok

    def home_page():
        status, body = call("GET", "/")
        return status == 200 and b'id="root"' in body

    def deep_link():
        status, body = call("GET", "/questions/1")
        return status == 200 and b'id="root"' in body  # React Router fallback

    def signup():
        status, _ = call("POST", "/api/signup", {
            "username": name, "email": f"{name}@example.com", "password": "smoke-test-pw"})
        return status == 200

    def login():
        status, body = call("POST", "/api/login", {
            "email": f"{name}@example.com", "password": "smoke-test-pw"})
        state["token"] = json.loads(body)["token"]
        return status == 200

    def ask():
        status, body = call("POST", "/api/questions", {
            "title": f"Smoke test {name}", "body": "Is the stack healthy?", "tags": "smoke"},
            state["token"])
        state["qid"] = json.loads(body)["id"]
        return status == 200

    def answer():
        status, _ = call("POST", "/api/answers", {
            "question_id": state["qid"], "body": "Yes."}, state["token"])
        return status == 200

    def vote():
        status, body = call("POST", "/api/vote", {
            "target_type": "question", "target_id": state["qid"], "value": 1}, state["token"])
        return status == 200 and json.loads(body)["score"] == 1

    def read_back():
        status, body = call("GET", f"/api/questions/{state['qid']}")
        q = json.loads(body)
        return status == 200 and q["vote_score"] == 1 and len(q["answers"]) == 1

    def rejects_bad_token():
        return call("POST", "/api/questions", {"title": "x", "body": "y"}, "bad-token")[0] == 401

    for label, fn in [("home page", home_page), ("deep link refresh", deep_link),
                      ("sign up", signup), ("log in", login), ("ask a question", ask),
                      ("answer it", answer), ("upvote it", vote),
                      ("read it back", read_back), ("reject a bad token", rejects_bad_token)]:
        step(label, fn)

    print(f"{9 - failures}/9 steps passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
