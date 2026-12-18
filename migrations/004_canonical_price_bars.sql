-- Make price_bars canonical across data providers.
--
-- Previously, source was part of the primary key, allowing the same
-- (symbol, timeframe, bar_timestamp) candle to be stored once per provider.
-- The project now treats price_bars as the canonical candle table, so a candle
-- can exist only once regardless of source.

DELETE FROM price_bars p
USING (
    SELECT
        ctid,
        ROW_NUMBER() OVER (
            PARTITION BY symbol, timeframe, bar_timestamp
            ORDER BY
                CASE WHEN source = 'angelone' THEN 0 ELSE 1 END,
                retrieved_at DESC
        ) AS row_number
    FROM price_bars
) ranked
WHERE p.ctid = ranked.ctid
  AND ranked.row_number > 1;

ALTER TABLE price_bars DROP CONSTRAINT IF EXISTS price_bars_pkey;
ALTER TABLE price_bars ADD PRIMARY KEY (symbol, timeframe, bar_timestamp);
