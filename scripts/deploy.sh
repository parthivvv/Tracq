#!/usr/bin/env bash
# Deploy Tracq to production with Docker Compose
#
# Prerequisites:
#   - Docker and Docker Compose installed on the server
#   - .env.production file with real secrets
#   - Domain DNS pointing to this server
#
# Usage:
#   scp -r . user@server:/opt/tracq
#   ssh user@server 'cd /opt/tracq && bash scripts/deploy.sh'

set -euo pipefail

echo "=== Tracq Production Deploy ==="

if [ ! -f .env.production ]; then
  echo "ERROR: .env.production not found."
  echo "  cp .env.production.example .env.production"
  echo "  Then edit with real values."
  exit 1
fi

# Load env
set -a
source .env.production
set +a

echo "Domain: ${DOMAIN:-localhost}"

echo ""
echo "Building images..."
docker compose -f docker-compose.prod.yml build

echo ""
echo "Starting services..."
docker compose -f docker-compose.prod.yml up -d

echo ""
echo "Waiting for services to be healthy..."
sleep 10

echo ""
echo "Checking health..."
curl -sf "http://localhost:8000/api/v1/health" | python3 -m json.tool || echo "API not ready yet — check logs with: docker compose -f docker-compose.prod.yml logs api"

echo ""
echo "=== Deploy complete ==="
echo ""
echo "Your Tracq instance is running at:"
echo "  https://${DOMAIN:-localhost}"
echo ""
echo "Next steps:"
echo "  1. Open https://${DOMAIN:-localhost}/signup"
echo "  2. Create an account"
echo "  3. Go to Settings > Create API Key"
echo "  4. pip install tracq"
echo "  5. Start sending traces!"
echo ""
echo "Useful commands:"
echo "  docker compose -f docker-compose.prod.yml logs -f     # View logs"
echo "  docker compose -f docker-compose.prod.yml ps          # Service status"
echo "  docker compose -f docker-compose.prod.yml restart api  # Restart API"
