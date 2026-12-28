FROM python:3.12-slim

# Failure isolation: the solve image contains the application and its
# pinned permissive dependencies only. Tests, solution patches,
# checkpoints, and audit material are never copied into this image, so
# a solver process cannot read the grader even with full shell access.
WORKDIR /workspace
COPY requirements.txt /workspace/requirements.txt
RUN pip install --no-cache-dir -r /workspace/requirements.txt
COPY environment /workspace/environment
RUN useradd --create-home courier && chown -R courier:courier /workspace
USER courier
ENV PYTHONPATH=/workspace/environment
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --retries=5 \
  CMD python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health')"
CMD ["uvicorn", "app.api:fastapi_app", "--host", "0.0.0.0", "--port", "8000"]
