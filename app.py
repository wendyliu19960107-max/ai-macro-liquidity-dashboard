import os
from datetime import date, timedelta
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st

from etl.db import get_connection, init_schema

st.set_page_config(
    page_title="AI 超级周期与美元流动性 · 实时宏观看板",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

# 机构路演版浅色视觉规范
PALETTE = {
    "navy": "#1B365D",
    "blue": "#2563EB",
    "sky": "#0EA5E9",
    "amber": "#D97706",
    "red": "#DC2626",
    "emerald": "#059669",
    "slate": "#64748B",
    "grid": "#E2E8F0",
}

st.markdown(
    """
    <style>
    .block-container { padding-top: 1.5rem; padding-bottom: 2rem; }
    div[data-testid="stMetric"] {
        background-color: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 10px;
        padding: 12px 16px;
        box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
    }
    .section-note {
        font-size: 0.85rem;
        color: #475569;
        margin-top: -0.4rem;
        margin-bottom: 0.8rem;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


def _base_layout(fig: go.Figure, title: str, yaxis_title: str = "", height: int = 380) -> go.Figure:
    fig.update_layout(
        title=dict(text=title, font=dict(size=15, color="#0F172A")),
        height=height,
        margin=dict(l=16, r=16, t=48, b=24),
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        hovermode="x unified",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0, font=dict(size=11)),
        xaxis=dict(showgrid=False, linecolor="#CBD5E1"),
        yaxis=dict(title=yaxis_title, gridcolor=PALETTE["grid"], zerolinecolor="#CBD5E1"),
    )
    return fig


@st.cache_data(ttl=600)
def load_macro_series(series_ids: tuple, start_date: str) -> pd.DataFrame:
    placeholders = ",".join(["%s"] * len(series_ids))
    sql = f"""
        SELECT series_id, obs_date, value
        FROM macro_series
        WHERE series_id IN ({placeholders}) AND obs_date >= %s
        ORDER BY obs_date ASC;
    """
    with get_connection() as conn:
        df = pd.read_sql(sql, conn, params=(*series_ids, start_date))
    if df.empty:
        return df
    df["obs_date"] = pd.to_datetime(df["obs_date"])
    return df.pivot(index="obs_date", columns="series_id", values="value").sort_index()


@st.cache_data(ttl=600)
def load_treasury_fiscal(start_date: str) -> pd.DataFrame:
    sql = """
        SELECT record_date, fiscal_year, line_item, category, amount_billion
        FROM treasury_fiscal
        WHERE record_date >= %s
        ORDER BY record_date ASC;
    """
    with get_connection() as conn:
        df = pd.read_sql(sql, conn, params=(start_date,))
    if not df.empty:
        df["record_date"] = pd.to_datetime(df["record_date"])
    return df


@st.cache_data(ttl=600)
def load_tech_capex() -> pd.DataFrame:
    sql = """
        SELECT ticker, company_name, period_end, fiscal_year, fiscal_quarter,
               ocf_billion, capex_billion, fcf_billion, buyback_billion,
               debt_issued_billion, total_debt_billion, ebit_billion, interest_expense_billion
        FROM tech_capex_quarterly
        ORDER BY period_end ASC;
    """
    with get_connection() as conn:
        df = pd.read_sql(sql, conn)
    if not df.empty:
        df["period_end"] = pd.to_datetime(df["period_end"])
    return df


@st.cache_data(ttl=600)
def load_market_valuation() -> pd.DataFrame:
    sql = """
        SELECT symbol, name, sector, price, market_cap_billion, trailing_pe, forward_pe, updated_at
        FROM market_valuation
        ORDER BY market_cap_billion DESC NULLS LAST;
    """
    with get_connection() as conn:
        return pd.read_sql(sql, conn)


@st.cache_data(ttl=120)
def load_etl_status() -> pd.DataFrame:
    sql = """
        SELECT job_name, status, rows_upserted, message, ran_at
        FROM etl_runs
        ORDER BY ran_at DESC
        LIMIT 12;
    """
    with get_connection() as conn:
        return pd.read_sql(sql, conn)


def _latest_val(df: pd.DataFrame, col: str):
    if df.empty or col not in df.columns:
        return None, None
    s = df[col].dropna()
    if s.empty:
        return None, None
    last = float(s.iloc[-1])
    prev = float(s.iloc[-2]) if len(s) >= 2 else None
    return last, (last - prev if prev is not None else None)


# ---------------- Sidebar ----------------
with st.sidebar:
    st.title("🌐 宏观看板控制台")
    st.caption("数据架构：GitHub Actions → Neon PostgreSQL → Streamlit")

    range_opt = st.selectbox(
        "历史回溯区间",
        ["近 1 年", "近 3 年", "近 5 年", "2015 年至今"],
        index=1,
    )
    days_map = {"近 1 年": 365, "近 3 年": 365 * 3, "近 5 年": 365 * 5}
    start_date = (
        "2015-01-01"
        if range_opt == "2015 年至今"
        else (date.today() - timedelta(days=days_map[range_opt])).isoformat()
    )

    col_b1, col_b2 = st.columns(2)
    if col_b1.button("🔄 刷新缓存", use_container_width=True):
        st.cache_data.clear()
        st.rerun()

    if col_b2.button("⚡ 抓取更新", use_container_width=True):
        with st.spinner("正在从 FRED / Treasury / SEC / Yahoo 同步至 Neon..."):
            try:
                from etl.run_all import run_all
                run_all(only="all")
                st.cache_data.clear()
                st.success("Neon 数据同步完成")
                st.rerun()
            except Exception as e:
                st.error(f"同步失败: {e}")

    st.divider()
    st.subheader("最近 ETL 同步状态")
    try:
        etl_df = load_etl_status()
        if etl_df.empty:
            st.info("暂无同步记录。请先运行 `python -m etl.run_all` 或点击上方「抓取更新」。")
        else:
            latest_by_job = etl_df.drop_duplicates(subset=["job_name"]).copy()
            latest_by_job["ran_at"] = pd.to_datetime(latest_by_job["ran_at"]).dt.strftime("%m-%d %H:%M")
            st.dataframe(
                latest_by_job[["job_name", "status", "rows_upserted", "ran_at"]],
                hide_index=True,
                use_container_width=True,
            )
    except Exception as e:
        st.warning(f"无法读取 Neon 状态（请检查 DATABASE_URL 与 schema 初始化）: {e}")
        if st.button("初始化 Neon 表结构"):
            init_schema()
            st.success("Schema 初始化成功")
            st.rerun()

# ---------------- Header & Top KPIs ----------------
st.title("AI 超级周期与美元流动性 · 实时宏观看板")
st.markdown(
    '<div class="section-note">覆盖科技巨头 AI CapEx、美债供给与财政赤字、PCE/CPI 通胀、非农就业与美联储流动性</div>',
    unsafe_allow_html=True,
)

try:
    df_kpi = load_macro_series(
        ("DFII10", "EFFR", "PCEPILFE", "PAYEMS", "WTREGEN", "DGS10"),
        (date.today() - timedelta(days=500)).isoformat(),
    )
    df_capex_all = load_tech_capex()
except Exception as exc:
    st.error(f"连接 Neon 数据库失败，请确认 `.streamlit/secrets.toml` 或环境变量中的 `DATABASE_URL` 已正确配置。\n\n错误详情：`{exc}`")
    st.stop()

k1, k2, k3, k4, k5 = st.columns(5)

real10, d_real10 = _latest_val(df_kpi, "DFII10")
k1.metric(
    "10Y 实际利率 (TIPS)",
    f"{real10:.2f}%" if real10 is not None else "—",
    f"{d_real10*100:+.1f} bps" if d_real10 is not None else None,
)

effr, d_effr = _latest_val(df_kpi, "EFFR")
k2.metric(
    "有效联邦基金利率 (EFFR)",
    f"{effr:.2f}%" if effr is not None else "—",
    f"{d_effr*100:+.1f} bps" if d_effr is not None else None,
)

pce_yoy = None
pce_delta = None
if not df_kpi.empty and "PCEPILFE" in df_kpi.columns:
    pce_s = df_kpi["PCEPILFE"].dropna().pct_change(12) * 100
    if not pce_s.dropna().empty:
        pce_yoy = float(pce_s.dropna().iloc[-1])
        if len(pce_s.dropna()) >= 2:
            pce_delta = pce_yoy - float(pce_s.dropna().iloc[-2])
k3.metric(
    "核心 PCE 同比",
    f"{pce_yoy:.2f}%" if pce_yoy is not None else "—",
    f"{pce_delta:+.2f} pct" if pce_delta is not None else None,
    delta_color="inverse",
)

nfp_chg = None
if not df_kpi.empty and "PAYEMS" in df_kpi.columns:
    nfp_d = df_kpi["PAYEMS"].dropna().diff()
    if not nfp_d.dropna().empty:
        nfp_chg = float(nfp_d.dropna().iloc[-1])
k4.metric(
    "最新非农月度净增",
    f"{nfp_chg:+,.0f} 千人" if nfp_chg is not None else "—",
)

ttm_capex = None
if not df_capex_all.empty:
    latest_4q = df_capex_all.sort_values("period_end").groupby("ticker").tail(4)
    ttm_capex = latest_4q["capex_billion"].sum()
k5.metric(
    "五大科技巨头 TTM CapEx",
    f"${ttm_capex:,.1f}B" if ttm_capex is not None and ttm_capex > 0 else "—",
)

# ---------------- Main Tabs ----------------
tab_capex, tab_treasury, tab_infl, tab_labor, tab_liq = st.tabs([
    "🤖 科技巨头 AI CAPEX",
    "🏛️ 美债供给与财政赤字",
    "📈 通胀 PCE / CPI",
    "👷 非农与就业市场",
    "💧 联储流动性与 AI 宏观投资",
])

# === TAB 1: TECH AI CAPEX ===
with tab_capex:
    if df_capex_all.empty:
        st.info("`tech_capex_quarterly` 暂无数据，请运行 ETL 抓取 SEC EDGAR 财报数据。")
    else:
        tickers = sorted(df_capex_all["ticker"].unique().tolist())
        c1, c2 = st.columns([3, 1])
        sel_tickers = c1.multiselect("选择追踪的科技巨头", tickers, default=tickers)
        agg_mode = c2.radio("统计口径", ["单季 (Quarterly)", "TTM 滚动 4 季"], horizontal=True)

        sub = df_capex_all[df_capex_all["ticker"].isin(sel_tickers)].copy()
        if agg_mode == "TTM 滚动 4 季":
            sub = sub.sort_values(["ticker", "period_end"])
            for col in ["ocf_billion", "capex_billion", "fcf_billion", "buyback_billion", "debt_issued_billion"]:
                sub[col] = sub.groupby("ticker")[col].transform(lambda s: s.rolling(4, min_periods=4).sum())

        grouped = (
            sub.groupby("period_end")[["ocf_billion", "capex_billion", "fcf_billion", "buyback_billion", "debt_issued_billion"]]
            .sum(min_count=1)
            .reset_index()
            .dropna(subset=["capex_billion"])
        )

        col_l, col_r = st.columns(2)
        with col_l:
            fig1 = go.Figure()
            fig1.add_trace(go.Bar(x=grouped["period_end"], y=grouped["ocf_billion"], name="经营现金流 (OCF)", marker_color=PALETTE["navy"]))
            fig1.add_trace(go.Bar(x=grouped["period_end"], y=grouped["capex_billion"], name="资本开支 (CapEx)", marker_color=PALETTE["amber"]))
            fig1.add_trace(go.Scatter(x=grouped["period_end"], y=grouped["fcf_billion"], name="自由现金流 (FCF)", mode="lines+markers", line=dict(color=PALETTE["red"], width=2.5)))
            fig1.update_layout(barmode="group")
            st.plotly_chart(_base_layout(fig1, f"所选科技巨头合计：OCF vs CapEx vs FCF ({agg_mode})", "十亿美元 (USD Bn)"), use_container_width=True)

        with col_r:
            fig2 = go.Figure()
            fig2.add_trace(go.Bar(x=grouped["period_end"], y=grouped["buyback_billion"], name="股票回购现金支出", marker_color=PALETTE["blue"]))
            fig2.add_trace(go.Bar(x=grouped["period_end"], y=grouped["debt_issued_billion"], name="长期债务发行", marker_color=PALETTE["red"]))
            fig2.update_layout(barmode="group")
            st.plotly_chart(_base_layout(fig2, f"资本配置：股票回购 vs 债务融资 ({agg_mode})", "十亿美元 (USD Bn)"), use_container_width=True)

        st.subheader("分企业最新季度现金流、CapEx 与偿债能力对比")
        latest_co = df_capex_all[df_capex_all["ticker"].isin(sel_tickers)].sort_values("period_end").groupby("ticker").tail(1).copy()
        latest_co["利息保障倍数 (EBIT/Interest)"] = (latest_co["ebit_billion"] / latest_co["interest_expense_billion"]).round(2)
        disp_cols = {
            "ticker": "代码",
            "company_name": "公司",
            "period_end": "报告期",
            "ocf_billion": "单季 OCF ($B)",
            "capex_billion": "单季 CapEx ($B)",
            "fcf_billion": "单季 FCF ($B)",
            "buyback_billion": "单季回购 ($B)",
            "total_debt_billion": "长期债务 ($B)",
            "利息保障倍数 (EBIT/Interest)": "利息保障倍数",
        }
        show_df = latest_co[list(disp_cols.keys())].rename(columns=disp_cols)
        show_df["报告期"] = show_df["报告期"].dt.strftime("%Y-%m-%d")
        st.dataframe(show_df, hide_index=True, use_container_width=True)

        df_mkt = load_market_valuation()
        if not df_mkt.empty:
            st.subheader("市场定价：科技精选行业 vs 标普大盘及消费估值")
            fig_pe = go.Figure()
            fig_pe.add_trace(go.Bar(x=df_mkt["symbol"], y=df_mkt["trailing_pe"], name="Trailing P/E", marker_color=PALETTE["slate"]))
            fig_pe.add_trace(go.Bar(x=df_mkt["symbol"], y=df_mkt["forward_pe"], name="Forward P/E (FY1)", marker_color=PALETTE["blue"]))
            fig_pe.update_layout(barmode="group")
            st.plotly_chart(_base_layout(fig_pe, "核心 ETF 与科技巨头市盈率对比 (Yahoo Finance)", "倍 (x)", height=340), use_container_width=True)

# === TAB 2: TREASURY SUPPLY & DEFICIT ===
with tab_treasury:
    df_tr = load_treasury_fiscal(start_date)
    df_rates = load_macro_series(("DGS10", "DGS2", "DFII10", "T10YIE"), start_date)

    col1, col2 = st.columns(2)
    with col1:
        if not df_tr.empty:
            mb = df_tr[df_tr["category"] == "monthly_budget"].pivot(index="record_date", columns="line_item", values="amount_billion").sort_index()
            if not mb.empty:
                fig_b = go.Figure()
                for col_name, color in [
                    ("Monthly Receipts (月度收入)", PALETTE["emerald"]),
                    ("Monthly Outlays (月度支出)", PALETTE["navy"]),
                    ("Monthly Surplus/Deficit (月度盈余/赤字)", PALETTE["red"]),
                ]:
                    if col_name in mb.columns:
                        fig_b.add_trace(go.Bar(x=mb.index, y=mb[col_name], name=col_name, marker_color=color))
                fig_b.update_layout(barmode="group")
                st.plotly_chart(_base_layout(fig_b, "美国联邦月度财政收支与赤字 (Treasury MTS)", "十亿美元 (USD Bn)"), use_container_width=True)
        else:
            st.info("暂无财政部 MTS 数据。")

    with col2:
        if not df_tr.empty:
            ds = df_tr[df_tr["category"] == "debt_supply"].pivot(index="record_date", columns="line_item", values="amount_billion").sort_index()
            if not ds.empty:
                fig_d = go.Figure()
                stack_items = [
                    ("Treasury Bills (短债)", PALETTE["amber"]),
                    ("Treasury Notes (中期国债)", PALETTE["blue"]),
                    ("Treasury Bonds (长期国债)", PALETTE["navy"]),
                    ("TIPS (通胀保值债)", PALETTE["emerald"]),
                    ("FRN (浮息债)", PALETTE["sky"]),
                ]
                for item, color in stack_items:
                    if item in ds.columns:
                        fig_d.add_trace(go.Scatter(x=ds.index, y=ds[item], name=item, stackgroup="one", line=dict(width=0.5, color=color)))
                st.plotly_chart(_base_layout(fig_d, "可流通美债存量结构：短债 vs 中长债供给 (MSPD)", "十亿美元 (USD Bn)"), use_container_width=True)

    col3, col4 = st.columns(2)
    with col3:
        if not df_rates.empty:
            fig_r = go.Figure()
            for col_name, label, color in [
                ("DGS10", "10Y 名义收益率", PALETTE["navy"]),
                ("DFII10", "10Y 实际利率 (TIPS)", PALETTE["blue"]),
                ("T10YIE", "10Y 盈亏平衡通胀 (Breakeven)", PALETTE["amber"]),
                ("DGS2", "2Y 名义收益率", PALETTE["slate"]),
            ]:
                if col_name in df_rates.columns:
                    fig_r.add_trace(go.Scatter(x=df_rates.index, y=df_rates[col_name], name=label, mode="lines", line=dict(color=color, width=2)))
            st.plotly_chart(_base_layout(fig_r, "美债收益率拆解：名义利率 = 实际利率 + Breakeven", "%"), use_container_width=True)

    with col4:
        if not df_tr.empty:
            tga = df_tr[df_tr["category"] == "tga_daily"].sort_values("record_date")
            if not tga.empty:
                fig_tga = go.Figure()
                fig_tga.add_trace(go.Scatter(
                    x=tga["record_date"], y=tga["amount_billion"],
                    name="TGA 日度收盘余额", fill="tozeroy",
                    line=dict(color=PALETTE["sky"], width=2),
                ))
                st.plotly_chart(_base_layout(fig_tga, "财政部一般账户 (TGA) 日度现金余额 (DTS)", "十亿美元 (USD Bn)"), use_container_width=True)

# === TAB 3: INFLATION (PCE / CPI) ===
with tab_infl:
    df_inf = load_macro_series(
        ("PCEPI", "PCEPILFE", "PCETRIM12M159SFRBDAL", "CPIAUCSL", "CPILFESL", "MEDCPIM158SFRBCLE", "TRMMEANCPIM158SFRBCLE"),
        "2019-01-01",
    )
    if df_inf.empty:
        st.info("暂无通胀数据。")
    else:
        pce_yoy_df = pd.DataFrame(index=df_inf.index)
        if "PCEPI" in df_inf:
            pce_yoy_df["整体 PCE 同比"] = df_inf["PCEPI"].pct_change(12) * 100
        if "PCEPILFE" in df_inf:
            pce_yoy_df["核心 PCE 同比"] = df_inf["PCEPILFE"].pct_change(12) * 100
        if "PCETRIM12M159SFRBDAL" in df_inf:
            pce_yoy_df["达拉斯截尾均值 PCE"] = df_inf["PCETRIM12M159SFRBDAL"]
        pce_yoy_df = pce_yoy_df.loc[pce_yoy_df.index >= start_date]

        cpi_mom_df = pd.DataFrame(index=df_inf.index)
        if "CPIAUCSL" in df_inf:
            cpi_mom_df["整体 CPI 季调环比"] = df_inf["CPIAUCSL"].pct_change(1) * 100
        if "CPILFESL" in df_inf:
            cpi_mom_df["核心 CPI 季调环比"] = df_inf["CPILFESL"].pct_change(1) * 100
        cpi_mom_df = cpi_mom_df.loc[cpi_mom_df.index >= start_date].tail(18)

        ci1, ci2 = st.columns(2)
        with ci1:
            fig_p = go.Figure()
            for col_name, color in [("整体 PCE 同比", PALETTE["navy"]), ("核心 PCE 同比", PALETTE["red"]), ("达拉斯截尾均值 PCE", PALETTE["amber"])]:
                if col_name in pce_yoy_df.columns:
                    fig_p.add_trace(go.Scatter(x=pce_yoy_df.index, y=pce_yoy_df[col_name], name=col_name, mode="lines", line=dict(color=color, width=2.2)))
            fig_p.add_hline(y=2.0, line_dash="dash", line_color="#94A3B8", annotation_text="美联储长期目标 2%")
            st.plotly_chart(_base_layout(fig_p, "个人消费支出价格指数 (PCE) 同比增速", "% YoY"), use_container_width=True)

        with ci2:
            fig_c = go.Figure()
            for col_name, color in [("整体 CPI 季调环比", PALETTE["blue"]), ("核心 CPI 季调环比", PALETTE["red"])]:
                if col_name in cpi_mom_df.columns:
                    fig_c.add_trace(go.Bar(x=cpi_mom_df.index, y=cpi_mom_df[col_name], name=col_name, marker_color=color))
            fig_c.update_layout(barmode="group")
            st.plotly_chart(_base_layout(fig_c, "消费者价格指数 (CPI) 近 18 个月季调环比", "% MoM"), use_container_width=True)

        if "MEDCPIM158SFRBCLE" in df_inf.columns or "TRMMEANCPIM158SFRBCLE" in df_inf.columns:
            cle = df_inf[[c for c in ("MEDCPIM158SFRBCLE", "TRMMEANCPIM158SFRBCLE") if c in df_inf.columns]].loc[lambda d: d.index >= start_date]
            fig_cle = go.Figure()
            if "MEDCPIM158SFRBCLE" in cle:
                fig_cle.add_trace(go.Scatter(x=cle.index, y=cle["MEDCPIM158SFRBCLE"], name="克利夫兰中位数 CPI (月率折年)", line=dict(color=PALETTE["navy"], width=2)))
            if "TRMMEANCPIM158SFRBCLE" in cle:
                fig_cle.add_trace(go.Scatter(x=cle.index, y=cle["TRMMEANCPIM158SFRBCLE"], name="克利夫兰 16% 截尾均值 CPI (月率折年)", line=dict(color=PALETTE["amber"], width=2)))
            st.plotly_chart(_base_layout(fig_cle, "潜在通胀趋势：克利夫兰联储中位数与截尾均值 CPI", "% SAAR", height=320), use_container_width=True)

# === TAB 4: LABOR MARKET & NFP ===
with tab_labor:
    nfp_cols = ("PAYEMS", "USPRIV", "USGOVT", "CES6562000001", "CES6000000001", "MANEMP", "USCONS", "USINFO", "USLAH")
    jolts_cols = ("JTSJOR", "JTSHIR", "JTSQUR", "JTSLDR", "UNRATE", "UEMP27OV", "MORTGAGE30US")
    df_lab = load_macro_series(nfp_cols + jolts_cols, "2019-01-01")

    if df_lab.empty:
        st.info("暂无就业市场数据。")
    else:
        cl1, cl2 = st.columns(2)
        with cl1:
            nfp_chg_df = df_lab[[c for c in nfp_cols if c in df_lab.columns]].diff().loc[lambda d: d.index >= start_date].tail(24)
            fig_nfp = go.Figure()
            if "PAYEMS" in nfp_chg_df:
                colors = [PALETTE["navy"] if v >= 0 else PALETTE["red"] for v in nfp_chg_df["PAYEMS"].fillna(0)]
                fig_nfp.add_trace(go.Bar(x=nfp_chg_df.index, y=nfp_chg_df["PAYEMS"], name="非农总新增 (千人)", marker_color=colors))
            st.plotly_chart(_base_layout(fig_nfp, "美国非农就业月度净增减 (近 24 个月)", "千人 (Thousands)"), use_container_width=True)

        with cl2:
            sector_map = {
                "CES6562000001": "医疗保健和社会援助",
                "CES6000000001": "专业和商业服务",
                "MANEMP": "制造业",
                "USCONS": "建筑业",
                "USINFO": "信息业",
                "USGOVT": "政府部门",
                "USLAH": "休闲和酒店业",
            }
            latest_sec = []
            for sid, label in sector_map.items():
                if sid in df_lab.columns:
                    d_s = df_lab[sid].dropna().diff().dropna()
                    if not d_s.empty:
                        latest_sec.append((label, float(d_s.iloc[-1])))
            if latest_sec:
                sec_df = pd.DataFrame(latest_sec, columns=["行业", "净增减(千人)"]).sort_values("净增减(千人)")
                fig_sec = go.Figure(go.Bar(
                    y=sec_df["行业"],
                    x=sec_df["净增减(千人)"],
                    orientation="h",
                    marker_color=[PALETTE["blue"] if v >= 0 else PALETTE["red"] for v in sec_df["净增减(千人)"]],
                ))
                st.plotly_chart(_base_layout(fig_sec, "最新月份非农分行业净增减 (千人)", ""), use_container_width=True)

        cl3, cl4 = st.columns(2)
        with cl3:
            j_sub = df_lab[[c for c in ("JTSJOR", "JTSHIR", "JTSQUR", "JTSLDR") if c in df_lab.columns]].loc[lambda d: d.index >= start_date]
            fig_j = go.Figure()
            for sid, label, color in [
                ("JTSJOR", "职位空缺率", PALETTE["navy"]),
                ("JTSHIR", "雇佣率", PALETTE["blue"]),
                ("JTSQUR", "主动辞职率", PALETTE["amber"]),
                ("JTSLDR", "裁员和解雇率", PALETTE["red"]),
            ]:
                if sid in j_sub:
                    fig_j.add_trace(go.Scatter(x=j_sub.index, y=j_sub[sid], name=label, line=dict(color=color, width=2)))
            st.plotly_chart(_base_layout(fig_j, "JOLTS 劳动力流动全景：少招人，也少裁人", "%"), use_container_width=True)

        with cl4:
            fig_ms = make_subplots(specs=[[{"secondary_y": True}]])
            m_sub = df_lab.loc[df_lab.index >= start_date]
            if "UNRATE" in m_sub:
                fig_ms.add_trace(go.Scatter(x=m_sub.index, y=m_sub["UNRATE"], name="失业率 (%)", line=dict(color=PALETTE["navy"], width=2)), secondary_y=False)
            if "MORTGAGE30US" in m_sub:
                fig_ms.add_trace(go.Scatter(x=m_sub.index, y=m_sub["MORTGAGE30US"], name="30Y 固定房贷利率 (%)", line=dict(color=PALETTE["amber"], width=2)), secondary_y=False)
            if "UEMP27OV" in m_sub:
                fig_ms.add_trace(go.Bar(x=m_sub.index, y=m_sub["UEMP27OV"], name="长期失业人数 ≥27周 (千人)", marker_color="rgba(220,38,38,0.25)"), secondary_y=True)
            _base_layout(fig_ms, "主街压力：失业率、长期失业人数与 30 年房贷利率", "%")
            fig_ms.update_yaxes(title_text="千人", secondary_y=True, showgrid=False)
            st.plotly_chart(fig_ms, use_container_width=True)

# === TAB 5: FED LIQUIDITY & AI MACRO ===
with tab_liq:
    df_liq = load_macro_series(
        ("EFFR", "SOFR", "DFEDTARU", "DFEDTARL", "WRESBAL", "WTREGEN", "GDP", "Y033RC1Q027SBEA", "B985RC1Q027SBEA"),
        "2015-01-01",
    )
    if df_liq.empty:
        st.info("暂无流动性与宏观投资数据。")
    else:
        fl1, fl2 = st.columns(2)
        with fl1:
            sub_r = df_liq.loc[df_liq.index >= start_date]
            fig_fed = go.Figure()
            for sid, label, color, dash in [
                ("DFEDTARU", "目标区间上限", PALETTE["slate"], "dash"),
                ("DFEDTARL", "目标区间下限", PALETTE["slate"], "dash"),
                ("EFFR", "EFFR", PALETTE["navy"], "solid"),
                ("SOFR", "SOFR", PALETTE["red"], "solid"),
            ]:
                if sid in sub_r:
                    fig_fed.add_trace(go.Scatter(x=sub_r.index, y=sub_r[sid], name=label, line=dict(color=color, dash=dash, width=1.8)))
            st.plotly_chart(_base_layout(fig_fed, "联邦基金利率、SOFR 与政策目标区间", "%"), use_container_width=True)

        with fl2:
            if "WRESBAL" in df_liq and "WTREGEN" in df_liq:
                sub_w = df_liq[["WRESBAL", "WTREGEN"]].dropna().loc[lambda d: d.index >= start_date] / 1000.0  # Billion USD
                fig_w = go.Figure()
                fig_w.add_trace(go.Scatter(x=sub_w.index, y=sub_w["WRESBAL"], name="银行准备金余额 ($B)", line=dict(color=PALETTE["navy"], width=2.2)))
                fig_w.add_trace(go.Scatter(x=sub_w.index, y=sub_w["WTREGEN"], name="财政部一般账户 TGA ($B)", line=dict(color=PALETTE["amber"], width=2)))
                st.plotly_chart(_base_layout(fig_w, "美联储 H.4.1：银行准备金余额 vs 财政部 TGA", "十亿美元 (USD Bn)"), use_container_width=True)

        if all(c in df_liq.columns for c in ("GDP", "Y033RC1Q027SBEA", "B985RC1Q027SBEA")):
            q_df = df_liq[["GDP", "Y033RC1Q027SBEA", "B985RC1Q027SBEA"]].dropna()
            q_df["信息设备与软件占GDP比重 (%)"] = (q_df["Y033RC1Q027SBEA"] + q_df["B985RC1Q027SBEA"]) / q_df["GDP"] * 100
            fig_ai = go.Figure()
            fig_ai.add_trace(go.Scatter(
                x=q_df.index,
                y=q_df["信息设备与软件占GDP比重 (%)"],
                name="信息处理设备 + 软件名义投资 / 名义 GDP",
                fill="tozeroy",
                line=dict(color=PALETTE["blue"], width=2.2),
            ))
            st.plotly_chart(_base_layout(fig_ai, "AI 宏观投资强度：信息处理设备与软件投资占名义 GDP 比重", "% of Nominal GDP", height=340), use_container_width=True)
