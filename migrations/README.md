# Database migrations

- `001_initial_schema.sql`: original six-table schema.
- `002_nonprofit_support.sql`: nonprofit views and cancellation-account foreign key.
- `003_one_pending_request.sql`: one pending request per delegate per listing.

Run manually in order, once per database. Neon already has 001–003.
Keep sample inserts separate. Add future schema changes as new numbered files.
