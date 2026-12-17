# Sample "edtech" API with deliberately seeded DPDP issues (synthetic data only).
import hashlib
import logging

from fastapi import FastAPI

app = FastAPI()
log = logging.getLogger("app")

DB_PASSWORD = "Pr0d-Xq9!vT7#kLm2@wZ4"
api_key = "a8f3k29dk3mf92kd83jf0slq83jfn2ks"  # seeded secret

TEST_AADHAAR = "4987 5632 1010"  # seeded: checksum-valid Aadhaar
TEST_PAN = "ABCPE1234F"           # seeded: valid-format PAN


@app.post("/students")
def create_student(student_name: str, dob: str, guardian_name: str, parent_email: str,
                   mobile_no: str, aadhaar_number: str, school_name: str):
    log.info(f"Registering student {student_name} aadhaar={aadhaar_number} mobile={mobile_no}")
    password_hash = hashlib.md5(dob.encode()).hexdigest()
    return {"ok": True, "hash": password_hash}


@app.get("/students/{student_id}")
def get_student(student_id: int):
    return {"id": student_id}


def notify(user):
    logger = logging.getLogger("notify")
    logger.info(
        "Sending OTP to %s",
        user.phone_number,
    )
