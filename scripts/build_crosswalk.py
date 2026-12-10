#!/usr/bin/env python3
"""Build a name crosswalk linking lawmakers across data sources.

Matches names between:
  - 132nd Legislature profiles (profiles_all.csv)
  - 132nd bill sponsors (sponsors.csv)
  - 132nd member votes (member_votes.csv)
  - 2026 election results (election_results_2026.csv)
  - Campaign finance data (maine_total_contributions_by_filer.csv)

Produces data/csv/lawmaker_crosswalk.csv with a unified record per lawmaker.
"""

import csv
import re
import sys
from pathlib import Path
from collections import defaultdict

ROOT = Path(__file__).resolve().parent.parent
SCRAPE_ROOT = Path("/Users/aarushisahejpal/Dropbox/Maine_scrape")

sys.path.insert(0, str(ROOT))


NICKNAMES = {
    "TIMMY": "TIMOTHY", "TIM": "TIMOTHY",
    "ARTIE": "ARTHUR", "ART": "ARTHUR",
    "DICK": "RICHARD", "RICH": "RICHARD", "RICK": "RICHARD",
    "JIM": "JAMES", "JIMMY": "JAMES",
    "MIKE": "MICHAEL",
    "MATTIE": "MATTHEA",
    "SOPHIE": "SOPHIA",
    "JOE": "JOSEPH",
    "BOB": "ROBERT", "ROB": "ROBERT",
    "BILL": "WILLIAM",
    "DAN": "DANIEL",
    "DREW": "ANDREW",
    "MATT": "MATTHEW",
    "CHRIS": "CHRISTOPHER",
    "STEVE": "STEVEN", "STEPHEN": "STEVEN",
    "DAVE": "DAVID",
    "TONY": "ANTHONY",
    "BETH": "ELIZABETH", "LIZ": "ELIZABETH",
    "KATE": "KATHERINE", "KATHY": "KATHERINE",
    "SUE": "SUSAN",
    "PAM": "PAMELA",
    "KIM": "KIMBERLY",
    "MEG": "MARGARET", "PEGGY": "MARGARET",
    "SAM": "SAMUEL",
    "TOM": "THOMAS",
    "JEFF": "JEFFREY",
    "DOUG": "DOUGLAS",
    "KEN": "KENNETH",
    "RUSS": "RUSSELL",
    "HOLLY": "HOLLY",
    "DANI": "DANIELLE",
    "JACK": "JOHN",
    "WAYNE": "WAYNE",
    "MARC": "MARC",
    "WILL": "WILLIAM",
    "BEN": "BENJAMIN",
    "DALE": "DALE",
    "SCOTT": "SCOTT",
    "DEAN": "DEAN",
    "ADAM": "ADAM",
    "LYNN": "LYNN",
    "SEAN": "SEAN",
}


def normalize(name: str) -> str:
    """Normalize a name for fuzzy matching."""
    name = name.strip().upper()
    name = re.sub(r"\s+", " ", name)
    # Remove suffixes like Jr., Sr., III, IV
    name = re.sub(r"\s+(JR\.?|SR\.?|III|IV|II)\s*$", "", name)
    # Remove middle initials
    name = re.sub(r"\s+[A-Z]\.\s*", " ", name)
    name = re.sub(r"\s+[A-Z]\s+", " ", name)
    return name.strip()


def expand_nicknames(name: str) -> list[str]:
    """Return the name plus variants with nickname substitutions."""
    norm = normalize(name)
    parts = norm.split()
    if not parts:
        return [norm]
    results = [norm]
    first = parts[0]
    if first in NICKNAMES:
        results.append(f"{NICKNAMES[first]} {' '.join(parts[1:])}")
    # Reverse lookup
    for nick, formal in NICKNAMES.items():
        if first == formal:
            results.append(f"{nick} {' '.join(parts[1:])}")
    return results


def last_first(name: str) -> str:
    """Convert 'First Last' to 'LAST FIRST' for matching."""
    parts = normalize(name).split()
    if len(parts) >= 2:
        return f"{parts[-1]} {' '.join(parts[:-1])}"
    return normalize(name)


def first_last(name: str) -> str:
    """Convert 'Last, First' or 'LAST of Town' to 'FIRST LAST'."""
    n = normalize(name)
    if "," in n:
        parts = n.split(",", 1)
        return f"{parts[1].strip()} {parts[0].strip()}"
    if " OF " in n:
        return n.split(" OF ")[0].strip()
    return n


def load_csv(path: Path) -> list[dict]:
    if not path.exists():
        print(f"  Skipping {path} (not found)")
        return []
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def main():
    data_dir = ROOT / "data" / "csv"

    print("Loading data sources...")

    # 1. Current profiles (132nd)
    profiles = load_csv(data_dir / "profiles_all.csv")
    print(f"  Profiles: {len(profiles)}")

    # 2. Election results (incoming 133rd)
    elections = load_csv(data_dir / "election_results_2026.csv")
    print(f"  Election results: {len(elections)}")

    # 3. Sponsors - extract unique lawmaker names
    sponsors = load_csv(data_dir / "sponsors.csv")
    sponsor_names = set()
    for s in sponsors:
        sponsor_names.add(s.get("name", ""))
    print(f"  Unique sponsor names: {len(sponsor_names)}")

    # 4. Member votes - extract unique member names
    votes = load_csv(data_dir / "member_votes.csv")
    vote_names = set()
    for v in votes:
        vote_names.add(v.get("member", ""))
    print(f"  Unique vote members: {len(vote_names)}")

    # 5. Campaign finance data
    finance_path = SCRAPE_ROOT / "viz" / "data" / "clean" / "maine_total_contributions_by_filer.csv"
    finance = load_csv(finance_path)
    print(f"  Campaign finance candidates: {len(finance)}")

    # Build profile lookup (normalized name -> profile)
    profile_lookup = {}
    for p in profiles:
        key = normalize(p["name"])
        profile_lookup[key] = p
        lf = last_first(p["name"])
        profile_lookup[lf] = p

    # Build vote name lookup (vote format: "LASTNAME of Town")
    vote_lookup = {}
    for vn in vote_names:
        key = first_last(vn)
        vote_lookup[key] = vn

    # Build election lookup
    election_lookup = {}
    for e in elections:
        name = e.get("name", "").strip()
        if name:
            chamber = e["chamber"]
            dist = e["district"]
            election_lookup[f"{chamber}-{dist}"] = e

    # Build finance lookup (field is "candidate", names are lowercase)
    finance_lookup = {}
    for f_row in finance:
        raw = f_row.get("candidate", f_row.get("candidate_name", ""))
        key = normalize(raw)
        finance_lookup[key] = f_row
        # Also store the display name version
        display = f_row.get("display_name", "")
        if display:
            finance_lookup[normalize(display)] = f_row

    # Now build crosswalk: start from election results (incoming members)
    crosswalk = []
    matched_profiles = 0
    matched_votes = 0
    matched_finance = 0

    for e in elections:
        name = e.get("name", "").strip()
        if not name:
            # Uncalled race
            crosswalk.append({
                "name": "",
                "chamber": e["chamber"],
                "district": e["district"],
                "party": "",
                "status": "uncalled",
                "is_returning": "",
                "profile_id_132nd": "",
                "photo_url": "",
                "town": "",
                "vote_name_132nd": "",
                "finance_name": "",
                "has_132nd_record": "no",
            })
            continue

        row = {
            "name": name,
            "chamber": e["chamber"],
            "district": e["district"],
            "party": e["party"],
            "status": "new_member",
            "is_returning": "no",
            "profile_id_132nd": "",
            "photo_url": "",
            "town": "",
            "vote_name_132nd": "",
            "finance_name": "",
            "has_132nd_record": "no",
        }

        # Match to 132nd profile
        norm = normalize(name)
        lf = last_first(name)
        profile = profile_lookup.get(norm) or profile_lookup.get(lf)
        if not profile:
            for variant in expand_nicknames(name):
                profile = profile_lookup.get(variant) or profile_lookup.get(last_first(variant))
                if profile:
                    break
        if profile:
            row["is_returning"] = "yes"
            row["status"] = "returning"
            row["profile_id_132nd"] = profile.get("profile_id", "")
            row["photo_url"] = profile.get("photo_url", "")
            row["town"] = profile.get("town", "")
            row["has_132nd_record"] = "yes"
            matched_profiles += 1

        # Match to vote record
        vote_key = vote_lookup.get(norm) or vote_lookup.get(lf)
        if not vote_key:
            for variant in expand_nicknames(name):
                vote_key = vote_lookup.get(variant) or vote_lookup.get(last_first(variant))
                if vote_key:
                    break
        if not vote_key:
            # Try last name only
            last = norm.split()[-1] if norm else ""
            for vk, vn in vote_lookup.items():
                if last and last in vk:
                    vote_key = vn
                    break
        if vote_key:
            row["vote_name_132nd"] = vote_key
            matched_votes += 1

        # Match to campaign finance (try all nickname variants)
        f_match = None
        for variant in expand_nicknames(name):
            f_match = finance_lookup.get(variant) or finance_lookup.get(last_first(variant))
            if f_match:
                break
        if not f_match:
            # Try last-name + first-name substring match
            last = norm.split()[-1] if norm else ""
            first = norm.split()[0] if norm else ""
            nick_firsts = [first] + [NICKNAMES.get(first, "")]
            nick_firsts = [n for n in nick_firsts if n]
            for fk, fv in finance_lookup.items():
                if last and any(nf in fk for nf in nick_firsts) and last in fk:
                    f_match = fv
                    break
        if f_match:
            row["finance_name"] = f_match.get("candidate", f_match.get("candidate_name", ""))
            matched_finance += 1

        crosswalk.append(row)

    # Write output
    out_path = data_dir / "lawmaker_crosswalk.csv"
    if crosswalk:
        with open(out_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=crosswalk[0].keys())
            writer.writeheader()
            writer.writerows(crosswalk)

    print(f"\nCrosswalk: {len(crosswalk)} lawmakers")
    print(f"  Matched to 132nd profile: {matched_profiles}")
    print(f"  Matched to vote record: {matched_votes}")
    print(f"  Matched to campaign finance: {matched_finance}")
    print(f"  New members: {sum(1 for r in crosswalk if r['status'] == 'new_member')}")
    print(f"  Uncalled races: {sum(1 for r in crosswalk if r['status'] == 'uncalled')}")
    print(f"\nWrote {out_path}")


if __name__ == "__main__":
    main()
