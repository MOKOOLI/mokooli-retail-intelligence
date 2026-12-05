FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8501 \
    CUSTOMERS=10000 \
    GENERATE_DEMO_DATA=true

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --uid 10001 --create-home --shell /usr/sbin/nologin appuser

COPY pyproject.toml README.md ./
COPY src ./src
COPY sql ./sql
COPY docs ./docs
COPY .streamlit ./.streamlit

RUN python -m pip install --upgrade pip \
    && python -m pip install .

RUN mkdir -p data/raw data/lake reports/figures models \
    && chown -R appuser:appuser /app

USER appuser

EXPOSE 8501

HEALTHCHECK --interval=30s --timeout=5s --start-period=90s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8501/_stcore/health', timeout=3)" || exit 1

CMD ["sh", "-c", "if [ \"$GENERATE_DEMO_DATA\" = \"true\" ] && [ ! -f reports/metrics.json ]; then python -m mokooli.pipeline --customers \"$CUSTOMERS\" --no-figures; fi; exec streamlit run src/mokooli/dashboard_app.py --server.address=0.0.0.0 --server.port=\"$PORT\""]
