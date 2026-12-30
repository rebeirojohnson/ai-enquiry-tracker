FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
# The React frontend serves the admin UI; Django's bundled admin assets are unused.
RUN pip install --no-cache-dir -r requirements.txt \
    && rm -rf /usr/local/lib/python*/site-packages/django/contrib/admin/static
COPY . .
RUN useradd --system --no-create-home tracker
USER tracker
EXPOSE 8000
CMD ["gunicorn", "tracker.wsgi:application", "--bind=0.0.0.0:8000", "--workers=2", "--threads=4", "--timeout=30"]
