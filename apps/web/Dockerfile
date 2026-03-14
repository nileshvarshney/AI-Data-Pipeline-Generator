FROM node:20-alpine

WORKDIR /workspace

COPY package.json /workspace/package.json
COPY apps/web/package.json /workspace/apps/web/package.json
COPY packages/ui/package.json /workspace/packages/ui/package.json
COPY packages/config-eslint/package.json /workspace/packages/config-eslint/package.json

RUN npm install

COPY . /workspace

WORKDIR /workspace/apps/web

EXPOSE 3000

CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0", "--port", "3000"]
