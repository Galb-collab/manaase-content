#!/usr/bin/env python3
"""Fetches the Digitaf and Karamel live feeds into feeds.json for the Manaase app.

A port of DigitafFeed and KaramelFeed in RemoteActivities.swift: same URLs,
headers, request body and parsing. If a source fails or returns no items, its
items from the previous feeds.json are kept. Standard library only.
"""

import json
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

OUTPUT = Path("feeds.json")
FORMAT_VERSION = 1
ISRAEL = ZoneInfo("Asia/Jerusalem")
TIMEOUT = 30


def warn(message):
    # "::warning::" shows up as an annotation on the GitHub Actions run page.
    print(f"::warning::{message}", flush=True)


# --- Helpers (HTML enum in Swift) -------------------------------------------

def first_match(pattern, text):
    """First capture group of `pattern` in `text`, trimmed; None if missing or empty."""
    match = re.search(pattern, text, re.DOTALL)
    if not match:
        return None
    value = match.group(1).strip()
    return value or None


def html_text(markup):
    """Strips tags and decodes the common HTML entities."""
    s = re.sub(r"<[^>]+>", "", markup)
    for entity, char in {"&quot;": '"', "&apos;": "'", "&lt;": "<", "&gt;": ">", "&nbsp;": " "}.items():
        s = s.replace(entity, char)

    # Numeric entities such as &#39; / &#x27;
    def numeric(match):
        try:
            code = int(match.group(2), 16 if match.group(1) else 10)
            if 0xD800 <= code <= 0xDFFF:
                raise ValueError
            return chr(code)
        except (ValueError, OverflowError):
            return match.group(0)

    s = re.sub(r"&#(x?)([0-9a-fA-F]+);", numeric, s)
    s = s.replace("&amp;", "&")
    return s.strip()


def url_string(text):
    """Percent-encodes characters that aren't allowed in a URL (like iOS's URL(string:))."""
    return urllib.parse.quote(text, safe=":/?#[]@!$&'()*+,;=%-._~")


def iso(date):
    return date.isoformat(timespec="seconds") if date else None


def fetch(request):
    """Returns the body of a 200 response; one retry after a second, like the app."""
    for attempt in (1, 2):
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
                if response.status != 200:
                    raise RuntimeError(f"HTTP {response.status}")
                return response.read()
        except Exception:  # noqa: BLE001
            if attempt == 2:
                raise
            time.sleep(1)


# --- Digitaf (tel-aviv.gov.il) -----------------------------------------------

DIGITAF_HOST = "https://www.tel-aviv.gov.il"
DIGITAF_ENDPOINT = "https://www.tel-aviv.gov.il/_vti_bin/TlvSP2013PublicSite/TlvListUtils.svc/GetEvBenList"


def digitaf_search_body():
    start = datetime.now(ISRAEL).replace(hour=0, minute=0, second=0, microsecond=0)
    try:
        end = start.replace(year=start.year + 1)
    except ValueError:  # 29 February
        end = start.replace(year=start.year + 1, day=28)

    def utc_string(date):
        # Matches ISO8601DateFormatter with fractional seconds (UTC, "Z").
        return date.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")

    return {
        "srch_ctAll": ["סוג תוכן הטבות", "סוג תוכן הטבות עסקיות", "סוג תוכן הטבות עם רישום", "סוג תוכן הטבות בתשלום"],
        "srch_orderByFields": ["TlvStartDate"],
        "srch_audID": "7",
        "srch_locID": "",
        "srch_crmIntsID": [],
        "srch_toIntsID": [],
        "srch_digiOnly": False,
        "srch_free": False,
        "srch_tickets": False,
        "srch_dateStart": utc_string(start),
        "srch_dateEnd": utc_string(end),
        "srch_txt": "",
        "srch_Omp": "",
        "srch_radius": 500,
        "srch_myLat": 0,
        "srch_myLon": 0,
        "srch_iccID": "",
        "srch_AcsID": "",
        "srch_specialEvID": [],
        "srch_exceptions": ["TlvBenefitType:מתנת הצטרפות", "TlvBenefitType:לא מוצג באתר"],
        "srch_totalItemsLoad": 3000,
        "srch_paramsStrForCache": "ResidentsDigitelPagesDigiTafBenefits.aspxAudID7eab",
        "srch_showBoundBenefits": True,
        "srch_showInLobby": False,
        "srch_delivery": False,
        "srch_morning": False,
        "srch_noon": False,
        "srch_evening": False,
        "srch_lstTktCtgr": "1,8",
        "srch_isBusiness": False,
        "srch_bsCtgry": [],
        "srch_BenChldDS": {
            "Fields": None,
            "ItemdIds": None,
            "ListContentTypes": ["פריט", "תיקיה"],
            "ListId": "0145e0d6-4bae-4831-afcf-b51d66f7ccb3",
            "SiteId": "24aa409e-01ed-482e-b0ed-1956972addb1",
            "ViewId": "b92fc306-15f4-4727-ae6b-24188b1f9376",
            "WebId": "3af57d92-807c-43c5-8d5f-6fd455eb2776",
        },
    }


def digitaf_date(text):
    """Dates arrive as "22.10.26, 10:30" in Israel time."""
    try:
        return datetime.strptime(text, "%d.%m.%y, %H:%M").replace(tzinfo=ISRAEL)
    except ValueError:
        return None


def digitaf_activity(f):
    item_id, title = f.get("ListItemID"), f.get("Title")
    web_id, list_id = f.get("WebID"), f.get("ListID")
    if not (item_id and title and web_id and list_id):
        return None
    link = url_string(f"{DIGITAF_HOST}/Pages/MainItemPage.aspx?WebID={web_id}&ListID={list_id}&ItemID={item_id}")

    image_url = None
    picture = f.get("TlvMainPicture")
    src = first_match(r'src="([^"]+)"', picture) if picture else None
    if src:
        absolute = DIGITAF_HOST + src if src.startswith("/") else src
        image_url = url_string(absolute + ("&" if "?" in absolute else "?") + "RenditionID=9")

    price = f.get("TlvBenefitDescription")
    return {
        "id": f"digitaf-{item_id}",
        "title": title,
        "summary": None,
        "location": f.get("TlvCityLocation"),
        "price": price.replace("  ", " ") if price else None,
        "startDate": iso(digitaf_date(f["TlvStartDate"])) if "TlvStartDate" in f else None,
        "endDate": iso(digitaf_date(f["TlvEndDate"])) if "TlvEndDate" in f else None,
        "imageURL": image_url,
        "link": link,
    }


def fetch_digitaf():
    request = urllib.request.Request(
        DIGITAF_ENDPOINT,
        data=json.dumps(digitaf_search_body(), ensure_ascii=False).encode("utf-8"),
        method="POST",
        headers={
            "Content-Type": "application/json;charset=UTF-8",
            "Accept": "application/json; odata=verbose",
        },
    )
    raw = json.loads(fetch(request))
    items = []
    for item in raw:
        fields = {}
        for field in item["Fields"]:
            value = field.get("Value")
            if isinstance(value, str) and value.strip():
                fields[field["InternalName"]] = value.strip()
        activity = digitaf_activity(fields)
        if activity:
            items.append(activity)
    return items


# --- Karamel (karamel.co.il) -------------------------------------------------

KARAMEL_URL = "https://www.karamel.co.il/אטרקציות_לילדים_במרכז.asp"


def fetch_karamel():
    page = fetch(urllib.request.Request(url_string(KARAMEL_URL))).decode("utf-8")

    seen = set()
    items = []
    # Mobile browsers get `class="sctmr_list cstmr_card"`, other clients
    # `class="cstmr_card"`; both end in `cstmr_card"` with identical contents.
    for card in page.split('cstmr_card"')[1:]:
        card_id = first_match(r"data-id='(\d+)'", card)
        if not card_id or card_id in seen:
            continue
        seen.add(card_id)
        name = first_match(r'class="main_name">(.*?)</a>', card)
        href = first_match(r'<h3><a href="([^"]+)"', card)
        if not name or not href:
            continue

        price = first_match(r"החל מ-\s*<strong>\s*(\d[\d,]*)", card)
        image = first_match(r'data-src="([^"]+\.(?:webp|jpe?g|png))"', card)
        summary = first_match(r'<p class="description"\s*>(.*?)</p>', card)
        location = first_match(r'<p class="address">(.*?)</p>', card)

        items.append({
            "id": f"karamel-{card_id}",
            "title": html_text(name),
            "summary": html_text(summary) if summary else None,
            "location": html_text(location) if location else None,
            "price": f"החל מ-{price} ₪" if price else None,
            "startDate": None,
            "endDate": None,
            "imageURL": url_string(image) if image else None,
            "link": url_string(href),
        })
    return items


# --- Main --------------------------------------------------------------------

SOURCES = {"digitaf": fetch_digitaf, "karamel": fetch_karamel}


def load_previous():
    try:
        return json.loads(OUTPUT.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as error:
        warn(f"Could not read the previous {OUTPUT}: {error}")
        return {}


def main():
    previous = load_previous()
    payload = {"formatVersion": FORMAT_VERSION, "updatedAt": None}
    fresh = 0

    for name, fetch_source in SOURCES.items():
        try:
            items = fetch_source()
        except Exception as error:  # noqa: BLE001
            items = []
            warn(f"{name}: fetch failed ({error})")
        if items:
            fresh += 1
            print(f"{name}: {len(items)} items")
        else:
            # An empty result almost always means the site's markup changed.
            items = previous.get(name) or []
            warn(f"{name}: no new items - keeping {len(items)} items from the previous {OUTPUT}")
        payload[name] = items

    if fresh == 0 and not previous:
        print(f"::error::Both sources failed and there is no previous {OUTPUT}", flush=True)
        sys.exit(1)

    # updatedAt is when the feeds were last fetched successfully; the app ignores
    # the file once it's 3 days old and fetches the websites itself.
    if fresh:
        payload["updatedAt"] = datetime.now(ISRAEL).isoformat(timespec="seconds")
    else:
        payload["updatedAt"] = previous.get("updatedAt")

    temporary = OUTPUT.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(OUTPUT)
    print(f"Wrote {OUTPUT}")


if __name__ == "__main__":
    main()
