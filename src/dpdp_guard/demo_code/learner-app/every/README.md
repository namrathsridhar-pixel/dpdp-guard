# Learner app

The web app of Vidya Online Academy. Learners find a course, register, pay the course fee and collect their certificate.

| Folder | What is in it |
|---|---|
| `web/` | The pages, in React |
| `api/` | The server of the app, in Python (FastAPI) |
| `jobs/` | What runs every night |
| `tests/` | Tests of the server |

Sign-in and the record of consent are in a second repository, the **Learner API**. The pages call it under `/api/`.

## Run it on your computer

```
cp .env.example .env
docker compose up
```

Then open http://localhost:5173.

## Tests

```
pytest
cd web && npm test
```
