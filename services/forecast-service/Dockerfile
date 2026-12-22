FROM python:3.12.16-slim-trixie@sha256:d348349087e79cfc52b4a3eda389c62ff9cee8f71f01cafb9e0f4e3e7eb70c14
WORKDIR /app
RUN apt-get update && apt-get install --only-upgrade --no-install-recommends -y libc6 libc-bin libssl3t64 openssl openssl-provider-legacy libzstd1 login.defs passwd && rm -rf /var/lib/apt/lists/*
COPY services/forecast-service/requirements.txt /app/requirements.txt
COPY requirements-lock.txt /app/constraints.txt
RUN pip install --no-cache-dir -r requirements.txt -c constraints.txt
COPY infrapilot /app/infrapilot
RUN useradd --uid 10001 --create-home app && mkdir /models && chown app:app /models
USER 10001:10001
# Train at build time from committed telemetry observed on the local platform
# (scripts/verification/collect_training_series.py), not the synthetic series.
COPY config/training/observed-periodic.csv /app/training/observed-periodic.csv
RUN python -m infrapilot.forecasting.model --input-csv /app/training/observed-periodic.csv --sample-seconds 10 --horizon-steps 3 --output /models/model.joblib
EXPOSE 8000
CMD ["uvicorn", "infrapilot.forecasting.service:app", "--host", "0.0.0.0", "--port", "8000"]
