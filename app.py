"""
Sales Performance Dashboard (Streamlit)
=======================================
Upload any CSV that contains the columns below and the dashboard builds itself.

Required columns (case/spacing/underscore-insensitive, e.g. "total sales" works):
    Total_Sales, Quantity_Sold, Order_Date, Customer_Name

Run:
    pip install -r requirements.txt
    streamlit run app.py
"""

from __future__ import annotations

import html
import io
import re

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

# --------------------------------------------------------------------------- #
# Configuration
# --------------------------------------------------------------------------- #
st.set_page_config(
    page_title="Sales Performance Dashboard",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

REQUIRED_COLUMNS = {
    "Total_Sales": "Numeric. Value of each order line / order.",
    "Quantity_Sold": "Numeric. Units sold on each row.",
    "Order_Date": "Date. Any common format (2026-03-15, 15/03/2026, Mar 15 2026 ...).",
    "Customer_Name": "Text. Customer identifier used for the top-customer KPIs.",
}

PERIOD_FREQ = {"Month": "M", "Quarter": "Q", "Year": "Y", "Week": "W"}

C_BLUE, C_GREEN, C_AMBER, C_PURPLE, C_RED = (
    "#2563EB",
    "#16A34A",
    "#F59E0B",
    "#7C3AED",
    "#DC2626",
)

CSS = """
<style>
.block-container {padding-top: 2rem; padding-bottom: 3rem;}
.kpi {
    border: 1px solid rgba(128,128,128,.25);
    border-left: 5px solid var(--accent);
    border-radius: 10px;
    padding: 16px 18px;
    background: rgba(128,128,128,.06);
    min-height: 132px;
    margin-bottom: 14px;
}
.kpi-label {font-size:.76rem; font-weight:600; letter-spacing:.07em;
            text-transform:uppercase; opacity:.7;}
.kpi-value {font-size:2rem; font-weight:700; line-height:1.2; margin-top:6px;
            word-break:break-word;}
.kpi-value.text {font-size:1.35rem; line-height:1.35;}
.kpi-value.pos {color:#16A34A;}
.kpi-value.neg {color:#DC2626;}
.kpi-sub {font-size:.82rem; opacity:.72; margin-top:6px;}
.dash-title {font-size:1.9rem; font-weight:700; margin-bottom:0;}
.dash-sub {opacity:.7; margin-top:2px; margin-bottom:18px;}
</style>
"""


# --------------------------------------------------------------------------- #
# Formatting helpers
# --------------------------------------------------------------------------- #
def fmt_compact(value: float, symbol: str = "", decimals: int = 2) -> str:
    sign = "-" if value < 0 else ""
    a = abs(value)
    for div, suffix in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "K")):
        if a >= div:
            return f"{sign}{symbol}{a / div:,.{decimals}f}{suffix}"
    return f"{sign}{symbol}{a:,.{decimals}f}"


def fmt_num(value: float) -> str:
    return f"{value:,.0f}" if abs(value - round(value)) < 1e-9 else f"{value:,.2f}"


# --------------------------------------------------------------------------- #
# Data loading & preparation
# --------------------------------------------------------------------------- #
def _norm(name: object) -> str:
    return re.sub(r"[^a-z0-9]", "", str(name).lower())


@st.cache_data(show_spinner=False)
def read_csv_bytes(data: bytes) -> pd.DataFrame:
    """Read a CSV with encoding fallback and automatic delimiter detection."""
    last_err: Exception | None = None
    for enc in ("utf-8-sig", "latin-1"):
        try:
            df = pd.read_csv(io.BytesIO(data), encoding=enc, low_memory=False)
            if df.shape[1] == 1:  # likely ; or | or tab separated
                df = pd.read_csv(
                    io.BytesIO(data), encoding=enc, sep=None, engine="python"
                )
            return df
        except UnicodeDecodeError as exc:
            last_err = exc
    raise last_err  # type: ignore[misc]


def standardise_columns(df: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    """Map near-miss headers ('total sales', 'TOTAL_SALES ') to the required names."""
    lookup = {_norm(c): c for c in REQUIRED_COLUMNS}
    rename: dict[str, str] = {}
    for col in df.columns:
        target = lookup.get(_norm(col))
        if target and target not in rename.values():
            rename[col] = target
    df = df.rename(columns=rename)
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    return df, missing


def _to_number(s: pd.Series) -> pd.Series:
    if pd.api.types.is_numeric_dtype(s):
        return pd.to_numeric(s, errors="coerce")
    cleaned = (
        s.astype(str)
        .str.strip()
        .str.replace(r"^\((.*)\)$", r"-\1", regex=True)  # (1,200) -> -1,200
        .str.replace(r"[^0-9.\-]", "", regex=True)  # strip currency, commas, spaces
        .replace("", np.nan)
    )
    return pd.to_numeric(cleaned, errors="coerce")


def _to_date(s: pd.Series, dayfirst: bool) -> pd.Series:
    try:
        return pd.to_datetime(s, errors="coerce", dayfirst=dayfirst, format="mixed")
    except (ValueError, TypeError):  # pandas < 2.0
        return pd.to_datetime(s, errors="coerce", dayfirst=dayfirst)


@st.cache_data(show_spinner="Preparing data...")
def prepare(df: pd.DataFrame, dayfirst: bool) -> tuple[pd.DataFrame, dict]:
    out = df.copy()
    out["Total_Sales"] = _to_number(out["Total_Sales"])
    out["Quantity_Sold"] = _to_number(out["Quantity_Sold"])
    out["Order_Date"] = _to_date(out["Order_Date"], dayfirst)
    out["Customer_Name"] = (
        out["Customer_Name"].astype("string").str.strip().replace("", pd.NA)
    )

    stats = {"rows_in": len(out)}
    bad_date = out["Order_Date"].isna()
    stats["invalid_dates"] = int(bad_date.sum())
    out = out.loc[~bad_date].copy()

    stats["missing_sales"] = int(out["Total_Sales"].isna().sum())
    stats["missing_quantity"] = int(out["Quantity_Sold"].isna().sum())
    stats["missing_customer"] = int(out["Customer_Name"].isna().sum())
    out[["Total_Sales", "Quantity_Sold"]] = out[
        ["Total_Sales", "Quantity_Sold"]
    ].fillna(0)

    stats["rows_used"] = len(out)
    return out.reset_index(drop=True), stats


# --------------------------------------------------------------------------- #
# KPI calculations
# --------------------------------------------------------------------------- #
def period_sales(df: pd.DataFrame, freq: str) -> pd.Series:
    """SUM(Total_Sales) per calendar period, with empty periods filled with 0."""
    s = (
        df.groupby(df["Order_Date"].dt.to_period(freq))["Total_Sales"]
        .sum()
        .sort_index()
    )
    if s.empty:
        return s
    full = pd.period_range(s.index.min(), s.index.max(), freq=freq)
    return s.reindex(full, fill_value=0.0)


def trim_partial(series: pd.Series, last_date: pd.Timestamp) -> tuple[pd.Series, bool]:
    """Drop the latest period if the data stops before that period ends."""
    if series.empty:
        return series, False
    partial = series.index[-1].end_time.normalize() > last_date.normalize()
    return (series.iloc[:-1] if partial else series), partial


def compute_growth(series: pd.Series, partial: bool = False) -> dict | None:
    """((Current - Previous) / Previous) x 100 using the last two periods."""
    if len(series) < 2:
        return None
    cur, prev = float(series.iloc[-1]), float(series.iloc[-2])
    growth = (cur - prev) / prev * 100 if prev != 0 else None
    return {
        "growth": growth,
        "current": cur,
        "previous": prev,
        "current_label": str(series.index[-1]),
        "previous_label": str(series.index[-2]),
        "partial": partial,
    }


def top_customer(df: pd.DataFrame, value_col: str) -> dict | None:
    g = df.dropna(subset=["Customer_Name"]).groupby("Customer_Name")[value_col].sum()
    if g.empty:
        return None
    top_val = g.max()
    winners = sorted(g[g == top_val].index.tolist())
    total = g.sum()
    return {
        "name": winners[0],
        "value": float(top_val),
        "ties": len(winners) - 1,
        "share": float(top_val / total * 100) if total else 0.0,
    }


def customer_summary(df: pd.DataFrame) -> pd.DataFrame:
    d = df.dropna(subset=["Customer_Name"])
    g = (
        d.groupby("Customer_Name")
        .agg(
            Total_Sales=("Total_Sales", "sum"),
            Quantity_Sold=("Quantity_Sold", "sum"),
            Orders=("Total_Sales", "size"),
        )
        .reset_index()
    )
    ts, tq = g["Total_Sales"].sum(), g["Quantity_Sold"].sum()
    g["Sales_Share_%"] = g["Total_Sales"] / ts * 100 if ts else 0.0
    g["Quantity_Share_%"] = g["Quantity_Sold"] / tq * 100 if tq else 0.0
    return g.sort_values("Total_Sales", ascending=False).reset_index(drop=True)


# --------------------------------------------------------------------------- #
# UI components
# --------------------------------------------------------------------------- #
def kpi_card(label, value, sub="", accent=C_BLUE, tone="", text=False) -> str:
    cls = " ".join(c for c in ("kpi-value", "text" if text else "", tone) if c)
    return (
        f'<div class="kpi" style="--accent:{accent}">'
        f'<div class="kpi-label">{html.escape(label)}</div>'
        f'<div class="{cls}">{value}</div>'
        f'<div class="kpi-sub">{sub}</div></div>'
    )


def trend_chart(series: pd.Series, symbol: str, period_name: str) -> go.Figure:
    x = series.index.to_timestamp()
    fig = go.Figure(
        go.Scatter(
            x=x,
            y=series.values,
            mode="lines+markers",
            line=dict(color=C_BLUE, width=3),
            marker=dict(size=6),
            fill="tozeroy",
            fillcolor="rgba(37,99,235,.12)",
            hovertemplate=f"%{{x|%d %b %Y}}<br>Sales: {symbol}%{{y:,.2f}}<extra></extra>",
        )
    )
    fig.update_layout(
        title=f"Sales trend by {period_name.lower()}",
        height=370,
        margin=dict(l=10, r=10, t=50, b=10),
        yaxis=dict(title=None, tickprefix=symbol, rangemode="tozero"),
        xaxis=dict(title=None),
        showlegend=False,
    )
    return fig


def growth_chart(series: pd.Series, period_name: str) -> go.Figure:
    pct = (series.pct_change() * 100).replace([np.inf, -np.inf], np.nan)
    colors = [C_GREEN if (v or 0) >= 0 else C_RED for v in pct.values]
    fig = go.Figure(
        go.Bar(
            x=pct.index.to_timestamp(),
            y=pct.values,
            marker_color=colors,
            hovertemplate="%{x|%d %b %Y}<br>Growth: %{y:+.1f}%<extra></extra>",
        )
    )
    fig.update_layout(
        title=f"Sales growth (%) vs previous {period_name.lower()}",
        height=370,
        margin=dict(l=10, r=10, t=50, b=10),
        yaxis=dict(title=None, ticksuffix="%", zeroline=True),
        xaxis=dict(title=None),
        showlegend=False,
    )
    return fig


def top_bar(
    summary: pd.DataFrame, col: str, title: str, color: str, symbol: str, n: int
) -> go.Figure:
    d = summary.nlargest(n, col).sort_values(col)
    shades = [color] * len(d)
    shades[-1] = C_AMBER  # highlight #1
    fig = go.Figure(
        go.Bar(
            x=d[col],
            y=d["Customer_Name"],
            orientation="h",
            marker_color=shades,
            text=[fmt_compact(v, symbol) for v in d[col]],
            textposition="outside",
            cliponaxis=False,
            hovertemplate="%{y}<br>%{x:,.2f}<extra></extra>",
        )
    )
    fig.update_layout(
        title=title,
        height=max(320, 34 * len(d) + 110),
        margin=dict(l=10, r=60, t=50, b=10),
        xaxis=dict(title=None, showgrid=True),
        yaxis=dict(title=None, automargin=True),
        showlegend=False,
    )
    return fig


@st.cache_data
def sample_csv() -> bytes:
    rng = np.random.default_rng(42)
    n = 1500
    customers = [
        "Acme Corp",
        "Bright Foods",
        "Cedar Retail",
        "Delta Traders",
        "Evergreen Ltd",
        "Fortune Stores",
        "Global Mart",
        "Harbor Supplies",
        "Ivory Group",
        "Jade Wholesale",
        "Kings Market",
        "Lagoon Foods",
        "Metro Depot",
        "Nova Supplies",
        "Orion Retail",
        "Pioneer Co",
        "Quest Traders",
        "Royal Mart",
        "Summit Foods",
        "Titan Stores",
    ]
    p = rng.dirichlet(np.ones(len(customers)) * 0.6)
    dates = pd.Timestamp("2025-01-01") + pd.to_timedelta(
        rng.integers(0, 700, n), unit="D"
    )
    qty = rng.integers(1, 40, n)
    price = rng.uniform(5, 120, n)
    df = pd.DataFrame(
        {
            "Order_ID": np.arange(1, n + 1),
            "Order_Date": dates.strftime("%Y-%m-%d"),
            "Customer_Name": rng.choice(customers, n, p=p),
            "Quantity_Sold": qty,
            "Total_Sales": (qty * price).round(2),
        }
    ).sort_values("Order_Date")
    return df.to_csv(index=False).encode("utf-8")


def render_landing() -> None:
    st.markdown(
        '<div class="dash-title">📊 Sales Performance Dashboard</div>',
        unsafe_allow_html=True,
    )
    st.markdown(
        '<div class="dash-sub">Upload a CSV in the sidebar - the dashboard builds itself.</div>',
        unsafe_allow_html=True,
    )
    st.subheader("Required columns")
    st.table(
        pd.DataFrame(
            {
                "Column": list(REQUIRED_COLUMNS),
                "Expected content": list(REQUIRED_COLUMNS.values()),
            }
        ).set_index("Column")
    )
    st.caption(
        "Extra columns are allowed and ignored. Header matching is case- and underscore-insensitive."
    )
    st.download_button(
        "⬇️ Download a sample CSV to try it out",
        data=sample_csv(),
        file_name="sample_sales.csv",
        mime="text/csv",
    )


# --------------------------------------------------------------------------- #
# Main app
# --------------------------------------------------------------------------- #
def main() -> None:
    st.markdown(CSS, unsafe_allow_html=True)

    with st.sidebar:
        st.header("📁 Data")
        uploaded = st.file_uploader("Upload sales CSV", type=["csv"])
        dayfirst = st.checkbox(
            "Dates are day-first (DD/MM/YYYY)",
            value=False,
            help="Tick this if 03/04/2026 means 3 April rather than March 4.",
        )
        symbol = st.text_input("Currency symbol", value="$", max_chars=4)

    if uploaded is None:
        render_landing()
        return

    # ---- load & validate ---------------------------------------------------
    try:
        raw = read_csv_bytes(uploaded.getvalue())
    except Exception as exc:  # noqa: BLE001
        st.error(f"Could not read the file as CSV: {exc}")
        return

    raw, missing = standardise_columns(raw)
    if missing:
        st.error(f"Missing required column(s): **{', '.join(missing)}**")
        st.write("Columns found in your file:", ", ".join(map(str, raw.columns)))
        st.table(
            pd.DataFrame(
                {
                    "Column": list(REQUIRED_COLUMNS),
                    "Expected": list(REQUIRED_COLUMNS.values()),
                }
            ).set_index("Column")
        )
        return

    df, stats = prepare(raw, dayfirst)
    if df.empty:
        st.error(
            "No rows with a valid Order_Date were found. If your dates look like "
            "DD/MM/YYYY, tick the day-first option in the sidebar."
        )
        return

    # ---- filters -----------------------------------------------------------
    dmin, dmax = df["Order_Date"].min().date(), df["Order_Date"].max().date()
    with st.sidebar:
        st.header("🎛️ Filters")
        sel = st.date_input(
            "Order date range", value=(dmin, dmax), min_value=dmin, max_value=dmax
        )
        period_name = st.selectbox(
            "Growth & trend period",
            list(PERIOD_FREQ),
            index=0,
            help="Growth compares the latest period in the selected range with the one before it.",
        )
        complete_only = st.checkbox(
            "Growth: compare complete periods only",
            value=True,
            help="If the data ends part-way through a period (e.g. 2 days into a month), "
            "that period is left out of the growth calculation so it isn't compared "
            "against a full one.",
        )
        top_n = st.slider("Customers shown in rankings", 5, 20, 10)

    if not (isinstance(sel, (tuple, list)) and len(sel) == 2):
        st.info("Select both a start and an end date in the sidebar.")
        return
    start, end = pd.Timestamp(sel[0]), pd.Timestamp(sel[1])
    mask = (df["Order_Date"].dt.normalize() >= start) & (
        df["Order_Date"].dt.normalize() <= end
    )
    f = df.loc[mask]
    if f.empty:
        st.warning("No orders in the selected date range.")
        return

    # ---- KPI computation ---------------------------------------------------
    total_sales = float(f["Total_Sales"].sum())
    total_qty = float(f["Quantity_Sold"].sum())
    n_rows = len(f)
    series = period_sales(f, PERIOD_FREQ[period_name])
    trimmed, has_partial = trim_partial(series, f["Order_Date"].max())
    series_g = trimmed if complete_only else series
    growth = compute_growth(series_g, partial=has_partial and not complete_only)
    top_sales = top_customer(f, "Total_Sales")
    top_qty = top_customer(f, "Quantity_Sold")
    summary = customer_summary(f)

    # ---- header ------------------------------------------------------------
    st.markdown(
        '<div class="dash-title">📊 Sales Performance Dashboard</div>',
        unsafe_allow_html=True,
    )
    st.markdown(
        f'<div class="dash-sub">{html.escape(uploaded.name)} &nbsp;·&nbsp; '
        f"{start:%d %b %Y} - {end:%d %b %Y} &nbsp;·&nbsp; {n_rows:,} rows</div>",
        unsafe_allow_html=True,
    )

    # ---- KPI cards ---------------------------------------------------------
    c1, c2, c3 = st.columns(3)
    c1.markdown(
        kpi_card(
            "Total Revenue",
            fmt_compact(total_sales, symbol),
            f"{symbol}{total_sales:,.2f} · SUM(Total_Sales)",
            C_BLUE,
        ),
        unsafe_allow_html=True,
    )
    c2.markdown(
        kpi_card(
            "Total Sales",
            fmt_compact(total_sales, symbol),
            f"Avg per row {symbol}{total_sales / n_rows:,.2f} · {n_rows:,} rows",
            C_GREEN,
        ),
        unsafe_allow_html=True,
    )
    c3.markdown(
        kpi_card(
            "Sum of Quantity Sold",
            (
                fmt_compact(total_qty, decimals=2)
                if total_qty >= 1e3
                else fmt_num(total_qty)
            ),
            f"{fmt_num(total_qty)} units · SUM(Quantity_Sold)",
            C_AMBER,
        ),
        unsafe_allow_html=True,
    )

    c4, c5, c6 = st.columns(3)
    if growth is None:
        c4.markdown(
            kpi_card(
                "Sales Growth (%)",
                "N/A",
                f"Need at least 2 {period_name.lower()}s of data",
                C_PURPLE,
            ),
            unsafe_allow_html=True,
        )
    elif growth["growth"] is None:
        c4.markdown(
            kpi_card(
                "Sales Growth (%)",
                "N/A",
                f"No sales in previous {period_name.lower()} ({growth['previous_label']})",
                C_PURPLE,
            ),
            unsafe_allow_html=True,
        )
    else:
        g = growth["growth"]
        arrow = "▲" if g >= 0 else "▼"
        sub = (
            f"{growth['current_label']} vs {growth['previous_label']} · "
            f"{fmt_compact(growth['current'], symbol)} vs {fmt_compact(growth['previous'], symbol)}"
        )
        if growth["partial"]:
            sub += " · ⚠ latest period incomplete"
        c4.markdown(
            kpi_card(
                "Sales Growth (%)",
                f"{arrow} {g:+.1f}%",
                html.escape(sub),
                C_PURPLE,
                tone="pos" if g >= 0 else "neg",
            ),
            unsafe_allow_html=True,
        )

    if top_sales:
        tie = f" · +{top_sales['ties']} tied" if top_sales["ties"] else ""
        c5.markdown(
            kpi_card(
                "Top Customer by Sales",
                html.escape(str(top_sales["name"])),
                html.escape(
                    f"{symbol}{top_sales['value']:,.2f} · {top_sales['share']:.1f}% of sales{tie}"
                ),
                C_RED,
                text=True,
            ),
            unsafe_allow_html=True,
        )
    else:
        c5.markdown(
            kpi_card("Top Customer by Sales", "N/A", "No customer names found", C_RED),
            unsafe_allow_html=True,
        )

    if top_qty:
        tie = f" · +{top_qty['ties']} tied" if top_qty["ties"] else ""
        c6.markdown(
            kpi_card(
                "Top Customer by Quantity",
                html.escape(str(top_qty["name"])),
                html.escape(
                    f"{fmt_num(top_qty['value'])} units · {top_qty['share']:.1f}% of quantity{tie}"
                ),
                "#0891B2",
                text=True,
            ),
            unsafe_allow_html=True,
        )
    else:
        c6.markdown(
            kpi_card(
                "Top Customer by Quantity", "N/A", "No customer names found", "#0891B2"
            ),
            unsafe_allow_html=True,
        )

    # ---- tabs --------------------------------------------------------------
    tab_over, tab_cust, tab_data, tab_method = st.tabs(
        ["Overview", "Customers", "Data & quality", "Methodology"]
    )

    with tab_over:
        a, b = st.columns(2)
        a.plotly_chart(trend_chart(series, symbol, period_name), width="stretch")
        if len(series_g) >= 2:
            b.plotly_chart(growth_chart(series_g, period_name), width="stretch")
        else:
            b.info(
                f"Growth chart needs at least 2 complete {period_name.lower()}s of data."
            )
        if has_partial and complete_only:
            st.caption(
                f"ℹ️ The latest {period_name.lower()} ({series.index[-1]}) is incomplete - the data ends "
                f"{f['Order_Date'].max():%d %b %Y}. It appears in the trend chart but is excluded from "
                "growth. Untick 'compare complete periods only' in the sidebar to include it."
            )
        elif has_partial:
            st.caption(
                f"⚠ The latest {period_name.lower()} ({series.index[-1]}) is incomplete, so growth "
                "compares a partial period with a full one."
            )
        if not summary.empty:
            a, b = st.columns(2)
            a.plotly_chart(
                top_bar(
                    summary,
                    "Total_Sales",
                    f"Top {top_n} customers by sales",
                    C_BLUE,
                    symbol,
                    top_n,
                ),
                width="stretch",
            )
            b.plotly_chart(
                top_bar(
                    summary,
                    "Quantity_Sold",
                    f"Top {top_n} customers by quantity",
                    C_GREEN,
                    "",
                    top_n,
                ),
                width="stretch",
            )

    with tab_cust:
        if summary.empty:
            st.info("No customer names available.")
        else:
            st.dataframe(
                summary,
                width="stretch",
                hide_index=True,
                column_config={
                    "Total_Sales": st.column_config.NumberColumn(
                        "Total sales", format=f"{symbol}%.2f"
                    ),
                    "Quantity_Sold": st.column_config.NumberColumn(
                        "Quantity sold", format="%.0f"
                    ),
                    "Orders": st.column_config.NumberColumn("Rows / orders"),
                    "Sales_Share_%": st.column_config.ProgressColumn(
                        "Sales share", format="%.1f%%", min_value=0, max_value=100
                    ),
                    "Quantity_Share_%": st.column_config.ProgressColumn(
                        "Quantity share", format="%.1f%%", min_value=0, max_value=100
                    ),
                },
            )
            st.download_button(
                "⬇️ Download customer summary (CSV)",
                summary.to_csv(index=False).encode("utf-8"),
                "customer_summary.csv",
                "text/csv",
            )

    with tab_data:
        q1, q2, q3, q4 = st.columns(4)
        q1.metric("Rows in file", f"{stats['rows_in']:,}")
        q2.metric("Rows used", f"{stats['rows_used']:,}")
        q3.metric("Dropped (invalid date)", f"{stats['invalid_dates']:,}")
        q4.metric("Missing customer name", f"{stats['missing_customer']:,}")
        if stats["missing_sales"] or stats["missing_quantity"]:
            st.caption(
                f"Non-numeric / blank values treated as 0 - Total_Sales: {stats['missing_sales']:,}, "
                f"Quantity_Sold: {stats['missing_quantity']:,}."
            )
        if stats["invalid_dates"] > 0.05 * max(stats["rows_in"], 1):
            st.warning(
                "More than 5% of rows have unparseable dates. Check the date format "
                "(try toggling the day-first option)."
            )
        st.subheader("Preview (first 200 rows of the selected range)")
        st.dataframe(f.head(200), width="stretch", hide_index=True)
        st.download_button(
            "⬇️ Download filtered data (CSV)",
            f.to_csv(index=False).encode("utf-8"),
            "filtered_sales.csv",
            "text/csv",
        )

    with tab_method:
        st.markdown("""
| KPI | Required columns | Calculation |
|---|---|---|
| Total Revenue | Total_Sales | `SUM(Total_Sales)` |
| Total Sales | Total_Sales | `SUM(Total_Sales)` |
| Sum of Quantity Sold | Quantity_Sold | `SUM(Quantity_Sold)` |
| Sales Growth (%) | Total_Sales, Order_Date | `((Current Period − Previous Period) / Previous Period) × 100` |
| Top Customer by Sales | Customer_Name, Total_Sales | Customer with highest `SUM(Total_Sales)` |
| Top Customer by Quantity | Customer_Name, Quantity_Sold | Customer with highest `SUM(Quantity_Sold)` |

**Notes**
- Total Revenue and Total Sales use the same formula, as specified, so they always match.
- *Current period* is the last calendar period (week / month / quarter / year, your choice) inside the selected date range; *previous period* is the one immediately before it. Empty periods count as 0.
- By default an incomplete latest period (data ends mid-month, for example) is excluded from growth so it is not compared with a full period; this can be switched off in the sidebar.
- Growth is shown as N/A when the previous period has zero sales (division by zero) or fewer than two periods exist.
- Rows with an unreadable `Order_Date` are excluded; blank/non-numeric sales or quantities count as 0; rows without a customer name are excluded from customer rankings only.
- If several customers tie for first place, the first alphabetically is shown with a "+n tied" note.
            """)


if __name__ == "__main__":
    main()
