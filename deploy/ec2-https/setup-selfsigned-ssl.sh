#!/usr/bin/env bash
# Genera certificado autofirmado para nginx en la EC2 (host).
# Uso: sudo ./setup-selfsigned-ssl.sh 3.147.93.172
#   o: sudo ./setup-selfsigned-ssl.sh podologia.tudominio.com

set -euo pipefail

CN="${1:-localhost}"
SSL_DIR="/etc/nginx/ssl/podoclinic"

mkdir -p "$SSL_DIR"
openssl req -x509 -nodes -days 365 -newkey rsa:2048 \
  -keyout "$SSL_DIR/selfsigned.key" \
  -out "$SSL_DIR/selfsigned.crt" \
  -subj "/CN=${CN}"

chmod 600 "$SSL_DIR/selfsigned.key"
chmod 644 "$SSL_DIR/selfsigned.crt"

echo "OK: certificado en ${SSL_DIR}/"
echo "  - selfsigned.crt"
echo "  - selfsigned.key"
echo "CN=${CN}"
