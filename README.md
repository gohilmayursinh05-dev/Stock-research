# Stock Research Pipeline

Cross-platform local stock-research pipeline for Indian-market swing trading.

## Initial scope

- Angel One SmartAPI historical candle ingestion (primary provider: free, 1m-1d
  intervals, documented rate limits)
- Finnhub data ingestion (optional; candle access requires a paid/entitled plan)
- PostgreSQL storage running in Docker
- Multi-timeframe OHLCV schema
- Reproducible configuration on Windows and Linux

No live trading or automatic order execution is included.

## Prerequisites

- Python 3.11+
- Docker Desktop on Windows, or Docker Engine and Compose on Linux
- An active Angel One trading/demat account with TOTP enabled, and a SmartAPI
  app created at https://smartapi.angelone.in (see below)

## Setup

Windows PowerShell:

```powershell
Copy-Item .env.example .env
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[dev]"
docker compose up -d postgres
python -m stock_research.db init
```

Linux/macOS:

```bash
cp .env.example .env
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -e ".[dev]"
docker compose up -d postgres
python -m stock_research.db init
```

Set `FINNHUB_API_KEY` in `.env`, then run:

```bash
python -m stock_research.ingest --symbol RELIANCE.NS --resolution D --from-date 2024-01-01
```

Finnhub authentication uses the `X-Finnhub-Token` header. If quotes work but
candle ingestion returns HTTP 403, the account does not have access to that
candle endpoint or market entitlement; this is a provider-plan issue, not a
database failure.

## Angel One SmartAPI setup

1. Enable TOTP on your Angel One account via the "Enable TOTP" link at
   https://smartapi.angelone.in, and add the base32 secret to an
   authenticator app.
2. Log in to https://smartapi.angelone.in with your Angel One client code and
   PIN, then go to "My Apps" and create a new app. The Redirect URL can be any
   valid HTTPS placeholder (e.g. `https://www.myapp.com`) since this project
   authenticates directly via `loginByPassword`, not the publisher-login
   redirect flow. Primary Static IP is required; use your current public IP
   (check with `curl ifconfig.me` or `Invoke-WebRequest ifconfig.me`). If your
   ISP assigns a dynamic IP, update this field whenever API calls start
   failing with an IP-related error.
3. Copy the generated **API Key** into `ANGEL_API_KEY` in `.env`.
4. Set `ANGEL_CLIENT_CODE` (your Angel One client code) and `ANGEL_PASSWORD`
   (your trading PIN).
5. Set `ANGEL_TOTP_SECRET` to the base32 secret from step 1 (not a 6-digit
   code); the client generates fresh TOTP codes automatically via `pyotp`.
6. Run an ingestion, for example:

```bash
python -m stock_research.ingest_angelone --symbol RELIANCE-EQ --timeframe 1d --from-date 2016-01-01
python -m stock_research.ingest_angelone --symbol RELIANCE-EQ --timeframe 15m --from-date 2022-01-01
```

Notes:

- `--symbol` must match Angel One's trading symbol format (e.g. `RELIANCE-EQ`,
  not `RELIANCE.NS`). Symbol tokens are resolved from the daily instrument
  master file, cached locally under `data/` for 24 hours.
- The client automatically chunks requests to respect Angel One's per-request
  day limits (e.g. 30 days for 1-minute candles, 2000 days for daily candles)
  and throttles requests to stay under the 3 requests/second historical-data
  rate limit.
- The Angel One session expires at midnight; re-run the command to get a
  fresh login if you see an authentication error the next day.

## Database schema

Schema is applied via SQL files in `migrations/`, run in filename order by
`python -m stock_research.db init`. Each file is tracked in a
`schema_migrations` table so it only applies once, even if you re-run `init`.

- `001_initial.sql` — `instruments`, `price_bars`, `ingestion_runs`.
- `002_extended_schema.sql` — adds richer metadata/constraints to the initial
  tables and creates `fundamental_snapshots`, `technical_features`,
  `backtest_runs`, `backtest_trades`.
- `003_index_constituents.sql` — creates `index_constituents`.
- `004_canonical_price_bars.sql` — makes `price_bars` canonical across data
  providers by changing its primary key to `(symbol, timeframe, bar_timestamp)`.

Current tables:

| Table | Purpose |
| --- | --- |
| `instruments` | Symbol master (symbol + exchange, sector, market cap category, etc.) |
| `price_bars` | Canonical OHLCV candles; primary data table, keyed on (symbol, timeframe, bar_timestamp), so the same candle cannot be inserted again from a different source |
| `ingestion_runs` | Audit log of ingestion jobs (not yet written to by ingestion code) |
| `fundamental_snapshots` | Point-in-time fundamentals, keyed by `available_to_market_date` to avoid look-ahead bias in backtests |
| `technical_features` | Precomputed indicator values, one row per (symbol, timeframe, bar_timestamp, feature_name) |
| `backtest_runs` | One row per backtest execution, with strategy parameters and summary metrics |
| `backtest_trades` | Individual simulated trades belonging to a `backtest_runs` row |
| `index_constituents` | Which symbols belong to which NSE index (e.g. `NIFTY50`, `NIFTY_BANK`); mirrors `stock_indices.py` in the database, kept in sync via `scripts/sync_index_constituents.py` |

`smc_signals` (Smart Money Concepts signal detection) is deliberately not yet
created; it will be added once SMC rule detection is implemented.

To add further schema changes, create a new `NNN_description.sql` file in
`migrations/` rather than editing existing migration files, and re-run
`python -m stock_research.db init`.

## Bulk ingestion

`bulk_ingest_angelone.py` ingests many symbols and/or many timeframes in one
run, on top of the single-symbol `ingest_angelone.py`. Choose exactly one
symbol source:

```bash
# Single symbol
python -m stock_research.bulk_ingest_angelone --symbol RELIANCE-EQ --timeframe 1d --from-date 2016-01-01

# Explicit list
python -m stock_research.bulk_ingest_angelone --symbols "RELIANCE-EQ,TCS-EQ,INFY-EQ" --timeframe 1d 15m --from-date 2020-01-01

# File with one symbol per line
python -m stock_research.bulk_ingest_angelone --symbols-file watchlist.txt --timeframe 1d --from-date 2020-01-01

# Predefined index (see stock_indices.py for all available names)
python -m stock_research.bulk_ingest_angelone --index NIFTY50 --timeframe 1d --from-date 2016-01-01
```

`--timeframe` accepts one or more values (space-separated); each symbol is
ingested once per timeframe listed. Each (symbol, timeframe) job is isolated —
a failure on one does not stop the rest of the batch — and every job is
recorded in `ingestion_runs` (status, rows written, requested date range,
error message if any) for auditing. Use `--delay-seconds` to add extra
pacing between jobs on top of the client's built-in rate limiting.

Provider candles that violate database integrity rules (for example negative
volume, `high < low`, or open/close outside the low-high range) are skipped
with a console warning instead of failing the whole symbol/timeframe job.

### Available NSE indices

`stock_indices.py` currently defines 24 NSE indices (860 symbols total),
sourced from niftyindices.com's official constituent lists and validated
against the cached Angel One instrument master:

Broad market:
`NIFTY50`, `NIFTY_NEXT_50`, `NIFTY_MIDCAP_150`, `NIFTY_SMALLCAP_250`.

Sectoral/thematic:
`NIFTY_BANK`, `NIFTY_PVT_BANK`, `NIFTY_PSU_BANK`, `NIFTY_IT`, `NIFTY_FMCG`,
`NIFTY_PHARMA`, `NIFTY_HEALTHCARE_INDEX`, `NIFTY_AUTO`, `NIFTY_METAL`,
`NIFTY_REALTY`, `NIFTY_ENERGY`, `NIFTY_OIL_GAS`, `NIFTY_FIN_SERVICE`,
`NIFTY_MEDIA`, `NIFTY_CONSUMER_DURABLES`, `NIFTY_CHEMICALS`,
`NIFTY_INFRASTRUCTURE`, `NIFTY_COMMODITIES`, `NIFTY_MNC`, `NIFTY_CPSE`.

This covers all NSE sectoral indices in the "Sectoral Indices" catalogue plus
the major thematic sector-proxy indices (Oil & Gas, Consumer Durables,
Chemicals, Infrastructure, Commodities, MNC, CPSE) from the "Thematic
Indices" catalogue. Some overlap exists by design (e.g. a stock can appear in
both a sector index and `NIFTY_COMMODITIES`).

Index constituents change over time (rebalancing, renames, demergers — e.g.
Tata Motors demerged into `TMCV-EQ` in 2024/2025). Re-run
`python scripts/refresh_indices.py` periodically to re-fetch the latest
official constituent lists and regenerate `stock_indices.py`; it validates
every symbol against the cached instrument master and warns about any that
fail to resolve instead of silently including stale symbols.

Index membership is also mirrored in the database (`index_constituents`
table) so screening/backtesting queries can join against it directly instead
of importing `stock_indices.py`. After regenerating `stock_indices.py`, run:

```bash
python scripts/sync_index_constituents.py
```

This is idempotent: it adds newly-included symbols, removes symbols that
fell out of an index, and leaves unchanged symbols untouched.

## Configuration

The application reads `.env` through `pydantic-settings`. Use `127.0.0.1` (not
`localhost`) in `DATABASE_URL` when Python runs on the host — on some Windows
setups, `localhost` resolves to an IPv6 address first and the connection
hangs indefinitely. Use the service name `postgres` when the application
later runs inside Docker Compose.

## Safety

The database port is bound to localhost only. Do not expose PostgreSQL or API
keys publicly. Validate data timestamps and provider limitations before using
any result for a trading decision.
