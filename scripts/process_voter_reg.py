#!/usr/bin/env python3
"""Process voter registration Excel into district-level summaries.

Source: E&R 3.7.26 ACTIVE After Inactivation Process.xlsx
Columns: COUNTY, MUNICIPALITY, W/P, CG, SS, SR, CC, D, G, L, R, U, TOTAL

Output: data/csv/voter_registration_by_district.csv
  chamber, district, town, dem, green, libertarian, rep, unenrolled, total
"""

import csv
from collections import defaultdict
from pathlib import Path

try:
    import openpyxl
except ImportError:
    print("pip install openpyxl")
    raise

ROOT = Path(__file__).resolve().parent.parent
XLSX = ROOT / "E&R 3.7.26 ACTIVE After Inactivation Process.xlsx"

def int_or_0(val):
    try:
        return int(val)
    except (TypeError, ValueError):
        return 0

def title_town(name):
    if not name:
        return ""
    return name.strip().title()

def main():
    wb = openpyxl.load_workbook(XLSX, data_only=True)
    ws = wb.active

    # {(chamber, district, town): {dem, green, lib, rep, unenrolled}}
    house_data = defaultdict(lambda: {"dem": 0, "green": 0, "libertarian": 0, "rep": 0, "unenrolled": 0, "total": 0})
    senate_data = defaultdict(lambda: {"dem": 0, "green": 0, "libertarian": 0, "rep": 0, "unenrolled": 0, "total": 0})

    for row in ws.iter_rows(min_row=2, values_only=True):
        county, town, wp, cg, ss, sr, cc, d, g, l, r, u, total, *_ = list(row) + [None]*5

        town_name = title_town(town)
        if not town_name:
            continue

        senate_dist = int_or_0(ss)
        house_dist = int_or_0(sr)

        vals = {
            "dem": int_or_0(d),
            "green": int_or_0(g),
            "libertarian": int_or_0(l),
            "rep": int_or_0(r),
            "unenrolled": int_or_0(u),
            "total": int_or_0(total),
        }

        if senate_dist > 0:
            key = (senate_dist, town_name)
            for k, v in vals.items():
                senate_data[key][k] += v

        if house_dist > 0:
            key = (house_dist, town_name)
            for k, v in vals.items():
                house_data[key][k] += v

    rows = []

    for (dist, town), counts in sorted(senate_data.items()):
        rows.append({
            "chamber": "Senate",
            "district": dist,
            "town": town,
            **counts,
        })

    for (dist, town), counts in sorted(house_data.items()):
        rows.append({
            "chamber": "House",
            "district": dist,
            "town": town,
            **counts,
        })

    # Also create district summaries (totals across towns)
    district_totals = defaultdict(lambda: {"dem": 0, "green": 0, "libertarian": 0, "rep": 0, "unenrolled": 0, "total": 0})
    for row in rows:
        key = (row["chamber"], row["district"])
        for k in ["dem", "green", "libertarian", "rep", "unenrolled", "total"]:
            district_totals[key][k] += row[k]

    # Write town-level
    out_towns = ROOT / "data" / "csv" / "voter_registration_by_district.csv"
    fields = ["chamber", "district", "town", "dem", "green", "libertarian", "rep", "unenrolled", "total"]
    with open(out_towns, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)

    # Write district summaries
    out_summary = ROOT / "data" / "csv" / "voter_registration_district_summary.csv"
    summary_rows = []
    for (chamber, dist), counts in sorted(district_totals.items()):
        summary_rows.append({"chamber": chamber, "district": dist, **counts})

    with open(out_summary, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["chamber", "district", "dem", "green", "libertarian", "rep", "unenrolled", "total"])
        w.writeheader()
        w.writerows(summary_rows)

    print(f"Town-level: {len(rows)} rows -> {out_towns}")
    print(f"District summary: {len(summary_rows)} rows -> {out_summary}")

    # Quick stats
    senate_dists = len(set(k for k in district_totals if k[0] == "Senate"))
    house_dists = len(set(k for k in district_totals if k[0] == "House"))
    total_voters = sum(d["total"] for d in district_totals.values()) // 2  # divided by 2 since each voter in both house + senate
    print(f"\n{senate_dists} Senate districts, {house_dists} House districts")
    print(f"~{total_voters:,} total registered voters")


if __name__ == "__main__":
    main()
