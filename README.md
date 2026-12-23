# VECOSSS Site

Flask backend and frontend for the VECOSSS project website, FELIX API, account OTP authentication, messenger API, project catalog, and desktop admin client.

## Local development

1. Create a virtual environment and install server dependencies:

   ```bash
   python -m venv .venv
   # Windows: .venv\Scripts\activate
   # Linux/macOS: source .venv/bin/activate
   pip install -r requirements.txt
   ```

2. Copy `.env.example` to `.env` and set a private `SECRET_KEY` and `ADMIN_TOKEN`.
3. Run `python app.py` and open `http://127.0.0.1:5000`.

The local default database is SQLite. Hosted production uses PostgreSQL.

## Render deployment

Create a PostgreSQL database and a Python Web Service connected to this private repository.

- Build command: `pip install -r requirements.txt`
- Start command: `gunicorn --workers 1 --threads 4 --timeout 120 app:app`
- Set these environment variables on the Web Service:
  - `APP_ENV=production`
  - `SECRET_KEY` — a long random secret, unique to this deployment
  - `ADMIN_TOKEN` — a separate long random admin token
  - `DATABASE_URL` — Render PostgreSQL **internal** connection string
  - `GMAIL_USER` and `GMAIL_APP_PASSWORD` — required for email OTP login
  - `SUPABASE_URL` and `SUPABASE_SERVICE_KEY` — only if the Android client needs the optional Supabase integration

The app initializes the SQLAlchemy and messenger tables when the service starts. A failed database connection should stop startup rather than silently run without data.

### Persistent file storage

For production, configure an S3-compatible bucket (Cloudflare R2 is supported) with:

- `S3_ENDPOINT_URL`
- `S3_ACCESS_KEY_ID`
- `S3_SECRET_ACCESS_KEY`
- `S3_BUCKET`
- `S3_REGION=auto`

Without these variables uploads use local disk. On an ephemeral host that local storage can be lost during restarts or redeploys, so do not use local fallback for production files you need to keep.

### Import existing SQLite data (one time)

Do not commit `portfolio.db` or `chat.db`. Keep the original files locally. After the Render service has started once and created its tables, run from a trusted local machine with the Render PostgreSQL connection string in `DATABASE_URL`:

```bash
python -m pip install psycopg2-binary
python migrate_legacy_data.py --portfolio path/to/portfolio.db --chat path/to/chat.db
```

Run the import only once against an empty target database. The importer skips conflicting rows; it is not a bidirectional sync tool. Verify counts before moving production traffic.

## Desktop admin

Install `admin-requirements.txt`, then set:

- `VECOSSS_API_URL=https://YOUR-RENDER-SERVICE.onrender.com`
- `VECOSSS_ADMIN_TOKEN` to the same `ADMIN_TOKEN` configured on Render

Then run `python admin.py`. Do not put the token in Git or share it in screenshots.

## Security notes

- Never commit `.env`, `env.txt`, database files, OTP files, or admin tokens.
- Rotate any credentials that were previously committed, even if the repository was private.
- OTP codes are stored as keyed hashes, expire after 10 minutes, and allow at most five verification attempts. Requests for a new code are rate-limited per email.
- The server does not return OTP codes in API responses or print them to logs.
