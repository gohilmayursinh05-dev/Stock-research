-- Extends the initial schema with:
--   * Data-quality and lookup improvements on instruments, price_bars, ingestion_runs.
--   * New tables for fundamentals, technical indicators, and backtesting.
-- smc_signals is intentionally NOT included yet (deferred by user request).

-- ---------------------------------------------------------------------------
-- instruments: composite key + richer metadata
-- ---------------------------------------------------------------------------
ALTER TABLE instruments DROP CONSTRAINT IF EXISTS instruments_pkey;
ALTER TABLE instruments ADD PRIMARY KEY (symbol, exchange);

ALTER TABLE instruments ADD COLUMN IF NOT EXISTS symbol_token TEXT;
ALTER TABLE instruments ADD COLUMN IF NOT EXISTS sector TEXT;
ALTER TABLE instruments ADD COLUMN IF NOT EXISTS industry TEXT;
ALTER TABLE instruments ADD COLUMN IF NOT EXISTS market_cap_category TEXT;
ALTER TABLE instruments ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW();

ALTER TABLE instruments
    ADD CONSTRAINT chk_instruments_market_cap_category
    CHECK (market_cap_category IS NULL OR market_cap_category IN ('large', 'mid', 'small'));

-- ---------------------------------------------------------------------------
-- price_bars: bounded precision, open interest, and data-integrity checks
-- ---------------------------------------------------------------------------
ALTER TABLE price_bars ALTER COLUMN open TYPE NUMERIC(14, 4);
ALTER TABLE price_bars ALTER COLUMN high TYPE NUMERIC(14, 4);
ALTER TABLE price_bars ALTER COLUMN low TYPE NUMERIC(14, 4);
ALTER TABLE price_bars ALTER COLUMN close TYPE NUMERIC(14, 4);
ALTER TABLE price_bars ALTER COLUMN volume TYPE NUMERIC(20, 0);

ALTER TABLE price_bars ADD COLUMN IF NOT EXISTS open_interest NUMERIC(20, 0);

ALTER TABLE price_bars ADD CONSTRAINT chk_price_bars_high_low CHECK (high >= low);
ALTER TABLE price_bars ADD CONSTRAINT chk_price_bars_open_range CHECK (open BETWEEN low AND high);
ALTER TABLE price_bars ADD CONSTRAINT chk_price_bars_close_range CHECK (close BETWEEN low AND high);
ALTER TABLE price_bars ADD CONSTRAINT chk_price_bars_volume_nonneg CHECK (volume >= 0);

-- ---------------------------------------------------------------------------
-- ingestion_runs: record the requested range and API call cost per run
-- ---------------------------------------------------------------------------
ALTER TABLE ingestion_runs ADD COLUMN IF NOT EXISTS requested_from DATE;
ALTER TABLE ingestion_runs ADD COLUMN IF NOT EXISTS requested_to DATE;
ALTER TABLE ingestion_runs ADD COLUMN IF NOT EXISTS api_requests_made INTEGER NOT NULL DEFAULT 0;

ALTER TABLE ingestion_runs
    ADD CONSTRAINT chk_ingestion_runs_status
    CHECK (status IN ('success', 'failed', 'partial'));

-- ---------------------------------------------------------------------------
-- fundamental_snapshots: point-in-time fundamentals (no look-ahead bias)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS fundamental_snapshots (
    symbol TEXT NOT NULL,
    as_of_date DATE NOT NULL,
    available_to_market_date DATE NOT NULL,
    pe_ratio NUMERIC(12, 4),
    eps NUMERIC(14, 4),
    revenue NUMERIC(20, 2),
    net_profit NUMERIC(20, 2),
    debt_to_equity NUMERIC(10, 4),
    roe NUMERIC(10, 4),
    market_cap NUMERIC(20, 2),
    source TEXT NOT NULL,
    retrieved_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (symbol, as_of_date, source)
);

-- Backtests must filter on available_to_market_date, not as_of_date, to avoid look-ahead bias.
CREATE INDEX IF NOT EXISTS idx_fundamental_snapshots_available_date
    ON fundamental_snapshots (symbol, available_to_market_date);

-- ---------------------------------------------------------------------------
-- technical_features: precomputed indicator values (long/narrow format)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS technical_features (
    symbol TEXT NOT NULL,
    timeframe TEXT NOT NULL,
    bar_timestamp TIMESTAMPTZ NOT NULL,
    feature_name TEXT NOT NULL,
    feature_value NUMERIC(20, 6) NOT NULL,
    computed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (symbol, timeframe, bar_timestamp, feature_name)
);

CREATE INDEX IF NOT EXISTS idx_technical_features_lookup
    ON technical_features (symbol, timeframe, feature_name, bar_timestamp);

-- ---------------------------------------------------------------------------
-- backtest_runs: one row per backtest execution
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS backtest_runs (
    id BIGSERIAL PRIMARY KEY,
    strategy_name TEXT NOT NULL,
    parameters JSONB NOT NULL DEFAULT '{}'::jsonb,
    symbol_universe JSONB NOT NULL DEFAULT '[]'::jsonb,
    date_from DATE NOT NULL,
    date_to DATE NOT NULL,
    initial_capital NUMERIC(18, 2) NOT NULL,
    total_trades INTEGER NOT NULL DEFAULT 0,
    win_rate NUMERIC(6, 4),
    total_return_pct NUMERIC(10, 4),
    max_drawdown_pct NUMERIC(10, 4),
    sharpe_ratio NUMERIC(10, 4),
    cost_assumptions JSONB NOT NULL DEFAULT '{}'::jsonb,
    notes TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ---------------------------------------------------------------------------
-- backtest_trades: individual simulated trades produced by a backtest run
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS backtest_trades (
    id BIGSERIAL PRIMARY KEY,
    backtest_run_id BIGINT NOT NULL REFERENCES backtest_runs (id) ON DELETE CASCADE,
    symbol TEXT NOT NULL,
    direction TEXT NOT NULL CHECK (direction IN ('long', 'short')),
    entry_time TIMESTAMPTZ NOT NULL,
    exit_time TIMESTAMPTZ,
    entry_price NUMERIC(14, 4) NOT NULL,
    exit_price NUMERIC(14, 4),
    quantity NUMERIC(14, 4) NOT NULL,
    pnl NUMERIC(18, 2),
    pnl_pct NUMERIC(10, 4),
    exit_reason TEXT
);

CREATE INDEX IF NOT EXISTS idx_backtest_trades_run ON backtest_trades (backtest_run_id);
CREATE INDEX IF NOT EXISTS idx_backtest_trades_symbol_time ON backtest_trades (symbol, entry_time);
