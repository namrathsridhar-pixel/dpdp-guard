"""Where the log goes and how long it stays."""

import logging
from logging.handlers import TimedRotatingFileHandler

LOG_RETENTION_DAYS = 365  # Rule 6(1)(e) of the DPDP Rules asks for one year


def set_up_logs(path: str = "learner-app.log"):
    handler = TimedRotatingFileHandler(path, when="D", interval=1, backupCount=LOG_RETENTION_DAYS, delay=True)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[handler])
