FROM node:22-slim AS web
WORKDIR /web
COPY web/package*.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

FROM python:3.13-slim
WORKDIR /app
COPY . .
RUN pip install --no-cache-dir -e ".[llm]"
COPY --from=web /web/dist web/dist
RUN useradd --create-home app && mkdir /data && chown app /data
USER app
ENV REVIEWGRAPH_DB=/data/reviews.db
EXPOSE 8000
CMD ["uvicorn", "reviewgraph.api:app", "--host", "0.0.0.0", "--port", "8000"]
