FROM python:3.12.16-slim-trixie@sha256:d348349087e79cfc52b4a3eda389c62ff9cee8f71f01cafb9e0f4e3e7eb70c14
WORKDIR /app
RUN apt-get update && apt-get install --only-upgrade --no-install-recommends -y libc6 libc-bin libssl3t64 openssl openssl-provider-legacy libzstd1 login.defs passwd && rm -rf /var/lib/apt/lists/*
COPY requirements-runtime.txt /app/requirements.txt
COPY requirements-lock.txt /app/constraints.txt
RUN pip install --no-cache-dir -r requirements.txt -c constraints.txt
COPY infrapilot /app/infrapilot
COPY config /app/config
USER 10001:10001
EXPOSE 8000
CMD ["uvicorn", "infrapilot.api:app", "--host", "0.0.0.0", "--port", "8000"]
