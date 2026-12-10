#!/usr/bin/env python3
"""Scrape lawmaker profiles and export to CSV.

Usage:
    python -m scripts.scrape_profiles [--details] [--cache .cache]

Writes data/csv/profiles_house.csv and data/csv/profiles_senate.csv.
"""

import argparse
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from maine_monitor.http import Fetcher
from maine_monitor.profiles import (
    scrape_house_profiles,
    scrape_senate_profiles,
    profiles_to_dicts,
)


def write_csv(rows: list[dict], path: Path) -> None:
    if not rows:
        print(f"  No data for {path.name}")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    print(f"  {path.name}: {len(rows)} rows")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--details", action="store_true",
                        help="Fetch individual detail pages (slower, more data)")
    parser.add_argument("--cache", default=".cache",
                        help="Cache directory (default: .cache)")
    args = parser.parse_args()

    cache_dir = ROOT / args.cache
    fetcher = Fetcher(cache_dir=cache_dir)
    out_dir = ROOT / "data" / "csv"

    print("Scraping House profiles...")
    house = scrape_house_profiles(fetcher, include_details=args.details)
    active_house = [p for p in house if p.status != "former"]
    print(f"  Found {len(active_house)} active House members ({len(house)} total)")

    print("Scraping Senate profiles...")
    senate = scrape_senate_profiles(fetcher, include_details=args.details)
    print(f"  Found {len(senate)} senators")

    print("\nWriting CSVs...")
    write_csv(profiles_to_dicts(active_house), out_dir / "profiles_house.csv")
    write_csv(profiles_to_dicts(senate), out_dir / "profiles_senate.csv")

    all_profiles = active_house + senate
    write_csv(profiles_to_dicts(all_profiles), out_dir / "profiles_all.csv")

    print(f"\nDone: {len(all_profiles)} total profiles")


if __name__ == "__main__":
    main()
