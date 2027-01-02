"""The jobs of the night: python -m jobs.schedule"""

from apscheduler.schedulers.blocking import BlockingScheduler

from api.log_setup import set_up_logs
from jobs.close_finished import close_finished_courses

scheduler = BlockingScheduler(timezone="Asia/Kolkata")
scheduler.add_job(close_finished_courses, "cron", hour=1, minute=30)

if __name__ == "__main__":
    set_up_logs("jobs.log")
    scheduler.start()
