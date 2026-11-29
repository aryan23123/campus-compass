FROM python:3.14-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN apt-get update \
    && apt-get install --no-install-recommends -y tesseract-ocr tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN python -m pip install --upgrade pip \
    && python -m pip install -r requirements.txt

COPY . .

RUN DJANGO_DEBUG=0 \
    DJANGO_SECRET_KEY=collectstatic-build-only \
    python manage.py collectstatic --noinput

RUN useradd --create-home --uid 10001 campus \
    && chown -R campus:campus /app
USER campus

EXPOSE 10000

CMD ["sh", "-c", "python manage.py migrate --noinput && python manage.py seed_campus && exec gunicorn campus_compass.wsgi:application --bind 0.0.0.0:${PORT:-10000} --workers 1 --threads 4 --timeout 120"]
