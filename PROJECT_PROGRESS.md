# Stock Research Pipeline - Project Progress

Last updated: 2026-09-30

## 1. What we are building

We are building a local stock-research and swing-trading analysis system for the Indian stock market.

The goal is not automatic live trading yet. The goal is to build a decision-support system that can:

1. Collect reliable historical market data.
2. Maintain clean stock/index universe data.
3. Compute technical indicators and features.
4. Add fundamental data later.
5. Screen stocks for swing-trading opportunities.
6. Backtest strategies before using them manually.
7. Eventually support AI-assisted analysis over structured market data and selected text data.

Current primary market-data provider:

- Angel One SmartAPI

Current primary database:

- PostgreSQL running locally through Docker

Current main universe focus:

- NSE indices, especially:
  - `NIFTY_MIDCAP_150`
  - `NIFTY_SMALLCAP_250`
  - Sectoral/thematic NSE indices

Target trading style:

- Swing trading

Target useful timeframes:

- `5m` - entry timing / precise confirmation
- `15m` - short-term confirmation
- `1h` - intraday swing structure
- `1d` - main swing setup and trend
- `1w` - higher-timeframe structure, generated internally from daily candles

Angel One provides `5m`, `15m`, `1h`, and `1d` directly. Weekly candles should be generated from daily candles.

---

## 2. High-level architecture

Current architecture:

```text
Angel One SmartAPI
        |
        v
Python ingestion scripts
        |
        v
PostgreSQL
        |
        +--> price_bars
        +--> index_constituents
        +--> ingestion_runs
        +--> technical_features
        +--> fundamental_snapshots
        +--> backtest_runs
        +--> backtest_trades
```

Future architecture:

```text
Angel One / other providers
        |
        v
Raw + canonical market data
        |
        v
Technical feature pipeline
        |
        v
Screeners + backtesting engine
        |
        v
AI-assisted analysis / reports / alerts
```

For AI, PostgreSQL remains the main structured database. A vector layer may be added later using `pgvector` only for text-based data such as annual-report summaries, news, broker notes, or trading journal entries.

---

## 3. What is completed

### 3.1 Local project setup

Completed:

- Python project structure created.
- PostgreSQL Docker setup created.
- pgAdmin Docker setup created.
- `.env`-based configuration added.
- Database migration runner added.
- README setup instructions added.

Important note:

- `.env` contains secrets and should not be read/displayed by the assistant.

---

### 3.2 Angel One SmartAPI integration

Completed:

- Angel One login flow.
- TOTP-based authentication.
- JWT/feed token retrieval.
- Instrument master loading and local caching.
- Symbol-to-token lookup.
- Historical candle fetching.
- Date-range chunking based on Angel One limits.
- Request throttling.
- Retry handling for:
  - network errors
  - timeouts
  - non-JSON/empty gateway responses
  - rate-limit responses
- Adaptive chunk splitting for large historical requests.

Verified:

- Login works.
- Symbol lookup works.
- Historical candle API works.
- `RELIANCE-EQ` test candles returned successfully.

Known Angel One historical depth:

| Timeframe | Approx availability |
|---|---|
| `1d` | Very old; RELIANCE verified around 1988 onward |
| `1m` | Around 2017 onward |
| `5m` | Around 2017 onward |
| `15m` | Around 2017 onward |
| `1h` | Expected around 2017 onward |
| `1w` | Not directly available; generate from `1d` |

Angel One candle response fields:

```text
timestamp, open, high, low, close, volume
```

Angel One historical candle API does not provide open interest for current equity candle usage.

---

### 3.3 Database schema

Current tables:

| Table | Purpose |
|---|---|
| `instruments` | Symbol/instrument metadata |
| `price_bars` | Canonical OHLCV candle table |
| `ingestion_runs` | Audit log of ingestion jobs |
| `index_constituents` | Current NSE index membership |
| `fundamental_snapshots` | Planned point-in-time fundamental data |
| `technical_features` | Planned/precomputed indicator features |
| `backtest_runs` | Planned backtest execution summaries |
| `backtest_trades` | Planned individual simulated trades |
| `schema_migrations` | Applied migration tracking |

Important schema decisions already completed:

- `smc_signals` was intentionally not created for now.
- `price_bars` is now canonical across providers.
- Duplicate candles from different sources are no longer allowed.
- Current `price_bars` primary key:

```text
(symbol, timeframe, bar_timestamp)
```

This means the same stock/timeframe/datetime candle can exist only once.

---

### 3.4 Data integrity

Completed:

- Negative volume is rejected by DB constraint.
- Ingestion now skips invalid provider candles instead of failing the whole job.
- Invalid candle checks include:
  - negative volume
  - `high < low`
  - open outside low/high
  - close outside low/high
- Duplicate candle ingest uses upsert, not duplicate insert.

Current behavior:

- If a candle already exists, it is updated.
- If one invalid candle appears, only that candle is skipped.
- Valid candles in the same batch continue.

---

### 3.5 Bulk ingestion

Completed:

- Bulk ingestion CLI created.
- Supports:
  - one symbol
  - comma-separated symbols
  - symbols file
  - predefined index name
  - multiple timeframes
- Each symbol/timeframe job runs independently.
- Failures are logged without stopping the whole batch.
- Console timestamps display in IST.
- DB timestamps remain UTC.

Example:

```powershell
.\.venv\Scripts\python.exe -m stock_research.bulk_ingest_angelone --index NIFTY_MIDCAP_150 --timeframe 5m --from-date 2026-09-21 --delay-seconds 2
```

---

### 3.6 NSE index universe

Completed:

- NSE index constituent refresh script created.
- Index data is fetched from niftyindices.com official CSVs.
- Symbols are validated against Angel One instrument master.
- `-EQ` and `-BE` symbol handling added.
- `DUMMY` placeholder symbols skipped.
- Index membership is mirrored into DB through `index_constituents`.

Current index coverage:

- 24 NSE indices
- 860 index constituent rows in DB

Includes:

- `NIFTY50`
- `NIFTY_NEXT_50`
- `NIFTY_MIDCAP_150`
- `NIFTY_SMALLCAP_250`
- `NIFTY_BANK`
- `NIFTY_PVT_BANK`
- `NIFTY_PSU_BANK`
- `NIFTY_IT`
- `NIFTY_FMCG`
- `NIFTY_PHARMA`
- `NIFTY_HEALTHCARE_INDEX`
- `NIFTY_AUTO`
- `NIFTY_METAL`
- `NIFTY_REALTY`
- `NIFTY_ENERGY`
- `NIFTY_OIL_GAS`
- `NIFTY_FIN_SERVICE`
- `NIFTY_MEDIA`
- `NIFTY_CONSUMER_DURABLES`
- `NIFTY_CHEMICALS`
- `NIFTY_INFRASTRUCTURE`
- `NIFTY_COMMODITIES`
- `NIFTY_MNC`
- `NIFTY_CPSE`

---

### 3.7 Current loaded data

As of this document:

```text
price_bars rows: 23,691,192
index_constituents rows: 860
ingestion_runs rows: 502
```

Current `price_bars` rows by timeframe:

| Timeframe | Rows |
|---|---:|
| `5m` | 23,690,662 |
| `15m` | 400 |
| `1d` | 130 |

Current storage:

```text
price_bars total size: about 6 GB
```

Important observation:

- Most collected data is currently `5m`.
- `15m`, `1h`, `1d`, and future `1w` need proper collection/generation.

---

## 4. What remains to build

### 4.1 Price table redesign

Current discussion:

- We want to target mostly:
  - `5m`
  - `15m`
  - `1h`
  - `1d`
  - `1w`

Recommended next design:

- Keep one logical `price_bars` table.
- Physically separate data using PostgreSQL partitions by timeframe.

Proposed partitions:

```text
price_bars_5m
price_bars_15m
price_bars_1h
price_bars_1d
price_bars_1w
```

Recommended primary key for partitioned design:

```text
(timeframe, symbol, bar_timestamp)
```

Remaining decisions:

- Whether to keep `open_interest` in `price_bars`.
- Whether to migrate existing 23M rows now or later.
- Whether to drop duplicate old index `idx_price_bars_symbol_time`.
- Whether to add analytics index `(timeframe, bar_timestamp, symbol)`.

---

### 4.2 Weekly candle generation

Angel One does not directly provide weekly candles.

Need to build:

- Generate `1w` candles from `1d`.

Weekly aggregation rules:

```text
weekly open   = first daily open of week
weekly high   = max daily high of week
weekly low    = min daily low of week
weekly close  = last daily close of week
weekly volume = sum daily volume
```

---

### 4.3 Complete target timeframe data

Need to collect or generate:

- `5m` - mostly collected for key universes
- `15m` - needs full collection
- `1h` - needs full collection
- `1d` - needs full collection
- `1w` - generate from `1d`

Recommended collection order:

1. Complete missing `5m` symbols.
2. Collect `1d` for all target universe.
3. Generate `1w`.
4. Collect `1h`.
5. Collect `15m`.

---

### 4.4 Improve ingestion audit logging

Current `ingestion_runs` table logs symbol/timeframe jobs.

Need to improve:

- Chunk-level logging.
- Timeout count.
- Rate-limit count.
- Invalid/skipped candle count.
- Last successful chunk.
- Resume support from last failed chunk.

Potential new table:

```text
ingestion_errors
```

Suggested fields:

```text
id
ingestion_run_id
symbol
timeframe
chunk_from
chunk_to
error_type
error_message
retry_count
occurred_at
```

---

### 4.5 Improve instruments table

Current `instruments` table is underused.

Need to populate and improve:

```text
symbol
exchange
symbol_token
name
isin
sector
industry
market_cap_category
lot_size
tick_size
listing_date
active
source
created_at
updated_at
```

Uses:

- Faster symbol/token lookup.
- Better sector screening.
- Better universe metadata.
- Avoid depending only on raw cached JSON files.

---

### 4.6 Index membership history

Current `index_constituents` stores current membership only.

For proper historical backtesting, we eventually need:

```text
index_constituents_history
```

Suggested fields:

```text
index_name
symbol
effective_from
effective_to
is_current
source
updated_at
```

Purpose:

- Avoid look-ahead bias in historical backtesting.
- Know which stocks were actually in an index at a past date.

---

### 4.7 Technical feature pipeline

Need to build indicator computation.

Initial indicators:

- EMA 20
- EMA 50
- EMA 200
- RSI 14
- ATR 14
- ADX
- MACD
- VWAP
- Volume SMA 20
- Relative volume
- 20-day high/low
- 52-week high/low
- Breakout flags

Need to decide feature storage approach:

Option A:

- Existing long/narrow `technical_features`

Option B:

- Wide tables per useful timeframe, e.g.:
  - `technical_features_5m`
  - `technical_features_15m`
  - `technical_features_1h`
  - `technical_features_1d`
  - `technical_features_1w`

Recommendation:

- Use wide tables for common production indicators.
- Keep long/narrow table only for experimental/custom indicators.

---

### 4.8 Fundamental data pipeline

Need to build:

- Fundamental data source decision.
- Fundamental ingestion.
- Point-in-time storage.

Important:

- Use `available_to_market_date` to avoid look-ahead bias.

Potential fields:

```text
pe_ratio
pb_ratio
eps
book_value
revenue
net_profit
sales_growth_yoy
profit_growth_yoy
debt_to_equity
roe
operating_margin
net_margin
market_cap
promoter_holding
fii_holding
dii_holding
pledged_promoter_holding
```

---

### 4.9 Screening engine

Need to build stock screeners.

Initial screener ideas:

- Trend continuation:
  - price above 200 EMA
  - 20 EMA above 50 EMA
  - pullback near 20 EMA
- Breakout:
  - close above 20-day/50-day high
  - volume above average
- Momentum:
  - RSI crossing above 40/50
  - ADX confirms trend strength
- Multi-timeframe alignment:
  - weekly trend up
  - daily setup
  - 1h/15m entry confirmation
- Relative strength:
  - stock outperforming index
  - sector outperforming market

---

### 4.10 Backtesting engine

Need to build:

- Strategy definition interface.
- Backtest runner.
- Trade simulator.
- Slippage/fees assumptions.
- Position sizing.
- Risk management.
- Result metrics.

Metrics:

```text
total trades
win rate
average win/loss
expectancy
max drawdown
total return
CAGR
Sharpe ratio
profit factor
average holding period
```

---

### 4.11 AI-assisted analysis

Later stage.

AI should use PostgreSQL structured data first.

Potential features:

- Ask questions over DB:
  - "Which stocks in NIFTY_MIDCAP_150 are above 200 EMA and near 20 EMA?"
  - "Show high-volume breakouts today."
  - "Find stocks with weekly uptrend and daily pullback."
- Generate daily market summary.
- Explain why a stock appears in a screener.
- Summarize backtest results.

Optional future vector support:

- Use `pgvector` for text data only:
  - annual report summaries
  - earnings call transcripts
  - news summaries
  - trading journal

---

## 5. Suggested build phases from here

### Phase 1 - Database structure cleanup

Goal:

- Improve `price_bars` for long-term use.

Tasks:

- Decide partitioned `price_bars` design.
- Create safe migration plan.
- Remove duplicate index if appropriate.
- Add analytics index.
- Add useful views:
  - latest bars
  - latest 5m bars
  - latest daily bars
  - index universe joins

---

### Phase 2 - Complete market data foundation

Goal:

- Make target timeframe data complete and reliable.

Tasks:

- Finish `5m` missing data.
- Collect `15m`, `1h`, and `1d`.
- Generate `1w` from `1d`.
- Add ingestion error tracking and resume support.

---

### Phase 3 - Technical indicators

Goal:

- Precompute indicators for fast screening.

Tasks:

- Choose wide vs long technical feature storage.
- Build feature generation CLI.
- Compute initial indicators.
- Add validation checks.

---

### Phase 4 - Screeners

Goal:

- Find swing-trading candidates.

Tasks:

- Build first screeners.
- Store screener outputs.
- Add ranking/scoring.
- Generate daily watchlist.

---

### Phase 5 - Backtesting

Goal:

- Validate strategies before manual trading.

Tasks:

- Build backtest engine.
- Use `backtest_runs` and `backtest_trades`.
- Add costs/slippage.
- Generate performance reports.

---

### Phase 6 - AI/reporting layer

Goal:

- Make the system easier to query and understand.

Tasks:

- Add SQL views/functions for AI-friendly querying.
- Add report generation.
- Add optional text/vector layer later.

---

## 6. Immediate next recommended step

Next best step:

```text
Finalize the improved price_bars design.
```

Decision needed:

```text
Use PostgreSQL partitioning by timeframe:
5m, 15m, 1h, 1d, 1w
```

If approved, the next implementation should be:

1. Create a safe migration plan.
2. Create new partitioned table.
3. Copy and validate existing data.
4. Swap table names only after validation.
5. Keep old table temporarily as backup.

Do not directly drop the current 23M-row table without a validated migration.

