import argparse
from datetime import UTC, date, datetime

from stock_research.db import get_connection
from stock_research.finnhub import FinnhubClient


def ingest(symbol: str, resolution: str, start: date, end: date) -> int:
    payload = FinnhubClient().stock_candles(symbol, resolution, start, end)
    retrieved_at = datetime.now(UTC)
    rows = [
        (
            symbol,
            resolution,
            datetime.fromtimestamp(timestamp, UTC),
            open_price,
            high,
            low,
            close,
            volume,
            "finnhub",
            retrieved_at,
        )
        for timestamp, open_price, high, low, close, volume in zip(
            payload["t"], payload["o"], payload["h"], payload["l"], payload["c"], payload["v"]
        )
    ]
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.executemany(
                """
                INSERT INTO price_bars
                    (symbol, timeframe, bar_timestamp, open, high, low, close, volume, source, retrieved_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (symbol, timeframe, bar_timestamp, source) DO UPDATE SET
                    open = EXCLUDED.open, high = EXCLUDED.high, low = EXCLUDED.low,
                    close = EXCLUDED.close, volume = EXCLUDED.volume,
                    retrieved_at = EXCLUDED.retrieved_at
                """,
                rows,
            )
        connection.commit()
    return len(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest Finnhub stock candles.")
    parser.add_argument("--symbol", required=True)
    parser.add_argument("--resolution", default="D")
    parser.add_argument("--from-date", required=True, type=date.fromisoformat)
    parser.add_argument("--to-date", type=date.fromisoformat)
    args = parser.parse_args()
    end_date = args.to_date or datetime.now(UTC).date()
    count = ingest(args.symbol, args.resolution, args.from_date, end_date)
    print(f"Upserted {count} {args.resolution} bars for {args.symbol}.")


if __name__ == "__main__":
    main()
