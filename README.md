# Inquira Hub

A full-stack Q&A platform inspired by Stack Overflow, built with **FastAPI**, **MySQL**, **React** and **Tailwind CSS**, with AI-generated answers from the **Anthropic Claude API**. It runs locally with Docker Compose or on Kubernetes, and every change goes through a GitHub Actions pipeline.

---

## Features

- **Authentication**: sign up and log in with bcrypt-hashed passwords; login tokens expire after 24 hours and only their SHA-256 hash is stored
- **Questions**: post questions with tags, browse the feed, search by keyword, filter by tag
- **Answers**: post answers; the question author can accept the best one
- **Voting**: upvote and downvote questions and answers, with toggle-to-undo
- **AI answers**: any logged-in user can request a Claude-generated answer
- **Health checks**: `/health` (liveness) and `/ready` (database reachable)

---

## Architecture

```
Browser ──▶ NGINX (React build)  ──/api/*──▶  FastAPI (uvicorn :8000) ──▶ MySQL 8.0
            Compose: NGINX proxies /api        pooled connections
            Kubernetes: the ingress routes /api
```

| Layer | Technology |
|---|---|
| Backend | Python, FastAPI, uvicorn, mysql-connector-python |
| Database | MySQL 8.0 |
| Auth | bcrypt, expiring hashed tokens |
| AI | Anthropic Claude API (`claude-sonnet-4-5`, set with `ANTHROPIC_MODEL`) |
| Frontend | React 18, React Router v6, Tailwind CSS, served by NGINX |
| Containers | Docker (multi-stage frontend build, non-root backend) |
| Orchestration | Kubernetes: Deployments, StatefulSet, Services, Ingress, HPA |
| CI | GitHub Actions, images published to GitHub Container Registry |

---

## Run with Docker Compose

```bash
cp .env.example .env     # set passwords; add an Anthropic key for AI answers
docker compose up --build
python3 scripts/smoke_test.py   # sign up, ask, answer and vote end to end
```

- App: http://localhost:8080
- API docs: http://localhost:8000/docs

---

## Deploy to local Kubernetes

Works with minikube, kind or Docker Desktop. The cluster needs the NGINX ingress controller and metrics-server (for the autoscaler). On minikube:

```bash
minikube start
minikube addons enable ingress
minikube addons enable metrics-server

cp .env.example .env     # if you haven't already
./scripts/deploy-local.sh
python3 scripts/smoke_test.py "http://$(minikube ip)"
```

`deploy-local.sh` builds both images with a git-SHA tag, loads them into the cluster, creates the Secret from `.env` (no secret file is written), loads `schema.sql` into a ConfigMap, applies `k8s/`, and waits for the rollouts.

| Manifest | What it does |
|---|---|
| `mysql-statefulset.yaml` | MySQL with its own 1Gi volume; old pod stops before a new one starts |
| `mysql-service.yaml` | Headless Service, so `mysql` resolves to the database pod |
| `mysql-configmap.yaml` | Database name and app user (non-secret settings) |
| `backend-deployment.yaml` | 2 API pods, CPU/memory requests and limits, readiness `/ready`, liveness `/health`, non-root |
| `backend-hpa.yaml` | Scales the API from 2 to 5 pods at 70% CPU |
| `frontend-deployment.yaml` | 2 NGINX pods with probes and resource limits |
| `*-service.yaml` | ClusterIP Services behind the ingress |
| `ingress.yaml` | `/api/x` goes to the backend as `/x`; everything else to the frontend |

---

## CI/CD (GitHub Actions)

On every push and pull request to `main`:

1. **Backend tests**: pytest integration tests against a real MySQL service container
2. **Frontend build**: `npm ci` and a production build (warnings fail the build)
3. **Manifest check**: kubeconform validates `k8s/` against the Kubernetes API schemas
4. **Smoke test**: builds the full Compose stack and runs `scripts/smoke_test.py`
5. **Publish** (pushes to `main` only): builds both images, tags them with the commit SHA, and pushes them to `ghcr.io`

---

## Run without containers

```bash
mysql -u root -p < backend/database/schema.sql
cd backend
cp .env.example .env          # set DB credentials and optional Anthropic key
pip install -r requirements.txt
python -m uvicorn main:app --reload

cd ../frontend
npm ci
npm start                     # http://localhost:3000
```

Run the backend tests (they need a throwaway MySQL database):

```bash
cd backend
pip install -r requirements-dev.txt
DB_HOST=127.0.0.1 DB_USER=inquira DB_PASSWORD=... DB_NAME=inquira_hub pytest -q
```

---

## API endpoints

| Method | Endpoint | Auth | Description |
|---|---|---|---|
| GET | `/health` | No | Liveness check |
| GET | `/ready` | No | Readiness check (database reachable) |
| POST | `/signup` | No | Create account |
| POST | `/login` | No | Log in, returns a token valid for 24 hours |
| GET | `/questions` | No | List questions (`search`, `tag` filters) |
| GET | `/questions/{id}` | No | Question with its answers |
| POST | `/questions` | Yes | Post a question |
| POST | `/answers` | Yes | Post an answer |
| POST | `/answers/accept` | Yes | Accept an answer (question author only) |
| POST | `/vote` | Yes | Upvote or downvote |
| POST | `/ai-answer` | Yes | Generate an answer with the Claude API |

Authenticated requests send the token in the `Authorization` header.

---

## Environment variables

| Variable | Description |
|---|---|
| `DB_HOST`, `DB_PORT` | MySQL host and port |
| `DB_USER`, `DB_PASSWORD` | Limited app user (not root) |
| `DB_NAME` | `inquira_hub` |
| `ANTHROPIC_API_KEY` | Optional; enables AI answers |
| `ANTHROPIC_MODEL` | Optional; defaults to `claude-sonnet-4-5` |
| `ALLOWED_ORIGINS` | Optional; CORS origins for `npm start` (default `http://localhost:3000`) |
| `TOKEN_TTL_HOURS` | Optional; login token lifetime (default 24) |

> Never commit `.env` files or Kubernetes Secret YAML; both are gitignored.

---

## Database schema

```sql
users      — id, username, email, password_hash, token_hash, token_expires_at, created_at
questions  — id, user_id, title, body, tags, created_at
answers    — id, question_id, user_id, body, ai_generated, is_accepted, created_at
votes      — id, user_id, target_type, target_id, value, created_at
```

---

## Built by

https://github.com/ammarprasla,
https://github.com/ArfaDhukka02
