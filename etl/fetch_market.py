from typing import Dict, List, Tuple
import yfinance as yf

from etl.db import upsert_market_valuation

TRACKED_SYMBOLS: List[Tuple[str, str, str]] = [
    ("SPY", "标普 500 ETF (SPY)", "Index"),
    ("XLK", "科技精选行业 ETF (XLK)", "Technology"),
    ("XLY", "可选消费 ETF (XLY)", "Consumer Discretionary"),
    ("XLP", "必需消费 ETF (XLP)", "Consumer Staples"),
    ("AAPL", "苹果 (Apple)", "Technology"),
    ("MSFT", "微软 (Microsoft)", "Technology"),
    ("NVDA", "英伟达 (NVIDIA)", "Technology"),
    ("AMZN", "亚马逊 (Amazon)", "Consumer / Cloud"),
    ("GOOGL", "Alphabet", "Communication / AI"),
    ("META", "Meta Platforms", "Communication / AI"),
    ("AVGO", "博通 (Broadcom)", "Semiconductors"),
    ("ORCL", "甲骨文 (Oracle)", "Cloud / Infra"),
]


def run_market_etl() -> Dict[str, int]:
    rows = []
    errors = []
    for sym, name, sector in TRACKED_SYMBOLS:
        try:
            t = yf.Ticker(sym)
            info = t.info or {}
            price = info.get("regularMarketPrice") or info.get("currentPrice") or info.get("navPrice")
            mcap = info.get("marketCap")
            mcap_b = float(mcap) / 1e9 if mcap else None
            t_pe = info.get("trailingPE")
            f_pe = info.get("forwardPE")
            rows.append((
                sym,
                name,
                sector,
                float(price) if price is not None else None,
                mcap_b,
                float(t_pe) if t_pe is not None else None,
                float(f_pe) if f_pe is not None else None,
                "Yahoo Finance",
            ))
        except Exception as exc:
            errors.append(f"{sym}: {exc}")
    upserted = upsert_market_valuation(rows)
    return {"rows_upserted": upserted, "errors": "; ".join(errors)}
