#!/usr/bin/env bash
# Render runs this on every deploy. Each step is idempotent.
set -o errexit

pip install -r requirements.txt
python manage.py collectstatic --no-input
python manage.py migrate
python manage.py seed_policies
