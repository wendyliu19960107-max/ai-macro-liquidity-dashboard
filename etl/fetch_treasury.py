from typing import Dict, List, Tuple
import requests

from etl.db import upsert_treasury_fiscal

BASE_URL = "https://api.fiscaldata.treasury.gov/services/api/fiscal_service"


def _fetch_mts_summary() -> List[Tuple[str, int, str, str, float, str]]:
    """Fetch Monthly Treasury Statement Table 5 / Table 4 key deficit & entitlement lines."""
    rows: List[Tuple[str, int, str, str, float, str]] = []
    # MTS Table 5: Outlays by Function / Agency & Total Deficit
    url_t5 = f"{BASE_URL}/v1/accounting/mts/mts_table_5"
    params = {
        "fields": "record_date,record_fiscal_year,classification_desc,current_month_gross_outly_amt,current_fytd_net_outly_amt",
        "filter": "record_date:gte:2022-01-01",
        "sort": "-record_date",
        "page[size]": 1000,
    }
    resp = requests.get(url_t5, params=params, timeout=30)
    resp.raise_for_status()
    data = resp.json().get("data", [])

    target_keywords = {
        "Total--Outlays": ("Total Outlays (总支出)", "fiscal_deficit"),
        "Total--Receipts": ("Total Receipts (总收入)", "fiscal_deficit"),
        "Total--Surplus (+) or Deficit (-)": ("Total Deficit (联邦赤字)", "fiscal_deficit"),
        "Net Interest": ("Net Interest (净利息)", "fiscal_deficit"),
        "Social Security": ("Social Security (社保)", "entitlements"),
        "Medicare": ("Medicare (老年医保)", "entitlements"),
        "Health": ("Health / Medicaid (医疗补助)", "entitlements"),
    }

    for rec in data:
        desc = (rec.get("classification_desc") or "").strip()
        for key, (label, cat) in target_keywords.items():
            if desc == key or (key in ("Net Interest", "Social Security", "Medicare") and desc.startswith(f"Total--{key}")):
                val = rec.get("current_fytd_net_outly_amt") or rec.get("current_month_gross_outly_amt")
                if val in (None, "null", ""):
                    continue
                try:
                    amt_b = float(val) / 1e9
                    fy = int(rec.get("record_fiscal_year") or rec["record_date"][:4])
                    rows.append((rec["record_date"], fy, label, cat, amt_b, "Treasury MTS"))
                except (ValueError, TypeError):
                    continue
                break

    # MTS Table 1: Summary of Receipts, Outlays, and the Deficit/Surplus (reliable monthly totals)
    url_t1 = f"{BASE_URL}/v1/accounting/mts/mts_table_1"
    params_t1 = {
        "fields": "record_date,record_fiscal_year,classification_desc,current_month_gross_rcpt_amt,current_month_gross_outly_amt,current_month_dfct_sur_amt",
        "filter": "record_date:gte:2021-01-01",
        "sort": "-record_date",
        "page[size]": 500,
    }
    resp1 = requests.get(url_t1, params=params_t1, timeout=30)
    if resp1.ok:
        for rec in resp1.json().get("data", []):
            desc = (rec.get("classification_desc") or "").strip()
            if "Total" not in desc and "FY" not in desc:
                continue
            r_date = rec["record_date"]
            fy = int(rec.get("record_fiscal_year") or r_date[:4])
            for fld, label in [
                ("current_month_gross_rcpt_amt", "Monthly Receipts (月度收入)"),
                ("current_month_gross_outly_amt", "Monthly Outlays (月度支出)"),
                ("current_month_dfct_sur_amt", "Monthly Surplus/Deficit (月度盈余/赤字)"),
            ]:
                v = rec.get(fld)
                if v not in (None, "null", ""):
                    try:
                        rows.append((r_date, fy, label, "monthly_budget", float(v) / 1e9, "Treasury MTS T1"))
                    except (ValueError, TypeError):
                        pass
    return rows


def _fetch_mspd_debt_supply() -> List[Tuple[str, int, str, str, float, str]]:
    """Fetch Monthly Statement of the Public Debt (Bills, Notes, Bonds, TIPS, FRNs)."""
    url = f"{BASE_URL}/v1/debt/mspd/mspd_table_1"
    params = {
        "fields": "record_date,record_fiscal_year,security_type_desc,total_mil_amt",
        "filter": "record_date:gte:2021-01-01",
        "sort": "-record_date",
        "page[size]": 1000,
    }
    resp = requests.get(url, params=params, timeout=30)
    resp.raise_for_status()
    rows: List[Tuple[str, int, str, str, float, str]] = []
    wanted = {
        "Treasury Bills": "Treasury Bills (短债)",
        "Treasury Notes": "Treasury Notes (中期国债)",
        "Treasury Bonds": "Treasury Bonds (长期国债)",
        "Treasury Inflation-Protected Securities (TIPS)": "TIPS (通胀保值债)",
        "Treasury Floating Rate Notes (FRN)": "FRN (浮息债)",
        "Total Marketable": "Total Marketable (可流通美债合计)",
        "Total Public Debt Outstanding": "Total Public Debt (未偿美债总额)",
    }
    for rec in resp.json().get("data", []):
        sec = (rec.get("security_type_desc") or "").strip()
        if sec in wanted:
            val = rec.get("total_mil_amt")
            if val in (None, "null", ""):
                continue
            try:
                amt_b = float(val) / 1000.0  # Million -> Billion
                fy = int(rec.get("record_fiscal_year") or rec["record_date"][:4])
                rows.append((rec["record_date"], fy, wanted[sec], "debt_supply", amt_b, "Treasury MSPD"))
            except (ValueError, TypeError):
                continue
    return rows


def _fetch_dts_tga() -> List[Tuple[str, int, str, str, float, str]]:
    """Fetch Daily Treasury Statement TGA Closing Balance."""
    url = f"{BASE_URL}/v1/accounting/dts/operating_cash_balance"
    params = {
        "fields": "record_date,record_fiscal_year,account_type,close_today_bal",
        "filter": "record_date:gte:2023-01-01",
        "sort": "-record_date",
        "page[size]": 1000,
    }
    resp = requests.get(url, params=params, timeout=30)
    resp.raise_for_status()
    rows: List[Tuple[str, int, str, str, float, str]] = []
    for rec in resp.json().get("data", []):
        acct = (rec.get("account_type") or "").strip()
        if "Treasury General Account" in acct or "Closing Balance" in acct:
            val = rec.get("close_today_bal")
            if val in (None, "null", ""):
                continue
            try:
                amt_b = float(val) / 1000.0  # Million -> Billion
                fy = int(rec.get("record_fiscal_year") or rec["record_date"][:4])
                rows.append((rec["record_date"], fy, "TGA Closing Balance (财政部一般账户)", "tga_daily", amt_b, "Treasury DTS"))
            except (ValueError, TypeError):
                continue
    return rows


def run_treasury_etl() -> Dict[str, int]:
    all_rows: List[Tuple[str, int, str, str, float, str]] = []
    errors = []
    for fn in (_fetch_mts_summary, _fetch_mspd_debt_supply, _fetch_dts_tga):
        try:
            all_rows.extend(fn())
        except Exception as exc:
            errors.append(f"{fn.__name__}: {exc}")

    # Deduplicate by (record_date, line_item) keeping latest
    dedup = {(r[0], r[2]): r for r in all_rows}
    upserted = upsert_treasury_fiscal(dedup.values())
    return {"rows_upserted": upserted, "errors": "; ".join(errors)}
