#!/usr/bin/env bash
# Build the images and deploy Inquira Hub to a local Kubernetes cluster
# (minikube, kind or Docker Desktop), using whatever kubectl points at.
#
# Prerequisites: docker, kubectl, a running cluster with the NGINX ingress
# controller and metrics-server. On minikube:
#   minikube addons enable ingress && minikube addons enable metrics-server
#
# Usage: cp .env.example .env  (set passwords), then  ./scripts/deploy-local.sh
set -euo pipefail

cd "$(dirname "$0")/.."

# Load DB_PASSWORD, MYSQL_ROOT_PASSWORD, ANTHROPIC_API_KEY from .env if present
if [ -f .env ]; then
  set -a
  # shellcheck disable=SC1091
  . ./.env
  set +a
fi
: "${DB_PASSWORD:?Set DB_PASSWORD in .env}"
: "${MYSQL_ROOT_PASSWORD:?Set MYSQL_ROOT_PASSWORD in .env}"
ANTHROPIC_API_KEY="${ANTHROPIC_API_KEY:-}"

# A unique tag per commit, so Kubernetes always rolls out the new image
TAG="$(git rev-parse --short HEAD 2>/dev/null || date +%s)"
if ! git diff --quiet 2>/dev/null; then TAG="${TAG}-dirty-$(date +%s)"; fi
CONTEXT="$(kubectl config current-context)"
echo "==> Deploying tag ${TAG} to context ${CONTEXT}"

echo "==> Building images"
docker build -t "inquira-backend:${TAG}" backend
docker build -t "inquira-frontend:${TAG}" frontend

echo "==> Loading images into the cluster"
case "$CONTEXT" in
  minikube)
    minikube image load "inquira-backend:${TAG}"
    minikube image load "inquira-frontend:${TAG}"
    ;;
  kind-*)
    kind load docker-image "inquira-backend:${TAG}" "inquira-frontend:${TAG}" --name "${CONTEXT#kind-}"
    ;;
  docker-desktop)
    echo "Docker Desktop shares the local image store; nothing to load"
    ;;
  *)
    echo "Unknown context ${CONTEXT}: push the images to a registry the cluster can pull from" >&2
    exit 1
    ;;
esac

echo "==> Secrets and schema"
# Created from environment variables, so no base64 secret file sits on disk or in git
kubectl create secret generic inquira-secrets \
  --from-literal=DB_PASSWORD="$DB_PASSWORD" \
  --from-literal=MYSQL_ROOT_PASSWORD="$MYSQL_ROOT_PASSWORD" \
  --from-literal=ANTHROPIC_API_KEY="$ANTHROPIC_API_KEY" \
  --dry-run=client -o yaml | kubectl apply -f -
kubectl create configmap mysql-init \
  --from-file=schema.sql=backend/database/schema.sql \
  --dry-run=client -o yaml | kubectl apply -f -

echo "==> Applying manifests"
kubectl apply -f k8s/
kubectl set image deployment/backend "backend=inquira-backend:${TAG}"
kubectl set image deployment/frontend "frontend=inquira-frontend:${TAG}"

echo "==> Waiting for rollouts"
kubectl rollout status statefulset/mysql --timeout=240s
kubectl rollout status deployment/backend --timeout=180s
kubectl rollout status deployment/frontend --timeout=120s

echo "==> Done"
kubectl get pods,svc,ingress,hpa
if [ "$CONTEXT" = "minikube" ]; then
  echo "Open: http://$(minikube ip)/   (on macOS/Windows run 'minikube tunnel' and use http://127.0.0.1/)"
else
  echo "Open: http://localhost/"
fi
