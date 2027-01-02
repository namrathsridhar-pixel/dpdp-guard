"""The server of the learner app."""

from fastapi import FastAPI
from starlette.middleware.sessions import SessionMiddleware

from api import settings
from api.log_setup import set_up_logs
from api.routes import certificates, courses, enrolments, learners, my_data

set_up_logs()
app = FastAPI(title="Learner app", docs_url=None)
app.add_middleware(SessionMiddleware, secret_key=settings.COOKIE_KEY, https_only=True, same_site="lax")

for part in (courses, learners, enrolments, certificates, my_data):
    app.include_router(part.router)


@app.get("/app/health")
def health():
    return {"ok": True}
