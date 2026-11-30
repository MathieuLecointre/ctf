# ==========================================
# Stage 1 : Build de l'application Vue 3 / Vite
# ==========================================
FROM node:20-alpine AS builder

WORKDIR /app

# Installation des dépendances
COPY package*.json ./
RUN npm ci

# Injection des variables d'environnement au moment du build Vite
ARG VITE_API_BASE_URL=https://api.ctf.upjv.local/api
ARG VITE_WS_URL=wss://api.ctf.upjv.local/ws

ENV VITE_API_BASE_URL=$VITE_API_BASE_URL
ENV VITE_WS_URL=$VITE_WS_URL

# Copie du code source et génération du bundle de production
COPY . .
RUN npm run build

# ==========================================
# Stage 2 : Serveur Web Production Nginx
# ==========================================
FROM nginx:alpine AS production

# Suppression de la config par défaut et copie de la config SPA CTF UPJV
COPY nginx.conf /etc/nginx/conf.d/default.conf

# Copie des fichiers statiques compilés depuis le builder
COPY --from=builder /app/dist /usr/share/nginx/html

EXPOSE 80

CMD ["nginx", "-g", "daemon off;"]
