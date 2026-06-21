# mini-RAG

## Project Overview

`mini-RAG` is a lightweight Retrieval-Augmented Generation (RAG) application built with FastAPI. It enables document ingestion, chunking, indexing into a vector search store, and question answering using generative LLM backends. The project supports multiple embeddings and generation providers, asynchronous task execution with Celery, and pluggable vector database backends.

## Key Features

- Upload plain text and PDF files for project-based document ingestion
- Process files into retrievable text chunks using configurable chunking and overlap
- Persist extracted chunks in PostgreSQL and optionally index them into a vector store
- Support vector search and RAG answer generation through semantic retrieval
- Pluggable LLM providers: OpenAI and Cohere
- Pluggable vector DB providers: PGVector and Qdrant
- Asynchronous background processing with Celery and task idempotency management
- Built-in Prometheus metrics endpoint for API monitoring

## Tech Stack

- Python 3.8+
- FastAPI for the HTTP API
- Celery for background task processing
- PostgreSQL for metadata and chunk persistence
- Redis for Celery result backend
- RabbitMQ for Celery task broker
- PGVector or Qdrant for vector search storage
- OpenAI and Cohere as optional LLM providers
- SQLAlchemy + asyncpg for async database access
- LangChain utilities for document loading and text splitting

## Prerequisites

Install these locally before running the project:

- Python 3.8 or later
- PostgreSQL database
- RabbitMQ broker
- Redis server
- Optional: Qdrant if using `QDRANT` vector backend
- Git (optional, for cloning the repo)

## Installation & Setup

1. Clone the repository:

```bash
git clone <repository-url>
cd rag
```

2. Create and activate a Python environment:

```bash
python -m venv .venv
source .venv/bin/activate
```

3. Install dependencies:

```bash
pip install -r src/requirements.txt
```

4. Copy the environment example file:

```bash
cp src/.env.example .env
```

5. Update `.env` with your local service credentials and backend selection.
   - Set PostgreSQL credentials: `POSTGRES_USERNAME`, `POSTGRES_PASSWORD`, `POSTGRES_HOSTNAME`, `POSTGRES_PORT`, `POSTGRES_MAIN_DATABASE`
   - Set Celery broker and result backend URLs
   - Set LLM provider API keys and model IDs
   - Choose `VECTOR_DB_BACKEND` as `PGVECTOR` or `QDRANT`

6. Initialize your PostgreSQL schema and run migrations if needed.
   - The project includes Alembic migration scripts under `src/models/db_schemes/minirag/alembic/`

## Running the Project Locally

### Start the FastAPI application

```bash
uvicorn src.main:app --reload --host 0.0.0.0 --port 8000
```

### Start a Celery worker

```bash
celery -A src.celery_app.celery_app worker --loglevel=info
```

### (Optional) Start Celery beat for scheduled maintenance

```bash
celery -A src.celery_app.celery_app beat --loglevel=info
```

## API Documentation

### Base Endpoint

- `GET /api/v1`
  - Returns a simple health/info message with application name and version.

### Data Endpoints

- `POST /api/v1/data/upload/{project_id}`
  - Uploads a file to a project.
  - Request type: `multipart/form-data`
  - Parameters:
    - `project_id` path parameter
    - `file` upload field
  - Response includes `file_id` and success message.

- `POST /api/v1/data/process/{project_id}`
  - Sends a file processing task to Celery.
  - Body schema (`ProcessRequest`):

```json
{
  "file_id": "<file_id>",
  "chunk_size": 100,
  "overlap_size": 20,
  "do_reset": 0
}
```

- `POST /api/v1/data/process-and-push/{project_id}`
  - Starts the file processing and vector indexing workflow in the background.
  - Body schema is the same as `/process/{project_id}`.

### NLP / Vector Search Endpoints

- `POST /api/v1/nlp/index/push/{project_id}`
  - Indexes already processed text chunks into the configured vector store.
  - Body schema (`PushRequest`):

```json
{
  "do_reset": 0
}
```

- `GET /api/v1/nlp/index/info/{project_id}`
  - Retrieves vector collection metadata for the project.

- `POST /api/v1/nlp/index/search/{project_id}`
  - Performs semantic search over the project collection.
  - Body schema (`SearchRequest`):

```json
{
  "text": "What is the main topic?",
  "limit": 5
}
```

- `POST /api/v1/nlp/index/answer/{project_id}`
  - Executes RAG question answering using retrieved context and the configured generation model.
  - Body schema is the same as `/index/search/{project_id}`.

## Notes

- File uploads accept plain text and PDF content types by default.
- Project data is organized by `project_id` and stored under local project directories.
- The `.env.example` file includes default configuration values and backend options.
- For production deployment, secure API keys and service credentials, and run the app behind a reverse proxy.

## License

This project is provided under the terms of the repository license.
