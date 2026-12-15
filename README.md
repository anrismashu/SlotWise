# SlotWise

Multi-business booking API (courts, rooms, stylists) built with Django, DRF and PostgreSQL.
No double bookings: overlapping bookings are rejected by a PostgreSQL **exclusion constraint**,
verified by a 20-thread concurrency test.

## Run locally
    docker compose up --build        # API + Postgres on http://localhost:8000
    docker compose exec web python manage.py seed_demo
Swagger UI: /api/docs/   Admin (business owners): /admin/

## Tests
    pip install -r requirements.txt && pytest
