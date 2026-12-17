FROM python:3.12.8-slim
WORKDIR /app
COPY services/forecast-service/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY infrapilot /app/infrapilot
RUN useradd --uid 10001 --create-home app && mkdir /models && chown app:app /models
USER 10001:10001
RUN python -m infrapilot.forecasting.model --output /models/model.joblib
EXPOSE 8000
CMD ["uvicorn", "infrapilot.forecasting.service:app", "--host", "0.0.0.0", "--port", "8000"]
