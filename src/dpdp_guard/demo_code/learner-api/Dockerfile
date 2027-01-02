FROM python:3.12-slim
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY learner_api ./learner_api
USER nobody
CMD ["uvicorn", "learner_api.main:app", "--host", "0.0.0.0", "--port", "8100"]
