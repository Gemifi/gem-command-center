FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV HOST=0.0.0.0
ENV PORT=8080

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --requirement requirements.txt

COPY . .

RUN useradd --create-home --uid 10001 commandcenter \
    && mkdir -p /app/data \
    && chown -R commandcenter:commandcenter /app

USER commandcenter

EXPOSE 8080
CMD ["python3", "dashboard/server.py", "--no-open"]
