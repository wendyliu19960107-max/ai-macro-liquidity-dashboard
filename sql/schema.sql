-- Neon PostgreSQL Schema for AI Supercycle & U.S. Dollar Liquidity Macro Dashboard
-- Safe to run multiple times (idempotent)

CREATE TABLE IF NOT EXISTS macro_series_meta (
    series_id TEXT PRIMARY KEY,
    title_zh TEXT NOT NULL,
    category TEXT NOT NULL,
    unit TEXT,
    frequency TEXT,
    source TEXT,
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS macro_series (
    series_id TEXT NOT NULL,
    obs_date DATE NOT NULL,
    value DOUBLE PRECISION NOT NULL,
    source TEXT NOT NULL DEFAULT 'FRED',
    updated_at TIMESTAMPTZ DEFAULT NOW(),
    PRIMARY KEY (series_id, obs_date)
);

CREATE INDEX IF NOT EXISTS idx_macro_series_date ON macro_series (series_id, obs_date DESC);

CREATE TABLE IF NOT EXISTS treasury_fiscal (
    record_date DATE NOT NULL,
    fiscal_year INT NOT NULL,
    line_item TEXT NOT NULL,
    category TEXT NOT NULL,
    amount_billion DOUBLE PRECISION NOT NULL,
    source TEXT NOT NULL DEFAULT 'U.S. Treasury Fiscal Data',
    updated_at TIMESTAMPTZ DEFAULT NOW(),
    PRIMARY KEY (record_date, line_item)
);

CREATE INDEX IF NOT EXISTS idx_treasury_fiscal_cat_date ON treasury_fiscal (category, record_date DESC);

CREATE TABLE IF NOT EXISTS tech_capex_quarterly (
    ticker TEXT NOT NULL,
    company_name TEXT NOT NULL,
    period_end DATE NOT NULL,
    fiscal_year INT,
    fiscal_quarter TEXT,
    ocf_billion DOUBLE PRECISION,
    capex_billion DOUBLE PRECISION,
    fcf_billion DOUBLE PRECISION,
    buyback_billion DOUBLE PRECISION,
    debt_issued_billion DOUBLE PRECISION,
    total_debt_billion DOUBLE PRECISION,
    ebit_billion DOUBLE PRECISION,
    interest_expense_billion DOUBLE PRECISION,
    source TEXT NOT NULL DEFAULT 'SEC EDGAR',
    updated_at TIMESTAMPTZ DEFAULT NOW(),
    PRIMARY KEY (ticker, period_end)
);

CREATE INDEX IF NOT EXISTS idx_tech_capex_ticker_date ON tech_capex_quarterly (ticker, period_end DESC);

CREATE TABLE IF NOT EXISTS market_valuation (
    symbol TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    sector TEXT,
    price DOUBLE PRECISION,
    market_cap_billion DOUBLE PRECISION,
    trailing_pe DOUBLE PRECISION,
    forward_pe DOUBLE PRECISION,
    source TEXT NOT NULL DEFAULT 'Yahoo Finance',
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS etl_runs (
    id SERIAL PRIMARY KEY,
    job_name TEXT NOT NULL,
    status TEXT NOT NULL,
    rows_upserted INT DEFAULT 0,
    message TEXT,
    ran_at TIMESTAMPTZ DEFAULT NOW()
);
