FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    TWIGGY_DB=/data/twiggy.sqlite3 \
    LLM_QUOTA_ENABLED=1 \
    PORT=8000

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && groupadd --gid 10001 twiggy \
    && useradd --uid 10001 --gid twiggy --no-create-home twiggy \
    && mkdir -p /data \
    && chown twiggy:twiggy /data

COPY backend/ ./backend/
COPY frontend/ ./frontend/
COPY ["DATA SETS/twiggy_genie_v1/restaurants.json", "DATA SETS/twiggy_genie_v1/dishes.json", "./DATA SETS/twiggy_genie_v1/"]

USER twiggy
EXPOSE 8000
VOLUME ["/data"]
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 CMD python -c "import urllib.request,os; urllib.request.urlopen('http://127.0.0.1:'+os.environ.get('PORT','8000')+'/health',timeout=3).close()"
CMD ["sh","-c","exec python -m uvicorn backend.asgi:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
