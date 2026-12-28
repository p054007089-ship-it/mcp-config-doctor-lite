FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY *.py ./
USER nobody
CMD ["python3", "/app/mcp_doctor_lite_server.py"]
