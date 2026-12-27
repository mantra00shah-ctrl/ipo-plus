import json
import os
import re
from datetime import datetime, timezone, timedelta
import urllib.request

IST = timezone(timedelta(hours=5, minutes=30))
DATA_FILE = "ipos.json"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    "Accept": "application/json, text/html;q=0.9,*/*;q=0.8",
}

def load_existing():
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"lastUpdated": "", "source": "IPO Pulse Auto-Sync", "ipos": []}

def slugify(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")

def parse_number(val, default=0):
    if val is None:
        return default
    m = re.search(r"-?\d+(?:\.\d+)?", str(val).replace(",", ""))
    return float(m.group(0)) if m else default

def fetch_investor_gain_api():
    """
    Attempts to fetch live Mainboard & SME IPO + GMP data from public InvestorGain JSON endpoint.
    Returns list of normalized IPO dicts or None if unavailable.
    """
    url = "https://webnodejs.investorgain.com/cloud/report/data-read/331/1/12/2026/2026-27/0/ipo"
    now = datetime.now(IST)
    fy_start = now.year if now.month >= 4 else now.year - 1
    fy_str = f"{fy_start}-{str(fy_start + 1)[-2:]}"
    url = f"https://webnodejs.investorgain.com/cloud/report/data-read/331/1/{now.month}/{now.year}/{fy_str}/0/ipo"

    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=20) as resp:
        raw = json.loads(resp.read().decode("utf-8", errors="ignore"))

    rows = raw.get("reportTableData") or []
    parsed = []
    for r in rows[:25]:
        name_html = str(r.get("Name", ""))
        clean_name = re.sub(r"<[^>]+>", "", name_html).strip()
        if not clean_name:
            continue

        cat = str(r.get("~IPO_Category", "")).upper()
        ipo_type = "SME" if "SME" in cat or "SME" in clean_name.upper() else "Mainboard"
        clean_name = re.sub(r"\s*(IPO|SME)\s*$", "", clean_name, flags=re.I).strip()

        status_raw = str(r.get("~Srt_Open", "") or r.get("Status", "")).lower()
        if "open" in status_raw:
            status = "Open"
        elif "close" in status_raw or "list" in status_raw:
            status = "Closed"
        else:
            status = "Upcoming"

        price_high = int(parse_number(r.get("Price"), 100))
        price_low = max(1, int(price_high * 0.95))
        lot_size = int(parse_number(r.get("Lot"), 100))
        gmp_val = int(parse_number(re.sub(r"<[^>]+>", "", str(r.get("GMP", "0"))), 0))

        open_dt = str(r.get("Open", "")).strip() or now.strftime("%Y-%m-%d")
        close_dt = str(r.get("Close", "")).strip() or (now + timedelta(days=2)).strftime("%Y-%m-%d")
        allot_dt = str(r.get("BoA Dt", "")).strip() or (now + timedelta(days=3)).strftime("%Y-%m-%d")
        list_dt = str(r.get("Listing", "")).strip() or (now + timedelta(days=5)).strftime("%Y-%m-%d")

        parsed.append({
            "id": slugify(clean_name),
            "name": clean_name,
            "type": ipo_type,
            "status": status,
            "priceLow": price_low,
            "priceHigh": price_high if price_high > 0 else 100,
            "lotSize": lot_size if lot_size > 0 else 100,
            "gmp": gmp_val,
            "subscription": {"qib": 1.0, "nii": 1.5, "retail": 2.0, "total": 1.6},
            "openDate": open_dt,
            "closeDate": close_dt,
            "allotmentDate": allot_dt,
            "listingDate": list_dt,
            "registrar": "MUFG Intime (Link Intime)",
            "registrarUrl": "https://in.mpms.mufg.com/Initial_Offer/public-issues.html",
            "mode": "AUTO",
            "manualRates": None
        })
    return parsed if parsed else None

def main():
    existing = load_existing()
    now_iso = datetime.now(IST).isoformat(timespec="seconds")

    try:
        fresh_ipos = fetch_investor_gain_api()
        if fresh_ipos:
            existing["ipos"] = fresh_ipos
            existing["source"] = "Live Auto-Sync (InvestorGain)"
            print(f"Synced {len(fresh_ipos)} live IPOs successfully.")
        else:
            print("No rows parsed from upstream; keeping existing IPO list.")
    except Exception as e:
        print(f"Upstream fetch skipped/failed ({e}); preserving existing ipos.json.")

    existing["lastUpdated"] = now_iso
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(existing, f, indent=2, ensure_ascii=False)

if __name__ == "__main__":
    main()
