# Build React + nginx (expedientes / historia clínica v2 incluidos en el bundle).
# docker build -t danielortegalozano/podoclinicam-frontend:latest .
# docker push danielortegalozano/podoclinicam-frontend:latest

FROM node:20-alpine AS build
WORKDIR /app
COPY package.json package-lock.json .npmrc ./
RUN npm ci --no-audit --no-fund
COPY . .
# Vacío = el navegador usa /api vía proxy nginx (mismo host)
ENV REACT_APP_BACKEND_URL=
RUN npm run build

FROM nginx:1.27-alpine
COPY --from=build /app/build /usr/share/nginx/html
COPY nginx-http.conf /etc/nginx/podoclinic-http.conf
COPY nginx-ssl.conf /etc/nginx/podoclinic-ssl.conf
COPY nginx-security-headers.conf nginx-csp.conf nginx-csp-ssl.conf nginx-posthog-proxy.conf /etc/nginx/
# map solo en contexto http (conf.d); no incluir dentro de server {}
COPY nginx-csp-map.conf /etc/nginx/conf.d/00-podoclinic-csp-map.conf
COPY docker-entrypoint.sh /docker-entrypoint-podoclinic.sh
RUN chmod +x /docker-entrypoint-podoclinic.sh \
    && rm -f /etc/nginx/conf.d/default.conf
EXPOSE 80 443
ENTRYPOINT ["/docker-entrypoint-podoclinic.sh"]
