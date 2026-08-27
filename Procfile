web: python manage.py migrate --noinput && python manage.py collectstatic --noinput && gunicorn django_backend.wsgi:application --bind 0.0.0.0:$PORT --workers 2 --threads 2 --timeout 120
