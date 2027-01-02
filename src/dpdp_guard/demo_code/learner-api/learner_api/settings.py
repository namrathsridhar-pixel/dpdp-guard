"""Settings of the Learner API. They come from the environment."""

import os

DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite://")
COOKIE_KEY = os.environ.get("COOKIE_KEY", "")
MAIL_HOST = os.environ.get("MAIL_HOST", "localhost")
