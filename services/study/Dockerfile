FROM node:22-alpine

WORKDIR /app
COPY package.json package-lock.json* ./
RUN npm install --omit=dev
COPY tsconfig.json ./
COPY migrations ./migrations
COPY src ./src

EXPOSE 3001
CMD ["node", "--experimental-strip-types", "src/server.ts"]
