#!/usr/bin/env bash
# Diagnóstico: login admin + API + MongoDB en EC2 (ejecutar en la carpeta del compose).
set -euo pipefail

COMPOSE_FILES="${COMPOSE_FILES:-docker-compose.ec2.yml}"
DOMAIN="${DOMAIN:-podologia.danysolutions.online}"

echo "=== Contenedores ==="
docker ps --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}' | grep -E 'podoclinic|NAMES' || true

echo ""
echo "=== MongoDB ping ==="
if docker exec podoclinic-mongodb mongosh --quiet --eval 'db.runCommand({ping:1})' 2>/dev/null; then
  echo "MongoDB: OK"
else
  echo "MongoDB: FALLO (revisa podoclinic-mongodb)"
fi

echo ""
echo "=== Usuarios en podoclinic_db (sin contraseña) ==="
docker exec podoclinic-mongodb mongosh podoclinic_db --quiet --eval \
  'db.users.find({}, {email:1, username:1, role:1, _id:0}).toArray()' 2>/dev/null || echo "(no se pudo leer users)"

echo ""
echo "=== Credenciales escritas al arranque del backend ==="
docker exec podoclinic-backend cat /app/memory/test_credentials.md 2>/dev/null || \
  echo "(archivo no disponible; reinicia backend tras definir .env)"

echo ""
echo "=== Variables de admin en .env (sin mostrar contraseñas completas) ==="
if [ -f .env ]; then
  grep -E '^(ADMIN_EMAIL|ADMIN_PASSWORD|SUPER_ADMIN_USERNAME|SUPER_ADMIN_EMAIL|SUPER_ADMIN_PASSWORD|CORS_ORIGINS|FRONTEND_URL)=' .env | sed \
    -e 's/\(PASSWORD=\).*/\1*** definida en .env ***/' || true
else
  echo "No hay archivo .env en $(pwd). Crea uno desde .env.ec2.example"
fi

echo ""
echo "=== API login (directo al backend :8000) ==="
LOGIN="${TEST_LOGIN:-dortega}"
PASS="${TEST_PASSWORD:-}"
if [ -z "$PASS" ] && [ -f .env ]; then
  PASS=$(grep -E '^SUPER_ADMIN_PASSWORD=' .env | cut -d= -f2- | tr -d '\r"' || true)
fi
if [ -z "$PASS" ]; then
  echo "Define TEST_PASSWORD o SUPER_ADMIN_PASSWORD en .env para probar login automático."
  echo "Ejemplo: TEST_LOGIN=dortega TEST_PASSWORD='tu_clave' bash $0"
else
  CODE=$(curl -sS -o /tmp/login-out.json -w '%{http_code}' \
    -X POST "http://127.0.0.1:8000/api/auth/login" \
    -H 'Content-Type: application/json' \
    -d "{\"login\":\"${LOGIN}\",\"password\":\"${PASS}\"}" || echo "000")
  echo "HTTP $CODE — POST http://127.0.0.1:8000/api/auth/login (login=${LOGIN})"
  head -c 400 /tmp/login-out.json 2>/dev/null; echo ""
fi

echo ""
echo "=== API vía nginx frontend (como el navegador) ==="
for URL in "http://127.0.0.1/api/products?active_only=true" "https://${DOMAIN}/api/products?active_only=true"; do
  CODE=$(curl -sk -o /dev/null -w '%{http_code}' "$URL" 2>/dev/null || echo "000")
  echo "GET $URL -> HTTP $CODE"
done

echo ""
echo "=== Si login falla en el navegador pero curl :8000 devuelve 200 ==="
echo "  - El proxy /api del frontend no llega al backend (recrea frontend)."
echo "  - CORS: CORS_ORIGINS en .env debe incluir https://${DOMAIN}"
echo ""
echo "=== Restablecer contraseña super admin ==="
echo "  1) Edita .env: SUPER_ADMIN_PASSWORD=nueva_clave_segura"
echo "  2) docker compose -f ${COMPOSE_FILES} up -d --force-recreate backend"
echo "  3) Inicia sesión con SUPER_ADMIN_USERNAME (ej. dortega) y esa contraseña"
