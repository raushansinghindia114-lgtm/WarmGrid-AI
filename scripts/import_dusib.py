"""Normalize the DUSIB report to an isolated, attributed JSON snapshot."""

import argparse
import json
import re
import sys
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import requests
from bs4 import BeautifulSoup

SOURCE = "https://delhishelterboard.in/occupancy-report/"
IST = timezone(timedelta(hours=5, minutes=30))
OUT = Path(__file__).resolve().parents[1] / "data" / "dusib.json"


def utc(value: str, pattern: str) -> str:
    stamp = datetime.strptime(value, pattern).replace(tzinfo=IST)
    return stamp.astimezone(UTC).isoformat()


def number(text: str) -> int | None:
    if text.upper() in {"NA", "N/A", "-", ""}:
        return None
    if not text.isdecimal():
        raise ValueError("Unrecognized numeric cell in report")
    return int(text)


def observation(cell) -> dict:
    # Keep date and time only. Tooltips may contain the reporting person's name.
    span = cell.find(title=True)
    stamp = None
    if span:
        match = re.search(
            r"On\s+(\d{2}/\d{2}/\d{4})\s+At\s+(\d+:\d+:\d+ [ap]m)", span["title"], re.IGNORECASE
        )
        if match:
            stamp = utc(" ".join(match.groups()), "%d/%m/%Y %I:%M:%S %p")
    return {"occupancy": number(cell.get_text(strip=True)), "reported_at": stamp}


def normalize(html: bytes | str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    text = " ".join(soup.stripped_strings)
    updated = re.search(
        r"Report Last Updated on\s+\w+,\s+(\d+ \w+, \d{4} at \d+:\d+:\d+ [ap]m)",
        text,
        re.IGNORECASE,
    )
    if not updated:
        raise ValueError("Missing report timestamp")
    rows = [row.find_all(["td", "th"], recursive=False) for row in soup.find_all("tr")]
    header = next((r for r in rows if len(r) > 4 and r[1].get_text(strip=True) == "NS Code"), None)
    if not header or header[3].get_text(strip=True) != "Capacity":
        raise ValueError("Missing report headers")
    days = [
        datetime.strptime(c.get_text(strip=True), "%d/%m/%Y").date().isoformat() for c in header[4:]
    ]
    shifts = [s for _ in days for s in ("day", "night")]
    if not any([c.get_text(strip=True).lower() for c in r] == shifts for r in rows):
        raise ValueError("Unexpected day/night layout")

    shelters = []
    for cells in rows:
        if len(cells) <= 4 or not cells[0].get_text(strip=True).isdigit():
            continue
        if len(cells) != 4 + len(shifts) or not cells[2].a:
            raise ValueError("Unexpected shelter row format")
        code = cells[1].get_text(strip=True)
        # Nested tables contain private contacts. Only the location anchor is public input.
        location = " ".join(cells[2].a.get_text(" ", strip=True).split())
        if not code or not location or re.search(r"\d{10}", location):
            raise ValueError("Review unexpected shelter identifier or location")
        shelters.append(
            {
                "data_source": "DUSIB",
                "ns_code": code,
                "location": location,
                "total_capacity": number(cells[3].get_text(strip=True)),
                "observations": [
                    {
                        "date_local": day,
                        "day": observation(cells[4 + i * 2]),
                        "night": observation(cells[5 + i * 2]),
                    }
                    for i, day in enumerate(days)
                ],
            }
        )
    if not shelters:
        raise ValueError("No shelter data found")
    return {
        "source_url": SOURCE,
        "publisher": "Delhi Urban Shelter Improvement Board",
        "report_updated_at": utc(updated[1], "%d %b, %Y at %I:%M:%S %p"),
        "retrieved_at": datetime.now(UTC).isoformat(),
        "source_timezone": "Asia/Kolkata",
        "shelters": shelters,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, help="Read a previously downloaded HTML report")
    parser.add_argument("--output", type=Path, default=OUT)
    args = parser.parse_args()
    try:
        if args.input:
            html = args.input.read_bytes()
        else:
            response = requests.get(SOURCE, timeout=(8, 60))
            response.raise_for_status()
            html = response.content
        result = normalize(html)
        target = args.output
        target.parent.mkdir(parents=True, exist_ok=True)
        temp = target.with_suffix(target.suffix + ".tmp")
        temp.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        temp.replace(target)
    except (ValueError, OSError, requests.RequestException) as exc:
        print(f"Import failed: {exc}", file=sys.stderr)
        return 1

    print(
        json.dumps(
            {
                "source": SOURCE,
                "shelters": len(result["shelters"]),
                "report_updated_at": result["report_updated_at"],
            }
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
