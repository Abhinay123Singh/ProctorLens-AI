FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HOME=/home/app \
    PL_REQUIRE_EXACT_SOURCE=1

WORKDIR /app
COPY packages.txt requirements-dashboard.txt ./
COPY cloud/requirements.txt ./cloud/requirements.txt
RUN apt-get update \
    && xargs -r apt-get install -y --no-install-recommends < packages.txt \
    && rm -rf /var/lib/apt/lists/* \
    && python -m pip install --no-cache-dir --only-binary=:all: -r cloud/requirements.txt \
    && python -m pip check \
    && useradd --create-home --home-dir /home/app --uid 1000 app

COPY . .
USER 1000:1000
EXPOSE 7860
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s \
    CMD ["python", "-c", "from urllib.request import urlopen; assert urlopen('http://127.0.0.1:7860/_stcore/health', timeout=3).read().strip() == b'ok'"]
CMD ["python", "-m", "streamlit", "run", "cloud/app.py", "--server.address=0.0.0.0", "--server.port=7860"]
