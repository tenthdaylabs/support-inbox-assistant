# Support inbox assistant in a container. Nothing is ever sent from it.
#   docker compose up            (uses ./workspace if it has a settings.yaml, else the demo)
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 SIA_DATA=/data
WORKDIR /src
COPY pyproject.toml README.md LICENSE ./
COPY support_inbox ./support_inbox
RUN pip install --no-cache-dir . && useradd --create-home app && mkdir -p /data /workspace && chown app /data /workspace
USER app
WORKDIR /workspace
EXPOSE 8000
CMD ["sh", "-c", "if [ -f /workspace/settings.yaml ]; then exec support-inbox serve /workspace --host 0.0.0.0 --no-browser; else exec support-inbox demo --host 0.0.0.0 --no-browser; fi"]
