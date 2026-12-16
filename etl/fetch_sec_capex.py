import os
import time
from typing import Dict, List, Optional, Tuple
import requests

from etl.db import upsert_tech_capex

# 对应路演报告重点追踪的 AI 科技巨头及云基建公司
TECH_COMPANIES = [
    ("GOOGL", "Alphabet", "0001652044"),
    ("META", "Meta Platforms", "0001326801"),
    ("MSFT", "Microsoft", "0000789019"),
    ("AMZN", "Amazon", "0001018724"),
    ("ORCL", "Oracle", "0001341439"),
]

# XBRL US-GAAP tags (in priority order)
TAGS = {
    "ocf": [
        "NetCashProvidedByUsedInOperatingActivities",
        "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
    ],
    "capex": [
        "PaymentsToAcquirePropertyPlantAndEquipment",
        "PaymentsToAcquireProductiveAssets",
    ],
    "buyback": [
        "PaymentsForRepurchaseOfCommonStock",
        "PaymentsForRepurchaseOfEquity",
    ],
    "debt_issued": [
        "ProceedsFromIssuanceOfLongTermDebt",
        "ProceedsFromDebtMaturingInMoreThanThreeMonths",
    ],
    "total_debt": [
        "LongTermDebt",
        "LongTermDebtNoncurrent",
        "DebtCurrent",
    ],
    "ebit": [
        "OperatingIncomeLoss",
    ],
    "interest": [
        "InterestExpense",
        "InterestExpenseDebt",
    ],
}


def _sec_headers() -> Dict[str, str]:
    ua = os.getenv("SEC_USER_AGENT", "MacroDashboard/1.0 (macro-research@example.com)").strip()
    return {"User-Agent": ua, "Accept-Encoding": "gzip, deflate"}


def _extract_quarterly_map(
    us_gaap: dict,
    tag_list: List[str],
    is_balance_sheet: bool = False,
) -> Dict[str, Tuple[Optional[int], Optional[str], float]]:
    """
    Extract period_end -> (fy, fp, value_in_billions).
    For flow metrics, prefers ~90-day quarterly frames or 10-Q/10-K discrete quarters.
    """
    result: Dict[str, Tuple[Optional[int], Optional[str], float]] = {}
    for tag in tag_list:
        node = us_gaap.get(tag)
        if not node:
            continue
        usd_items = node.get("units", {}).get("USD", [])
        for item in usd_items:
            form = item.get("form", "")
            if form not in ("10-Q", "10-K"):
                continue
            end_date = item.get("end")
            if not end_date or end_date < "2021-01-01":
                continue
            val = item.get("val")
            if val is None:
                continue

            if not is_balance_sheet:
                frame = item.get("frame", "")
                start_date = item.get("start", "")
                # Prefer standalone quarter frames like CY2026Q3 (~80-100 days)
                if frame and "Q" in frame and len(frame) == 8:
                    pass
                elif start_date and end_date:
                    from datetime import date
                    d1 = date.fromisoformat(start_date[:10])
                    d2 = date.fromisoformat(end_date[:10])
                    days = (d2 - d1).days
                    if days < 75 or days > 105:
                        continue
                else:
                    continue

            if end_date not in result:
                result[end_date] = (
                    item.get("fy"),
                    item.get("fp"),
                    float(val) / 1e9,
                )
        if result:
            break
    return result


def fetch_company_capex(ticker: str, name: str, cik: str) -> List[Tuple]:
    url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
    resp = requests.get(url, headers=_sec_headers(), timeout=30)
    resp.raise_for_status()
    us_gaap = resp.json().get("facts", {}).get("us-gaap", {})

    ocf_map = _extract_quarterly_map(us_gaap, TAGS["ocf"])
    capex_map = _extract_quarterly_map(us_gaap, TAGS["capex"])
    buyback_map = _extract_quarterly_map(us_gaap, TAGS["buyback"])
    debt_iss_map = _extract_quarterly_map(us_gaap, TAGS["debt_issued"])
    total_debt_map = _extract_quarterly_map(us_gaap, TAGS["total_debt"], is_balance_sheet=True)
    ebit_map = _extract_quarterly_map(us_gaap, TAGS["ebit"])
    interest_map = _extract_quarterly_map(us_gaap, TAGS["interest"])

    all_periods = sorted(set(ocf_map.keys()) | set(capex_map.keys()))
    rows = []
    for p_end in all_periods:
        fy = None
        fq = None
        for m in (ocf_map, capex_map, ebit_map):
            if p_end in m:
                fy, fq, _ = m[p_end]
                break

        ocf = ocf_map[p_end][2] if p_end in ocf_map else None
        capex = capex_map[p_end][2] if p_end in capex_map else None
        fcf = (ocf - capex) if (ocf is not None and capex is not None) else None
        buyback = buyback_map[p_end][2] if p_end in buyback_map else 0.0
        debt_iss = debt_iss_map[p_end][2] if p_end in debt_iss_map else 0.0
        tot_debt = total_debt_map[p_end][2] if p_end in total_debt_map else None
        ebit = ebit_map[p_end][2] if p_end in ebit_map else None
        interest = interest_map[p_end][2] if p_end in interest_map else None

        rows.append((
            ticker, name, p_end, fy, fq,
            ocf, capex, fcf, buyback, debt_iss, tot_debt, ebit, interest,
            "SEC EDGAR XBRL",
        ))
    return rows


def run_sec_capex_etl() -> Dict[str, int]:
    all_rows = []
    errors = []
    for ticker, name, cik in TECH_COMPANIES:
        try:
            all_rows.extend(fetch_company_capex(ticker, name, cik))
            time.sleep(0.2)  # SEC fair-access rate limit (<10 req/sec)
        except Exception as exc:
            errors.append(f"{ticker}: {exc}")
    upserted = upsert_tech_capex(all_rows)
    return {"rows_upserted": upserted, "errors": "; ".join(errors)}
