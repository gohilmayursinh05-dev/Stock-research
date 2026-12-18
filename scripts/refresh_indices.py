"""Refresh src/stock_research/stock_indices.py from official NSE index
constituent lists (niftyindices.com), validated against the cached Angel One
instrument master.

Usage:
    python scripts/refresh_indices.py

Requires data/angel_instruments.json to already be populated (run any
ingestion command once, or call AngelOneClient().load_instruments()) so
symbols can be validated before being written out.
"""

import csv
import io
import json
import sys
from pathlib import Path
from urllib.request import Request, urlopen

PROJECT_ROOT = Path(__file__).resolve().parents[1]
INSTRUMENTS_PATH = PROJECT_ROOT / "data" / "angel_instruments.json"
OUTPUT_PATH = PROJECT_ROOT / "src" / "stock_research" / "stock_indices.py"

# Maps our internal index name -> niftyindices.com constituent CSV filename.
INDEX_FILES = {
    "NIFTY50": "ind_nifty50list.csv",
    "NIFTY_NEXT_50": "ind_niftynext50list.csv",
    "NIFTY_BANK": "ind_niftybanklist.csv",
    "NIFTY_IT": "ind_niftyitlist.csv",
    "NIFTY_FMCG": "ind_niftyfmcglist.csv",
    "NIFTY_PHARMA": "ind_niftypharmalist.csv",
    "NIFTY_AUTO": "ind_niftyautolist.csv",
    "NIFTY_METAL": "ind_niftymetallist.csv",
    "NIFTY_REALTY": "ind_niftyrealtylist.csv",
    "NIFTY_ENERGY": "ind_niftyenergylist.csv",
    "NIFTY_FIN_SERVICE": "ind_niftyfinancelist.csv",
    "NIFTY_MIDCAP_150": "ind_niftymidcap150list.csv",
    "NIFTY_SMALLCAP_250": "ind_niftysmallcap250list.csv",
    "NIFTY_MEDIA": "ind_niftymedialist.csv",
    "NIFTY_PSU_BANK": "ind_niftypsubanklist.csv",
    "NIFTY_PVT_BANK": "ind_nifty_privatebanklist.csv",
    "NIFTY_HEALTHCARE_INDEX": "ind_niftyhealthcarelist.csv",
    "NIFTY_OIL_GAS": "ind_niftyoilgaslist.csv",
    "NIFTY_CONSUMER_DURABLES": "ind_niftyconsumerdurableslist.csv",
    "NIFTY_CHEMICALS": "ind_niftyChemicals_list.csv",
    "NIFTY_INFRASTRUCTURE": "ind_niftyinfralist.csv",
    "NIFTY_COMMODITIES": "ind_niftycommoditieslist.csv",
    "NIFTY_MNC": "ind_niftymnclist.csv",
    "NIFTY_CPSE": "ind_niftycpselist.csv",
}

BASE_URL = "https://www.niftyindices.com/IndexConstituent/"


def fetch_csv_symbols(filename: str) -> list[str]:
    request = Request(BASE_URL + filename, headers={"User-Agent": "Mozilla/5.0"})
    with urlopen(request, timeout=15) as response:
        text = response.read().decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    return [row["Symbol"].strip() for row in reader if row.get("Symbol")]


def load_nse_symbols() -> set[str]:
    if not INSTRUMENTS_PATH.exists():
        raise SystemExit(
            f"{INSTRUMENTS_PATH} not found. Run an ingestion command once first "
            "so the instrument master is cached."
        )
    instruments = json.loads(INSTRUMENTS_PATH.read_text(encoding="utf-8"))
    return {e["symbol"] for e in instruments if e.get("exch_seg") == "NSE"}


def build_indices() -> dict[str, list[str]]:
    nse_symbols = load_nse_symbols()
    resolved_by_index: dict[str, list[str]] = {}

    for index_name, filename in INDEX_FILES.items():
        raw_symbols = fetch_csv_symbols(filename)
        resolved = []
        unresolved = []
        for raw in raw_symbols:
            if raw.upper().startswith("DUMMY"):
                # niftyindices.com sometimes includes placeholder rows (e.g. during
                # corporate actions) that are not real tradable symbols.
                continue
            # Most NSE equities trade under the "-EQ" series; a few (often due to
            # surveillance/trade-to-trade restrictions) trade under "-BE" instead.
            for suffix in ("-EQ", "-BE"):
                candidate = f"{raw}{suffix}"
                if candidate in nse_symbols:
                    resolved.append(candidate)
                    break
            else:
                unresolved.append(raw)
        if unresolved:
            print(
                f"WARNING: {index_name} has {len(unresolved)} unresolved symbol(s): "
                f"{unresolved}. They were skipped; check for renames/demergers.",
                file=sys.stderr,
            )
        resolved_by_index[index_name] = resolved

    return resolved_by_index


def write_stock_indices(indices: dict[str, list[str]]) -> None:
    lines = [
        '"""Predefined stock-symbol groups (NSE indices) for bulk ingestion.',
        "",
        'Symbol lists use Angel One\'s trading-symbol format (e.g. "RELIANCE-EQ") and were',
        "validated against the cached instrument master (data/angel_instruments.json) and",
        "sourced from niftyindices.com's official index constituent files. Index",
        "constituents change periodically (rebalancing, renames, demergers); re-run",
        "scripts/refresh_indices.py (or re-fetch the CSVs) if symbols start failing to",
        'resolve.\n"""\n',
    ]

    for index_name, symbols in indices.items():
        lines.append(f"{index_name} = [")
        lines.extend(f'    "{symbol}",' for symbol in symbols)
        lines.append("]\n")

    lines.append("INDICES = {")
    lines.extend(f'    "{index_name}": {index_name},' for index_name in indices)
    lines.append("}")

    OUTPUT_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    indices = build_indices()
    write_stock_indices(indices)
    total = sum(len(symbols) for symbols in indices.values())
    print(f"Wrote {OUTPUT_PATH} with {len(indices)} indices, {total} total symbols.")


if __name__ == "__main__":
    main()
