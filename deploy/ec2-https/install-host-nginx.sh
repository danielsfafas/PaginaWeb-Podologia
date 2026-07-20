#!/usr/bin/env bash
# Instala nginx en el host (si falta), copia sitio HTTPS y arranca/recarga.
# Ejecutar en la EC2 desde el repo Podologia/PaginaWeb-Podologia:
#   sudo bash deploy/ec2-https/install-host-nginx.sh
#
# Antes: sudo bash deploy/ec2-https/setup-selfsigned-ssl.sh TU_IP_O_DOMINIO

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CONF_SRC="${SCRIPT_DIR}/nginx-host-podoclinic.conf"

if [[ ! -f /etc/nginx/ssl/podoclinic/selfsigned.crt ]]; then
  echo "Falta certificado. Ejecuta primero: sudo ${SCRIPT_DIR}/setup-selfsigned-ssl.sh TU_IP_O_DOMINIO"
  exit 1
fi

if command -v dnf >/dev/null 2>&1; then
  sudo dnf install -y nginx || sudo yum install -y nginx
elif command -v apt-get >/dev/null 2>&1; then
  sudo apt-get update -y
  sudo apt-get install -y nginx
else
  echo "Instala nginx manualmente y vuelve a ejecutar este script."
  exit 1
fi

# Evitar conflicto "server name _" en :80 (sitio por defecto de Amazon Linux / Debian).
for f in /etc/nginx/conf.d/default.conf /etc/nginx/conf.d/default.conf.rpmnew; do
  if [[ -f "$f" ]]; then
    sudo mv -f "$f" "${f}.disabled-by-podoclinic"
    echo "Desactivado: $f → ${f}.disabled-by-podoclinic"
  fi
done
if [[ -f /etc/nginx/sites-enabled/default ]]; then
  sudo rm -f /etc/nginx/sites-enabled/default
  echo "Desactivado: /etc/nginx/sites-enabled/default"
fi

if [[ -d /etc/nginx/conf.d ]]; then
  DEST="/etc/nginx/conf.d/podoclinic-https.conf"
elif [[ -d /etc/nginx/sites-available ]]; then
  DEST="/etc/nginx/sites-available/podoclinic-https"
  sudo ln -sf "$DEST" /etc/nginx/sites-enabled/podoclinic-https
else
  echo "No se encontró conf.d ni sites-available en nginx."
  exit 1
fi

sudo cp "$CONF_SRC" "$DEST"
sudo nginx -t
sudo systemctl enable nginx
if systemctl is-active --quiet nginx; then
  sudo systemctl reload nginx
else
  sudo systemctl start nginx
fi

echo "OK: nginx host en :443 (TLS) → http://127.0.0.1:80 (contenedor frontend)"
echo "Comprueba: curl -k -I https://127.0.0.1/"
echo "Estado:    systemctl status nginx --no-pager"
