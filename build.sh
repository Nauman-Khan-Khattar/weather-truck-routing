#!/usr/bin/env bash
# Build step for hosting (Render, Railway and similar).
set -o errexit
pip install -r requirements.txt
python manage.py collectstatic --noinput
python manage.py migrate --noinput
python manage.py load_cities
