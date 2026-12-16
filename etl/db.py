import os
from pathlib import Path
from typing import Iterable, Tuple
import psycopg2
from psycopg2.extras import execute_values
from dotenv import load_dotenv

load_dotenv()


def get_database_url() -> str:
    """Resolve DATABASE_URL from env or Streamlit secrets."""
    url = os.getenv("DATABASE_URL", "").strip()
    if not url:
        try:
            import streamlit as st
            if "DATABASE_URL" in st.secrets:
                url = str(st.secrets["DATABASE_URL"]).strip()
        except Exception:
            pass
    if not url:
        raise RuntimeError(
            "DATABASE_URL is not configured. Set it in environment variables or .streamlit/secrets.toml"
        )
    if "sslmode=" not in url:
        sep = "&" if "?" in url else "?"
        url = f"{url}{sep}sslmode=require"
    return url


def get_connection():
    return psycopg2.connect(get_database_url())


def init_schema() -> None:
    schema_path = Path(__file__).resolve().parent.parent / "sql" / "schema.sql"
    ddl = schema_path.read_text(encoding="utf-8")
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(ddl)
        conn.commit()


def upsert_macro_meta(rows: Iterable[Tuple[str, str, str, str, str, str]]) -> int:
    rows = list(rows)
    if not rows:
        return 0
    sql = """
        INSERT INTO macro_series_meta (series_id, title_zh, category, unit, frequency, source)
        VALUES %s
        ON CONFLICT (series_id) DO UPDATE SET
            title_zh = EXCLUDED.title_zh,
            category = EXCLUDED.category,
            unit = EXCLUDED.unit,
            frequency = EXCLUDED.frequency,
            source = EXCLUDED.source,
            updated_at = NOW();
    """
    with get_connection() as conn:
        with conn.cursor() as cur:
            execute_values(cur, sql, rows, page_size=200)
        conn.commit()
    return len(rows)


def upsert_macro_series(rows: Iterable[Tuple[str, str, float, str]]) -> int:
    rows = list(rows)
    if not rows:
        return 0
    sql = """
        INSERT INTO macro_series (series_id, obs_date, value, source)
        VALUES %s
        ON CONFLICT (series_id, obs_date) DO UPDATE SET
            value = EXCLUDED.value,
            source = EXCLUDED.source,
            updated_at = NOW();
    """
    with get_connection() as conn:
        with conn.cursor() as cur:
            execute_values(cur, sql, rows, page_size=1000)
        conn.commit()
    return len(rows)


def upsert_treasury_fiscal(rows: Iterable[Tuple[str, int, str, str, float, str]]) -> int:
    rows = list(rows)
    if not rows:
        return 0
    sql = """
        INSERT INTO treasury_fiscal (record_date, fiscal_year, line_item, category, amount_billion, source)
        VALUES %s
        ON CONFLICT (record_date, line_item) DO UPDATE SET
            fiscal_year = EXCLUDED.fiscal_year,
            category = EXCLUDED.category,
            amount_billion = EXCLUDED.amount_billion,
            source = EXCLUDED.source,
            updated_at = NOW();
    """
    with get_connection() as conn:
        with conn.cursor() as cur:
            execute_values(cur, sql, rows, page_size=500)
        conn.commit()
    return len(rows)


def upsert_tech_capex(rows: Iterable[Tuple]) -> int:
    rows = list(rows)
    if not rows:
        return 0
    sql = """
        INSERT INTO tech_capex_quarterly (
            ticker, company_name, period_end, fiscal_year, fiscal_quarter,
            ocf_billion, capex_billion, fcf_billion, buyback_billion,
            debt_issued_billion, total_debt_billion, ebit_billion,
            interest_expense_billion, source
        )
        VALUES %s
        ON CONFLICT (ticker, period_end) DO UPDATE SET
            company_name = EXCLUDED.company_name,
            fiscal_year = EXCLUDED.fiscal_year,
            fiscal_quarter = EXCLUDED.fiscal_quarter,
            ocf_billion = EXCLUDED.ocf_billion,
            capex_billion = EXCLUDED.capex_billion,
            fcf_billion = EXCLUDED.fcf_billion,
            buyback_billion = EXCLUDED.buyback_billion,
            debt_issued_billion = EXCLUDED.debt_issued_billion,
            total_debt_billion = EXCLUDED.total_debt_billion,
            ebit_billion = EXCLUDED.ebit_billion,
            interest_expense_billion = EXCLUDED.interest_expense_billion,
            source = EXCLUDED.source,
            updated_at = NOW();
    """
    with get_connection() as conn:
        with conn.cursor() as cur:
            execute_values(cur, sql, rows, page_size=200)
        conn.commit()
    return len(rows)


def upsert_market_valuation(rows: Iterable[Tuple]) -> int:
    rows = list(rows)
    if not rows:
        return 0
    sql = """
        INSERT INTO market_valuation (
            symbol, name, sector, price, market_cap_billion, trailing_pe, forward_pe, source
        )
        VALUES %s
        ON CONFLICT (symbol) DO UPDATE SET
            name = EXCLUDED.name,
            sector = EXCLUDED.sector,
            price = EXCLUDED.price,
            market_cap_billion = EXCLUDED.market_cap_billion,
            trailing_pe = EXCLUDED.trailing_pe,
            forward_pe = EXCLUDED.forward_pe,
            source = EXCLUDED.source,
            updated_at = NOW();
    """
    with get_connection() as conn:
        with conn.cursor() as cur:
            execute_values(cur, sql, rows, page_size=100)
        conn.commit()
    return len(rows)


def log_etl_run(job_name: str, status: str, rows_upserted: int, message: str = "") -> None:
    sql = """
        INSERT INTO etl_runs (job_name, status, rows_upserted, message)
        VALUES (%s, %s, %s, %s);
    """
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (job_name, status, rows_upserted, message[:1000]))
        conn.commit()
