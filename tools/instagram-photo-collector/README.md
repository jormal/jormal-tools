# instagram-photo-collector

Collect photos from a target Instagram account for an inclusive ISO 8601 date
range and save them with chronologically sortable filenames.

## Configuration

Copy `.env.example` to `.env` and fill in the Instagram credentials:

```dotenv
IG_USERNAME=
IG_PASSWORD=
```

Shell environment variables with the same names take precedence over `.env`
values. Credentials are never accepted as CLI arguments.

## Usage

```bash
./tools.py instagram-photo-collector \
  --account jormal \
  --from 2026-01-01T00:00:00Z \
  --to 2026-05-01T00:00:00Z \
  --out ./out \
  --quality original
```

The output directory must already exist. Supported quality values are
`original` and `low`.

