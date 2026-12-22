FROM node:22.14.0-alpine3.21 AS build
WORKDIR /app
COPY frontend/package*.json ./
RUN npm ci --ignore-scripts
COPY frontend/ ./
RUN npm run build
FROM nginx:1.30.9-alpine3.24@sha256:83cc137be6094da4a311e2882a048eb15d463ff06250f4c05dd611d27468bdce
# Apply Alpine BusyBox security fixes not yet in the upstream image. The build
# network intercepts TLS, so fetch over HTTP for this step only: apk still
# verifies every index signature against the image's bundled Alpine keys
# (never --allow-untrusted). The image keeps its HTTPS repository file.
USER 0:0
RUN sed 's#^https://#http://#' /etc/apk/repositories > /tmp/repositories \
 && apk upgrade --no-cache --repositories-file /tmp/repositories busybox busybox-binsh ssl_client \
 && rm /tmp/repositories
COPY frontend/nginx.conf /etc/nginx/nginx.conf
COPY --from=build /app/dist /usr/share/nginx/html
USER 101:101
EXPOSE 8080
