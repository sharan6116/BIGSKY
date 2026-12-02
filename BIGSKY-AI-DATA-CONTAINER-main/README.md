# BIGSKY AI DATA CONTAINER

A containerized, full-stack cloud file storage and metadata management platform powered by **NGINX**, **FastAPI**, **Boto3**, **Argon2id**, **SQLite**, and **MinIO S3-compatible object storage**.

---

## Architecture Overview

| Service | Technology | Port | Purpose |
| :--- | :--- | :--- | :--- |
| `frontend` | HTML5, CSS3, JS, NGINX | `3000` | Responsive landing page, auth pages, dashboard UI, and `/api/*` reverse proxy |
| `backend` | Python, FastAPI, Boto3, Argon2 | `8000` | REST API, JWT authentication with logout revocation, SQLite metadata/activity logs, MinIO client |
| `minio` | MinIO Object Storage | `9000` (API), `9001` (Console) | Persistent S3-compatible object storage engine |

---

## Project Structure

```text
bigsky-ai-data-container/
├── backend/
│   ├── auth.py             # Argon2id password hashing, JWT creation, token revocation
│   ├── database.py         # SQLite schema & activity logging helpers
│   ├── main.py             # FastAPI REST endpoints & Swagger UI
│   ├── models.py           # Pydantic validation & response schemas
│   ├── storage.py          # Boto3 MinIO S3 client & bucket lifecycle
│   ├── requirements.txt
│   └── Dockerfile
├── frontend/
│   ├── assets/logo.svg     # Custom SVG brand mark
│   ├── css/styles.css      # Navy/white + blue/purple glassmorphism design system
│   ├── js/
│   │   ├── api.js          # Fetch & XHR upload-progress API client
│   │   ├── auth.js         # Signup & login handlers
│   │   ├── dashboard.js    # Overview, My Files, Upload, Recent, Metadata, Settings, Logout
│   │   └── landing.js      # Landing navigation & session awareness
│   ├── index.html          # Landing page
│   ├── login.html          # User login page
│   ├── signup.html         # User registration page
│   ├── dashboard.html      # Main cloud dashboard
│   ├── nginx.conf          # Static hosting + /api/ reverse proxy
│   └── Dockerfile
├── docker-compose.yml
├── .env.example
└── README.md
```

---

## Quick Start with Docker Compose

### 1. Prerequisites
- [Docker Desktop](https://www.docker.com/products/docker-desktop/) (with Docker Compose v2)

### 2. Configure Environment (Optional)
Copy `.env.example` to `.env` and customize secrets if desired (defaults are provided in `docker-compose.yml` for immediate startup):

```bash
cp .env.example .env
```

### 3. Build and Start All Containers

```bash
docker compose up --build -d
```

### 4. Access the Platform
- **Web Application (Frontend):** [http://localhost:3000](http://localhost:3000)
- **FastAPI Swagger Docs:** [http://localhost:8000/docs](http://localhost:8000/docs)
- **MinIO Admin Console:** [http://localhost:9001](http://localhost:9001) (default credentials: `minioadmin` / `minioadmin123`)
- **MinIO S3 API Endpoint:** [http://localhost:9000](http://localhost:9000)

### 5. Stop Containers

```bash
docker compose down
```
To also remove persistent volumes (`minio_data`, `backend_data`):
```bash
docker compose down -v
```

---

## REST API Endpoints

| Method | Endpoint | Description | Auth Required |
| :--- | :--- | :--- | :--- |
| `GET` | `/health` | Database and MinIO readiness check | No |
| `POST` | `/auth/signup` | Register a new user with Argon2id hashing | No |
| `POST` | `/auth/login` | Authenticate via email or username | No |
| `POST` | `/auth/logout` | Revoke active JWT token on server | Yes |
| `GET` | `/auth/me` | Retrieve current user profile | Yes |
| `PUT` | `/auth/password` | Change account password | Yes |
| `POST` | `/files/upload` | Upload one or more files to MinIO | Yes |
| `GET` | `/files` | List user's files with search, filter, and sorting | Yes |
| `GET` | `/files/{file_id}` | Retrieve DB + live MinIO `head_object` metadata | Yes |
| `GET` | `/files/{file_id}/download` | Stream original file from MinIO (supports `?inline=true` preview) | Yes |
| `DELETE` | `/files/{file_id}` | Delete object from MinIO and SQLite | Yes |
| `GET` | `/dashboard/stats` | Dynamic storage stats, type distribution, and activity logs | Yes |
