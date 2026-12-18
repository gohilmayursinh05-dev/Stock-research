"""Bulk CLI: ingest Angel One historical candles for many symbols and/or many
timeframes in a single run.

Symbol selection (exactly one of):
  --symbol SYM              a single trading symbol, e.g. RELIANCE-EQ
  --symbols SYM1,SYM2,...   a comma-separated list of trading symbols
  --symbols-file PATH       a text file with one trading symbol per line
  --index NIFTY50           a predefined named group of symbols (see stock_indices.py)

Timeframe selection:
  --timeframe 1d 15m 1m     one or more timeframes (space-separated); each
                            symbol is ingested once per timeframe listed

Each (symbol, timeframe) job runs independently: a failure on one job is
logged and does not stop the rest of the batch. Every job is recorded in the
ingestion_runs table for auditing.
"""

import argparse
import time
from datetime import UTC, date, datetime, timedelta, timezone

from stock_research.db import get_connection
from stock_research.ingest_angelone import TIMEFRAME_TO_INTERVAL, ingest
from stock_research.stock_indices import INDICES

# India Standard Time (UTC+5:30) is used only for console display; all
# database timestamps (started_at/completed_at) remain UTC.
IST = timezone(timedelta(hours=5, minutes=30))


def resolve_symbols(args: argparse.Namespace) -> list[str]:
    if args.symbol:
        return [args.symbol]
    if args.symbols:
        return [s.strip() for s in args.symbols.split(",") if s.strip()]
    if args.symbols_file:
        with open(args.symbols_file, encoding="utf-8") as handle:
            return [line.strip() for line in handle if line.strip()]
    if args.index:
        try:
            return INDICES[args.index]
        except KeyError:
            raise SystemExit(
                f"Unknown index {args.index!r}. Available: {sorted(INDICES)}"
            ) from None
    raise SystemExit("One of --symbol, --symbols, --symbols-file, --index is required.")


def record_ingestion_run(
    symbol: str,
    timeframe: str,
    started_at: datetime,
    completed_at: datetime,
    requested_from: date,
    requested_to: date,
    rows_written: int,
    status: str,
    error_message: str | None,
) -> None:
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO ingestion_runs
                    (symbol, timeframe, source, started_at, completed_at,
                     requested_from, requested_to, rows_written, api_requests_made, status, error_message)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    symbol,
                    timeframe,
                    "angelone",
                    started_at,
                    completed_at,
                    requested_from,
                    requested_to,
                    rows_written,
                    0,
                    status,
                    error_message,
                ),
            )
        connection.commit()


def run_bulk_ingest(
    symbols: list[str],
    timeframes: list[str],
    exchange: str,
    exchange_segment: str,
    start: date,
    end: date,
    delay_seconds: float,
) -> None:
    total_jobs = len(symbols) * len(timeframes)
    print(f"Starting bulk ingestion: {len(symbols)} symbol(s) x {len(timeframes)} timeframe(s) = {total_jobs} job(s)")

    succeeded = 0
    failed: list[tuple[str, str, str]] = []

    for symbol in symbols:
        for timeframe in timeframes:
            started_at = datetime.now(UTC)
            print(
                f"[{started_at.astimezone(IST):%H:%M:%S} IST] {symbol} {timeframe}: "
                f"fetching {start} to {end}..."
            )
            try:
                rows = ingest(symbol, exchange, exchange_segment, timeframe, start, end)
            except Exception as exc:  # noqa: BLE001 - isolate failures per job
                completed_at = datetime.now(UTC)
                record_ingestion_run(
                    symbol, timeframe, started_at, completed_at, start, end, 0, "failed", str(exc)
                )
                failed.append((symbol, timeframe, str(exc)))
                print(f"  FAILED: {exc}")
            else:
                completed_at = datetime.now(UTC)
                record_ingestion_run(
                    symbol, timeframe, started_at, completed_at, start, end, rows, "success", None
                )
                succeeded += 1
                print(f"  OK: upserted {rows} bars")
            if delay_seconds:
                time.sleep(delay_seconds)

    print(f"\nBulk ingestion complete: {succeeded}/{total_jobs} jobs succeeded.")
    if failed:
        print(f"{len(failed)} job(s) failed:")
        for symbol, timeframe, error in failed:
            print(f"  {symbol} {timeframe}: {error}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Bulk-ingest Angel One historical candles.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--symbol", help='A single trading symbol, e.g. "RELIANCE-EQ"')
    group.add_argument("--symbols", help='Comma-separated trading symbols, e.g. "RELIANCE-EQ,TCS-EQ"')
    group.add_argument("--symbols-file", help="Path to a text file with one trading symbol per line")
    group.add_argument("--index", help=f"Predefined symbol group. Available: {sorted(INDICES)}")

    parser.add_argument(
        "--timeframe",
        nargs="+",
        required=True,
        choices=sorted(TIMEFRAME_TO_INTERVAL),
        help="One or more candle timeframes to fetch for each symbol",
    )
    parser.add_argument("--exchange", default="NSE", help='Exchange constant, e.g. "NSE"')
    parser.add_argument(
        "--exchange-segment",
        default="NSE",
        help='Instrument master exch_seg, e.g. "NSE" for NSE cash market equities',
    )
    parser.add_argument("--from-date", required=True, type=date.fromisoformat)
    parser.add_argument("--to-date", type=date.fromisoformat)
    parser.add_argument(
        "--delay-seconds",
        type=float,
        default=0.5,
        help="Pause between jobs, on top of the client's built-in rate limiting",
    )
    args = parser.parse_args()

    symbols = resolve_symbols(args)
    end_date = args.to_date or datetime.now(UTC).date()

    run_bulk_ingest(
        symbols,
        args.timeframe,
        args.exchange,
        args.exchange_segment,
        args.from_date,
        end_date,
        args.delay_seconds,
    )


if __name__ == "__main__":
    main()
