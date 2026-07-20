#!/usr/bin/env bash
# Certificado válido para el navegador (Let's Encrypt) — dominio podologia.danysolutions.online
# Ejecutar en EC2. Libera el puerto 80 antes (detén nginx host y frontend si publica :80).
#
#   sudo bash obtain-letsencrypt-cert.sh podologia.danysolutions.online tu@email.com

set -euo pipefail

DOMAIN="${1:-podologia.danysolutions.online}"
EMAIL="${2:-}"

if [[ -z "$EMAIL" ]]; then
  echo "Uso: sudo $0 DOMINIO EMAIL"
  echo "Ejemplo: sudo $0 podologia.danysolutions.online admin@podoclinicam.com"
  exit 1
fi

echo "Dominio: $DOMAIN"
echo "Comprobando DNS (debe apuntar a esta EC2)..."
getent hosts "$DOMAIN" || true

if command -v dnf >/dev/null 2>&1; then
  sudo dnf install -y certbot
elif command -v apt-get >/dev/null 2>&1; then
  sudo apt-get update -y && sudo apt-get install -y certbot
fi

echo "Deteniendo servicios que usan :80..."
sudo systemctl stop nginx 2>/dev/null || true
cd "${PODOCLINIC_COMPOSE_DIR:-$HOME/podologa/PaginaWeb-Podologia}" 2>/dev/null || true
if [[ -f docker-compose.ec2.yml ]]; then
  docker compose -f docker-compose.ec2.yml stop frontend 2>/dev/null || true
fi

sudo certbot certonly --standalone \
  -d "$DOMAIN" \
  --non-interactive --agree-tos -m "$EMAIL" \
  --preferred-challenges http

echo ""
echo "Certificados en: /etc/letsencrypt/live/$DOMAIN/"
echo "  fullchain.pem  privkey.pem"
echo ""
echo "Siguiente:"
echo "  1) Build/push frontend con frontend/Dockerfile (entrypoint TLS)"
echo "  2) .env: FRONTEND_URL=https://$DOMAIN  PUBLIC_BASE_URL=https://$DOMAIN"
echo "  3) docker compose -f docker-compose.ec2.yml -f docker-compose.ec2.tls.yml up -d --force-recreate frontend"
echo "  4) Security Group: 80 y 443 abiertos. No uses nginx del host en :443."
