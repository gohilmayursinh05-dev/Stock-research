"""CLI to ingest historical candles from Angel One SmartAPI into PostgreSQL."""

import argparse
import sys
from datetime import UTC, date, datetime

from stock_research.angelone import AngelOneClient
from stock_research.db import get_connection

# Maps our internal timeframe labels to Angel One's interval constants.
TIMEFRAME_TO_INTERVAL = {
    "1m": "ONE_MINUTE",
    "3m": "THREE_MINUTE",
    "5m": "FIVE_MINUTE",
    "10m": "TEN_MINUTE",
    "15m": "FIFTEEN_MINUTE",
    "30m": "THIRTY_MINUTE",
    "1h": "ONE_HOUR",
    "1d": "ONE_DAY",
}


def validate_candle(
    timestamp: str,
    open_price: float,
    high: float,
    low: float,
    close: float,
    volume: float,
) -> str | None:
    if high < low:
        return f"{timestamp}: high {high} is lower than low {low}"
    if open_price < low or open_price > high:
        return f"{timestamp}: open {open_price} is outside low/high range {low}-{high}"
    if close < low or close > high:
        return f"{timestamp}: close {close} is outside low/high range {low}-{high}"
    if volume < 0:
        return f"{timestamp}: volume {volume} is negative"
    return None


def ingest(
    trading_symbol: str,
    exchange: str,
    exchange_segment: str,
    timeframe: str,
    start: date,
    end: date,
) -> int:
    interval = TIMEFRAME_TO_INTERVAL.get(timeframe)
    if interval is None:
        raise ValueError(
            f"Unsupported timeframe {timeframe!r}. Use one of {sorted(TIMEFRAME_TO_INTERVAL)}."
        )

    client = AngelOneClient()
    symbol_token = client.find_symbol_token(trading_symbol, exchange_segment)
    candles = client.get_candle_data_range(exchange, symbol_token, interval, start, end)

    retrieved_at = datetime.now(UTC)
    rows = []
    skipped = []
    for timestamp, open_price, high, low, close, volume in candles:
        invalid_reason = validate_candle(timestamp, open_price, high, low, close, volume)
        if invalid_reason:
            skipped.append(invalid_reason)
            continue
        rows.append(
            (
                trading_symbol,
                timeframe,
                datetime.fromisoformat(timestamp).astimezone(UTC),
                open_price,
                high,
                low,
                close,
                volume,
                "angelone",
                retrieved_at,
            )
        )

    if skipped:
        preview = "; ".join(skipped[:10])
        if len(skipped) > 10:
            preview += f"; ... {len(skipped) - 10} more"
        print(
            f"WARNING: skipped {len(skipped)} invalid {timeframe} candle(s) for "
            f"{trading_symbol}: {preview}",
            file=sys.stderr,
        )

    with get_connection() as connection:
        with connection.cursor() as cursor:
            if rows:
                cursor.executemany(
                    """
                    INSERT INTO price_bars
                        (symbol, timeframe, bar_timestamp, open, high, low, close, volume, source, retrieved_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (symbol, timeframe, bar_timestamp) DO UPDATE SET
                        open = EXCLUDED.open, high = EXCLUDED.high, low = EXCLUDED.low,
                        close = EXCLUDED.close, volume = EXCLUDED.volume,
                        source = EXCLUDED.source,
                        retrieved_at = EXCLUDED.retrieved_at
                    """,
                    rows,
                )
        connection.commit()
    return len(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest Angel One historical candles.")
    parser.add_argument(
        "--symbol", required=True, help='Angel One trading symbol, e.g. "RELIANCE-EQ"'
    )
    parser.add_argument("--exchange", default="NSE", help='Exchange constant, e.g. "NSE"')
    parser.add_argument(
        "--exchange-segment",
        default="NSE",
        help='Instrument master exch_seg, e.g. "NSE" for NSE cash market equities',
    )
    parser.add_argument(
        "--timeframe",
        required=True,
        choices=sorted(TIMEFRAME_TO_INTERVAL),
        help="Candle timeframe",
    )
    parser.add_argument("--from-date", required=True, type=date.fromisoformat)
    parser.add_argument("--to-date", type=date.fromisoformat)
    args = parser.parse_args()
    end_date = args.to_date or datetime.now(UTC).date()
    count = ingest(
        args.symbol,
        args.exchange,
        args.exchange_segment,
        args.timeframe,
        args.from_date,
        end_date,
    )
    print(f"Upserted {count} {args.timeframe} bars for {args.symbol}.")


if __name__ == "__main__":
    main()
