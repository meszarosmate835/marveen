FROM python:3.12.13-slim-bookworm@sha256:4766d8b510c428e595d74b9cc5bbb2fae8e26316fffb4adc89908d79aacd58a2
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY marveen_coordinator ./marveen_coordinator
RUN chmod -R a+rX /app/marveen_coordinator
USER 10001:10001
EXPOSE 8000
CMD ["uvicorn", "marveen_coordinator.server:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-proxy-headers"]
