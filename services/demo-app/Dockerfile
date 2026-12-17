FROM python:3.12.8-slim
WORKDIR /app
COPY requirements-runtime.txt /app/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY infrapilot /app/infrapilot
USER 10001:10001
EXPOSE 8000
CMD ["uvicorn", "infrapilot.demo:app", "--host", "0.0.0.0", "--port", "8000"]
