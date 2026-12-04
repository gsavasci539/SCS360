FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN printf '%s\n' 'pip==26.3 --hash=sha256:f3b60b20ffaadd4415ed7957212a38ac63fa4c5fa375bd0f4a797777940fad13' \
    | python -m pip install --no-cache-dir --require-hashes -r /dev/stdin \
    && python -m pip install --no-cache-dir -r requirements.txt
COPY . .
RUN useradd --create-home appuser && mkdir -p /app/uploads /app/private_uploads && chown -R appuser:appuser /app
USER appuser
EXPOSE 5006
CMD ["python", "scripts/start_server.py"]
