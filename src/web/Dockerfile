FROM node:20-alpine AS builder

WORKDIR /build

COPY package.json ./
RUN npm install --no-audit --no-fund

COPY index.html vite.config.js ./
COPY src ./src
RUN npm run build

FROM nginx:1.27-alpine

ENV NGINX_ENVSUBST_FILTER=^API_
ENV API_UPSTREAM=http://host.docker.internal:5000

COPY --from=builder /build/dist /usr/share/nginx/html
COPY nginx.conf.template /etc/nginx/templates/default.conf.template

EXPOSE 8080

CMD ["nginx", "-g", "daemon off;"]
