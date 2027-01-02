"""Sign-in and the record of consent."""

from fastapi import FastAPI
from starlette.middleware.sessions import SessionMiddleware

from learner_api import consents, profile, settings, sign_in
from learner_api.log_setup import set_up_logs

set_up_logs()
app = FastAPI(title="Learner API", docs_url=None)
app.add_middleware(SessionMiddleware, secret_key=settings.COOKIE_KEY, https_only=True, same_site="lax")
app.include_router(sign_in.router)
app.include_router(profile.router)
app.include_router(consents.router)
