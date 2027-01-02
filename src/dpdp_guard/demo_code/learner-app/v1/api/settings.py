"""Settings of the learner app. They come from the environment."""

import os

DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite://")
COOKIE_KEY = os.environ.get("COOKIE_KEY", "")
PAYMENT_PAGE = os.environ.get("PAYMENT_PAGE", "https://pay.example/checkout")
SMS_URL = os.environ.get("SMS_URL", "https://sms.example/send")
SMS_API_KEY = "a8f3k29dk3mf92kd83jf0slq83jfn2ks"
