# Learner API

Sign-in and the record of consent for the learner app of Vidya Online Academy. The pages of the learner app call it.

| Address | What it does |
|---|---|
| `POST /api/sign-in` | Sends a code to the e-mail of the learner |
| `POST /api/sign-in/code` | Checks the code and signs in |
| `GET /api/learners/me` | The name and the e-mail of the signed-in learner |
| `GET /api/consents` | What the signed-in learner agreed to |
| `POST /api/consents` | Records a consent, with the version of the notice and the time |
| `POST /api/consents/withdraw` | Takes a consent back |

A consent that was taken back stays in the table with its date. It is the proof of what was agreed and when.

## Run it on your computer

```
cp .env.example .env
uvicorn learner_api.main:app --port 8100
```

## Tests

```
pytest
```
