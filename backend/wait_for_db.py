"""Wait for the configured database to accept connections before migrations."""

import os
import time

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django

django.setup()

from django.db import connection
from django.db.utils import OperationalError


for attempt in range(60):
    try:
        connection.ensure_connection()
        connection.close()
        print("Database connection is ready.", flush=True)
        break
    except OperationalError:
        if attempt == 59:
            raise
        print("Waiting for database connection...", flush=True)
        time.sleep(2)
