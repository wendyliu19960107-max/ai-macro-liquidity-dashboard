# AI 超级周期与美元流动性 · 实时宏观看板

基于 **Streamlit + Neon (PostgreSQL) + GitHub Actions** 构建的实时宏观与科技资本开支看板，对应路演报告核心五大模块：

1. **科技巨头 AI CAPEX 与现金流**（SEC EDGAR XBRL 实时财报 + Yahoo Finance 估值）：Alphabet、Meta、Microsoft、Amazon、Oracle 的 OCF、CapEx、FCF、回购、发债与利息保障倍数。
2. **美债供给与财政赤字**（美国财政部 Fiscal Data API + FRED）：月度财政收支/赤字、可流通美债存量结构（Bills/Notes/Bonds/TIPS）、日度 TGA 余额、10Y 名义/实际利率与盈亏平衡通胀。
3. **通货膨胀 PCE / CPI**（FRED / BEA / BLS / 达拉斯与克利夫兰联储）：整体与核心 PCE 同比、CPI 季调环比、截尾均值与中位数通胀趋势。
4. **就业市场与非农**（FRED / BLS / Freddie Mac）：非农总新增及分行业净增减、JOLTS 空缺/雇佣/辞职/裁员率、长期失业人数与 30 年房贷利率。
5. **联储流动性与 AI 宏观投资**（FRED / H.4.1 / BEA）：EFFR/SOFR 与目标区间、银行准备金余额 vs TGA、信息处理设备与软件投资占名义 GDP 比重。

---

## 快速部署指南

### 1. 初始化 Neon PostgreSQL 数据库
1. 登录 [Neon Console](https://console.neon.tech/)，复制项目的连接串（`DATABASE_URL`）。
2. 在 Neon SQL Editor 中执行 `sql/schema.sql`（或直接运行 `python -m etl.run_all` 自动建表）。

### 2. 配置 GitHub Actions 自动定时抓取
1. 将本项目推送到你的 GitHub 仓库（如 `wendyliu19960107-max/ai-macro-liquidity-dashboard`）。
2. 在 GitHub 仓库 `Settings -> Secrets and variables -> Actions` 中添加 Secrets：
   - `DATABASE_URL`（必填）：Neon PostgreSQL 连接串
   - `FRED_API_KEY`（可选，建议填写）：[FRED 免费 API Key](https://fred.stlouisfed.org/docs/api/api_key.html)（不填时会自动回退到 FRED 公开 CSV 接口）
   - `SEC_USER_AGENT`（建议填写）：如 `MacroDashboard/1.0 (your_email@gmail.com)`，符合 SEC EDGAR 访问规范
3. 进入仓库 `Actions` 页面，手动触发一次 `Daily AI Macro & Liquidity ETL` 验证数据写入 Neon（之后每天 UTC 06:00 和 22:00 自动运行）。

### 3. 部署到 Streamlit Community Cloud
1. 登录 [share.streamlit.io](https://share.streamlit.io/)，连接上述 GitHub 仓库，主文件选择 `app.py`。
2. 在 Streamlit App `Settings -> Secrets` 中填入：
   ```toml
   DATABASE_URL = "postgresql://..."
   FRED_API_KEY = "..."
   SEC_USER_AGENT = "MacroDashboard/1.0 (your_email@gmail.com)"
   ```
3. 保存后即可在线实时访问；也可在看板左侧栏点击 **「⚡ 抓取更新」** 手动触发同步。
