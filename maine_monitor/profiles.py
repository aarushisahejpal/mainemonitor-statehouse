"""Scrape lawmaker profiles from the Maine Legislature member directories.

The House listing page (/house/house/MemberProfiles) carries every member in a
single response: name, photo, party, district, town, email, committees, and
seat number.  The Senate listing (/senate/senators/9392) is a town-to-senator
lookup; individual senator pages live at /senate/DistrictN.

Individual House detail pages (/house/MemberProfiles/Details/{id}) add county,
towns represented, legislative service history, phone, and office address.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, asdict
from typing import Dict, List, Optional

from bs4 import BeautifulSoup, Tag

from . import config
from .http import Fetcher

HOUSE_LISTING_URL = "https://legislature.maine.gov/house/house/MemberProfiles"
SENATE_LISTING_URL = "https://legislature.maine.gov/senate/senators/9392"
LEGISLATURE_BASE = "https://legislature.maine.gov"


@dataclass
class LawmakerProfile:
    name: str
    chamber: str  # "House" or "Senate"
    district: int = 0
    party: str = ""
    town: str = ""
    county: str = ""
    towns_represented: str = ""
    title: str = ""  # "State Representative", "Senator", leadership roles
    photo_url: str = ""
    email: str = ""
    phone: str = ""
    office_address: str = ""
    home_address: str = ""
    committees: List[str] = field(default_factory=list)
    legislative_service: str = ""
    profile_url: str = ""
    profile_id: str = ""
    seat: str = ""
    status: str = "active"  # "active", "new_member", "resigned", "deceased"


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


# ---------------------------------------------------------------------------
# House members (single listing page)
# ---------------------------------------------------------------------------

def _parse_house_listing(html: str) -> List[LawmakerProfile]:
    soup = BeautifulSoup(html, "lxml")
    profiles: List[LawmakerProfile] = []

    for item in soup.select("div.member-item"):
        p = _parse_house_item(item)
        if p:
            profiles.append(p)

    return profiles


def _titlecase_name(name: str) -> str:
    """Convert 'billy bob faulkingham' -> 'Billy Bob Faulkingham'."""
    parts = []
    for word in name.split():
        if word.lower() in ("de", "di", "van", "von", "la", "le", "mc"):
            parts.append(word.capitalize())
        else:
            parts.append(word.capitalize())
    return " ".join(parts)


def _parse_house_item(item: Tag) -> Optional[LawmakerProfile]:
    """Parse a div.member-item using its data-* attributes and inner elements."""
    raw_name = item.get("data-name", "").strip()
    if not raw_name:
        return None

    p = LawmakerProfile(name=_titlecase_name(raw_name), chamber="House")
    p.party = item.get("data-party", "")
    p.town = item.get("data-town", "").title()
    p.seat = item.get("data-seat", "")

    dist_str = item.get("data-district", "")
    if dist_str.isdigit():
        p.district = int(dist_str)

    link = item.select_one("a[href*='MemberProfiles/Details']")
    if link:
        href = link.get("href", "")
        p.profile_url = href if href.startswith("http") else LEGISLATURE_BASE + href
        m = re.search(r"Details/(\d+)", href)
        if m:
            p.profile_id = m.group(1)

    img = item.select_one("img.member-photo")
    if img and img.get("src"):
        src = img["src"]
        if "_NoPhotoHolder" not in src:
            p.photo_url = src if src.startswith("http") else LEGISLATURE_BASE + src

    title_el = item.select_one("p.fw-semibold, p.card-text.fw-semibold")
    if title_el:
        p.title = _clean(title_el.get_text())
    elif "leadership-item" in (item.get("class") or []):
        text = item.get_text(" ", strip=True)
        for role in ["Speaker of the House", "Majority Leader",
                     "Minority Leader", "Assistant Majority Leader",
                     "Assistant Minority Leader"]:
            if role.lower() in text.lower():
                p.title = role
                break
    if not p.title:
        if "tribal" in raw_name.lower() or "tribal" in item.get_text(" ").lower():
            p.title = "Tribal Representative"
        else:
            p.title = "State Representative"

    if any(cls in (item.get("class") or []) for cls in ["former-member", "past-member"]):
        p.status = "former"

    return p


def parse_house_detail(html: str, profile: LawmakerProfile) -> LawmakerProfile:
    """Enrich a profile with data from the individual detail page."""
    soup = BeautifulSoup(html, "lxml")

    # Overview tab has district info and legislative service
    overview = soup.select_one("#overview")
    if overview:
        for strong in overview.select("strong"):
            label = strong.get_text(strip=True)
            nxt = strong.next_sibling
            val = nxt.strip() if isinstance(nxt, str) else ""
            if not val and nxt and hasattr(nxt, "get_text"):
                val = nxt.get_text(strip=True)

            if "County:" in label:
                profile.county = val
            elif "Town" in label and "Represented" in label:
                profile.towns_represented = val
            elif "House:" in label or "Senate:" in label:
                profile.legislative_service = val

    # Committees tab has h6 elements for each committee
    committees_tab = soup.select_one("#committees")
    if committees_tab:
        committees = []
        for h6 in committees_tab.select("h6"):
            name = _clean(h6.get_text())
            if name:
                committees.append(name)
        if committees:
            profile.committees = committees

    # Contact tab has email and phone
    contact = soup.select_one("#contact")
    if contact:
        email_tag = contact.select_one("a[href^='mailto:']")
        if email_tag:
            profile.email = email_tag.get("href", "").replace("mailto:", "")

        for strong in contact.select("strong"):
            label = strong.get_text(strip=True)
            nxt = strong.next_sibling
            val = nxt.strip() if isinstance(nxt, str) else ""
            if "Cell Phone:" in label or "Phone:" in label:
                profile.phone = val
    else:
        # Fallback: search the whole page for contact info
        for strong in soup.select("strong"):
            label = strong.get_text(strip=True)
            if label == "Email:":
                a = strong.find_next("a", href=re.compile("mailto:"))
                if a:
                    profile.email = a.get("href", "").replace("mailto:", "")
            elif "Cell Phone:" in label or "Phone:" in label:
                nxt = strong.next_sibling
                if isinstance(nxt, str) and nxt.strip():
                    profile.phone = nxt.strip()

    return profile


# ---------------------------------------------------------------------------
# Senate members
# ---------------------------------------------------------------------------

def _parse_senate_listing(html: str) -> List[LawmakerProfile]:
    """Parse the town-to-senator lookup page into unique senator profiles."""
    soup = BeautifulSoup(html, "lxml")
    seen: Dict[str, LawmakerProfile] = {}

    for link in soup.select("a[href*='istrict']"):
        href = link.get("href", "")
        name = _clean(link.get_text())
        if not name or len(name) < 3:
            continue

        dist_m = re.search(r"[Dd]istrict\s*(\d+)", href)
        if not dist_m:
            continue
        district = int(dist_m.group(1))

        context = link.parent
        ctx_text = context.get_text(" ", strip=True) if context else ""
        party_m = re.search(r"\(([DRUI])\s*[-–]\s*([^)]+)\)", ctx_text)
        party = party_m.group(1) if party_m else ""
        county = party_m.group(2).strip() if party_m else ""

        key = f"SD-{district}"
        if key not in seen:
            p = LawmakerProfile(
                name=name,
                chamber="Senate",
                district=district,
                party=party,
                county=county,
                title="Senator",
                profile_url=f"{LEGISLATURE_BASE}/senate/District{district}",
            )
            seen[key] = p

    return list(seen.values())


def parse_senate_detail(html: str, profile: LawmakerProfile) -> LawmakerProfile:
    """Enrich a senator profile from their /senate/DistrictN page."""
    soup = BeautifulSoup(html, "lxml")
    text = soup.get_text(" ", strip=True)

    img = soup.select_one("img[src*='senator'], img[src*='Senate'], img[src*='portrait']")
    if not img:
        img = soup.select_one(".content img, .main img, article img")
    if img and img.get("src"):
        src = img["src"]
        profile.photo_url = src if src.startswith("http") else LEGISLATURE_BASE + src

    email_tag = soup.select_one("a[href^='mailto:']")
    if email_tag:
        profile.email = email_tag.get("href", "").replace("mailto:", "")

    phone_m = re.search(r"(?:Phone|Cell|Tel)[:\s]*([\(\d\).\-\s]{10,})", text, re.I)
    if phone_m:
        profile.phone = _clean(phone_m.group(1))

    towns_m = re.search(r"(?:Towns?|Communities?|Represents?)[:\s]+(.+?)(?:Committee|Contact|Biography|$)", text, re.I)
    if towns_m:
        profile.towns_represented = _clean(towns_m.group(1))

    committees = []
    for li in soup.select("ul li a"):
        li_text = _clean(li.get_text())
        if any(w in li_text.lower() for w in ["committee", "joint"]):
            committees.append(li_text)
    if committees:
        profile.committees = committees

    return profile


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def scrape_house_profiles(
    fetcher: Fetcher,
    *,
    include_details: bool = False,
) -> List[LawmakerProfile]:
    html = fetcher.get(HOUSE_LISTING_URL)
    profiles = _parse_house_listing(html)

    if include_details:
        for p in profiles:
            if p.profile_url and p.status != "former":
                detail_html = fetcher.get(p.profile_url)
                parse_house_detail(detail_html, p)

    return profiles


def scrape_senate_profiles(
    fetcher: Fetcher,
    *,
    include_details: bool = False,
) -> List[LawmakerProfile]:
    html = fetcher.get(SENATE_LISTING_URL)
    profiles = _parse_senate_listing(html)

    if include_details:
        for p in profiles:
            if p.profile_url:
                detail_html = fetcher.get(p.profile_url)
                parse_senate_detail(detail_html, p)

    return profiles


def scrape_all_profiles(
    fetcher: Fetcher,
    *,
    include_details: bool = False,
) -> List[LawmakerProfile]:
    house = scrape_house_profiles(fetcher, include_details=include_details)
    senate = scrape_senate_profiles(fetcher, include_details=include_details)
    return house + senate


def profiles_to_dicts(profiles: List[LawmakerProfile]) -> List[dict]:
    results = []
    for p in profiles:
        d = asdict(p)
        d["committees"] = "; ".join(p.committees)
        results.append(d)
    return results
