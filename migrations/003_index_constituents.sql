-- Tracks which symbols belong to which NSE index (e.g. NIFTY50, NIFTY_BANK),
-- mirroring src/stock_research/stock_indices.py in the database so
-- screening/backtesting queries can join against index membership directly.
-- Populated/refreshed by scripts/sync_index_constituents.py, not written to
-- by ingestion code.
CREATE TABLE IF NOT EXISTS index_constituents (
    index_name TEXT NOT NULL,
    symbol TEXT NOT NULL,
    added_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (index_name, symbol)
);

CREATE INDEX IF NOT EXISTS idx_index_constituents_symbol
    ON index_constituents (symbol);
