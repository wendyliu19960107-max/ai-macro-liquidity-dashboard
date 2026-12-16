import io
import os
from typing import Dict, List, Tuple
import pandas as pd
import requests

from etl.db import upsert_macro_meta, upsert_macro_series

# (series_id, title_zh, category, unit, frequency, source)
FRED_SERIES_CATALOG: List[Tuple[str, str, str, str, str, str]] = [
    # 1. 美联储政策利率与美元流动性
    ("EFFR", "有效联邦基金利率 (EFFR)", "liquidity", "%", "Daily", "FRED / NY Fed"),
    ("SOFR", "有担保隔夜融资利率 (SOFR)", "liquidity", "%", "Daily", "FRED / NY Fed"),
    ("DFEDTARU", "联邦基金目标利率上限", "liquidity", "%", "Daily", "FRED / Federal Reserve"),
    ("DFEDTARL", "联邦基金目标利率下限", "liquidity", "%", "Daily", "FRED / Federal Reserve"),
    ("WRESBAL", "美联储银行准备金余额", "liquidity", "Million USD", "Weekly", "FRED / H.4.1"),
    ("WTREGEN", "财政部一般账户 (TGA) 周均余额", "liquidity", "Million USD", "Weekly", "FRED / H.4.1"),
    # 2. 通货膨胀 (PCE & CPI)
    ("PCEPI", "个人消费支出价格指数 (PCE)", "inflation", "Index 2017=100", "Monthly", "FRED / BEA"),
    ("PCEPILFE", "核心 PCE 价格指数", "inflation", "Index 2017=100", "Monthly", "FRED / BEA"),
    ("PCETRIM12M159SFRBDAL", "达拉斯联储截尾均值 PCE (12M)", "inflation", "% YoY", "Monthly", "FRED / Dallas Fed"),
    ("CPIAUCSL", "城市消费者物价指数 (CPI)", "inflation", "Index 1982-84=100", "Monthly", "FRED / BLS"),
    ("CPILFESL", "核心 CPI 价格指数", "inflation", "Index 1982-84=100", "Monthly", "FRED / BLS"),
    ("MEDCPIM158SFRBCLE", "克利夫兰联储中位数 CPI (月率折年)", "inflation", "% SAAR", "Monthly", "FRED / Cleveland Fed"),
    ("TRMMEANCPIM158SFRBCLE", "克利夫兰联储 16% 截尾均值 CPI (月率折年)", "inflation", "% SAAR", "Monthly", "FRED / Cleveland Fed"),
    # 3. 就业市场 (非农 & JOLTS & 主街压力)
    ("PAYEMS", "美国非农就业总人数 (NFP)", "labor", "Thousands", "Monthly", "FRED / BLS"),
    ("USPRIV", "私人部门非农就业人数", "labor", "Thousands", "Monthly", "FRED / BLS"),
    ("USGOVT", "政府部门就业人数", "labor", "Thousands", "Monthly", "FRED / BLS"),
    ("CES6562000001", "医疗保健和社会援助就业人数", "labor", "Thousands", "Monthly", "FRED / BLS"),
    ("CES6000000001", "专业和商业服务就业人数", "labor", "Thousands", "Monthly", "FRED / BLS"),
    ("MANEMP", "制造业就业人数", "labor", "Thousands", "Monthly", "FRED / BLS"),
    ("USCONS", "建筑业就业人数", "labor", "Thousands", "Monthly", "FRED / BLS"),
    ("USINFO", "信息业就业人数", "labor", "Thousands", "Monthly", "FRED / BLS"),
    ("USLAH", "休闲和酒店业就业人数", "labor", "Thousands", "Monthly", "FRED / BLS"),
    ("JTSJOR", "JOLTS 职位空缺率", "labor", "%", "Monthly", "FRED / BLS"),
    ("JTSHIR", "JOLTS 雇佣率", "labor", "%", "Monthly", "FRED / BLS"),
    ("JTSQUR", "JOLTS 主动辞职率", "labor", "%", "Monthly", "FRED / BLS"),
    ("JTSLDR", "JOLTS 裁员和解雇率", "labor", "%", "Monthly", "FRED / BLS"),
    ("UNRATE", "美国失业率 (U-3)", "labor", "%", "Monthly", "FRED / BLS"),
    ("UEMP27OV", "长期失业人数 (27周及以上)", "labor", "Thousands", "Monthly", "FRED / BLS"),
    ("MORTGAGE30US", "30 年期固定房贷利率", "labor", "%", "Weekly", "FRED / Freddie Mac"),
    # 4. 美债收益率与实际利率
    ("DGS10", "10 年期美国国债名义收益率", "rates", "%", "Daily", "FRED / Treasury"),
    ("DGS2", "2 年期美国国债名义收益率", "rates", "%", "Daily", "FRED / Treasury"),
    ("DFII10", "10 年期 TIPS 实际收益率", "rates", "%", "Daily", "FRED / Treasury"),
    ("T10YIE", "10 年期盈亏平衡通胀预期 (Breakeven)", "rates", "%", "Daily", "FRED / St. Louis Fed"),
    # 5. AI 宏观投资与 GDP
    ("GDP", "美国名义 GDP (季调折年)", "macro_ai", "Billion USD", "Quarterly", "FRED / BEA"),
    ("GDPC1", "美国实际 GDP (2017年链式美元)", "macro_ai", "Billion 2017 USD", "Quarterly", "FRED / BEA"),
    ("Y033RC1Q027SBEA", "私人固定投资: 信息处理设备", "macro_ai", "Billion USD", "Quarterly", "FRED / BEA"),
    ("B985RC1Q027SBEA", "私人固定投资: 软件", "macro_ai", "Billion USD", "Quarterly", "FRED / BEA"),
]


def _fetch_single_series(series_id: str, start_date: str = "2015-01-01") -> List[Tuple[str, str, float, str]]:
    api_key = os.getenv("FRED_API_KEY", "").strip()
    if api_key:
        url = "https://api.stlouisfed.org/fred/series/observations"
        params = {
            "series_id": series_id,
            "api_key": api_key,
            "file_type": "json",
            "observation_start": start_date,
        }
        resp = requests.get(url, params=params, timeout=25)
        resp.raise_for_status()
        obs = resp.json().get("observations", [])
        rows = []
        for item in obs:
            val_str = item.get("value", ".")
            if val_str in (".", "", None):
                continue
            try:
                rows.append((series_id, item["date"], float(val_str), "FRED API"))
            except ValueError:
                continue
        return rows

    # Fallback: FRED public CSV endpoint (no API key required)
    csv_url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}&cosd={start_date}"
    resp = requests.get(csv_url, timeout=25)
    resp.raise_for_status()
    df = pd.read_csv(io.StringIO(resp.text))
    if df.shape[1] < 2:
        return []
    date_col, val_col = df.columns[0], df.columns[1]
    df[val_col] = pd.to_numeric(df[val_col], errors="coerce")
    df = df.dropna(subset=[date_col, val_col])
    return [
        (series_id, str(d)[:10], float(v), "FRED CSV")
        for d, v in zip(df[date_col], df[val_col])
    ]


def run_fred_etl(start_date: str = "2015-01-01") -> Dict[str, int]:
    upsert_macro_meta(FRED_SERIES_CATALOG)
    total_rows = 0
    failed = []
    for series_id, *_ in FRED_SERIES_CATALOG:
        try:
            rows = _fetch_single_series(series_id, start_date=start_date)
            if rows:
                total_rows += upsert_macro_series(rows)
        except Exception as exc:
            failed.append(f"{series_id}: {exc}")
    return {"rows_upserted": total_rows, "failed_count": len(failed), "errors": "; ".join(failed[:5])}
