# Sales Performance Dashboard

> Upload a sales CSV and get a complete analytics dashboard — KPIs, trends, growth and customer rankings — with no code and no configuration.

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-1.32%2B-FF4B4B?logo=streamlit&logoColor=white)
![Pandas](https://img.shields.io/badge/Pandas-2.0%2B-150458?logo=pandas&logoColor=white)
![Plotly](https://img.shields.io/badge/Plotly-5.18%2B-3F4F75?logo=plotly&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-green)

## Overview

**Sales Performance Dashboard** is a self-service analytics app built with Streamlit. Drop in any CSV that contains four core columns and the dashboard builds itself: revenue and quantity KPIs, a sales trend, period-on-period growth, top-customer rankings and a data-quality report.

It is designed to handle messy real-world exports — flexible header naming, currency-formatted numbers, mixed date formats, blank values and missing customer names are all cleaned up automatically.

## Features

- **Zero-config onboarding** — a sidebar uploader and a downloadable sample CSV to try it out.
- **Automatic column matching** — `total sales`, `Total_Sales`, `TOTAL SALES` all map to the same field.
- **Six headline KPIs** — total revenue, total sales, quantity sold, sales growth, top customer by sales and top customer by quantity.
- **Trend & growth charts** — switch the reporting period between week, month, quarter and year.
- **Incomplete-period protection** — a partially finished latest period is excluded from growth by default so it is never compared against a full one.
- **Customer rankings** — top-N charts plus a full, downloadable customer summary table.
- **Data-quality tab** — rows in/used, dropped invalid dates, missing values and a live preview of the filtered data.
- **Methodology tab** — every KPI documented with its exact calculation.
- **Robust parsing** — encoding fallback, delimiter auto-detection, currency/parenthesis handling and day-first date support.
- **Filtered export** — download the exact filtered dataset as CSV.

## Tech Stack

| Layer | Technology |
| ----- | ---------- |
| UI | Streamlit |
| Data processing | Pandas, NumPy |
| Charts | Plotly |
| Language | Python 3.10+ |

## Project Structure

```
business-dash/
├── app.py                  # Streamlit application (single-file app)
├── requirements.txt        # Python dependencies
├── .streamlit/
│   └── config.toml         # Streamlit theme configuration
├── .devcontainer/
│   └── devcontainer.json   # Optional Dev Container / Codespaces setup
└── README.md
```

## Getting Started

### Prerequisites

- Python 3.10 or newer
- `pip`

### Installation

```bash
git clone https://github.com/lawalajose/business-dash.git
cd business-dash

python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate

pip install -r requirements.txt
```

### Run

```bash
streamlit run app.py
```

Then open the URL printed in the terminal (usually <http://localhost:8501>).

## Required CSV Columns

Header matching is case-, space- and underscore-insensitive. Extra columns are allowed and ignored.

| Column | Expected content |
| ------ | ---------------- |
| `Total_Sales` | Numeric. Value of each order line / order. |
| `Quantity_Sold` | Numeric. Units sold on each row. |
| `Order_Date` | Date in any common format (`2026-03-15`, `15/03/2026`, `Mar 15 2026`, …). |
| `Customer_Name` | Text. Customer identifier used for the ranking KPIs. |

A sample CSV is available from the app's landing page for a quick demo.

## How It Works

1. **Read** — the uploaded file is parsed with UTF-8/Latin-1 fallback and automatic delimiter detection.
2. **Standardise** — near-miss headers are normalised to the four required names.
3. **Prepare** — numbers are coerced (currency symbols, commas and `(1,200)` negatives handled), dates are parsed, and blank values are cleaned.
4. **Compute** — KPIs are calculated over the selected date range, with the reporting period configurable.
5. **Render** — results are shown as KPI cards, Plotly charts and data tables across four tabs.

### KPI calculations

| KPI | Calculation |
| --- | ----------- |
| Total Revenue | `SUM(Total_Sales)` |
| Total Sales | `SUM(Total_Sales)` |
| Sum of Quantity Sold | `SUM(Quantity_Sold)` |
| Sales Growth (%) | `((Current Period − Previous Period) / Previous Period) × 100` |
| Top Customer by Sales | Customer with highest `SUM(Total_Sales)` |
| Top Customer by Quantity | Customer with highest `SUM(Quantity_Sold)` |

> Total Revenue and Total Sales intentionally use the same formula, so they always agree.

### Data-quality rules

- Rows with an unreadable `Order_Date` are excluded.
- Blank or non-numeric sales/quantities are treated as `0`.
- Rows without a customer name are excluded from customer rankings only.
- Growth shows `N/A` when the previous period has zero sales or fewer than two periods exist.
- Tied top customers are shown alphabetically with a `+n tied` note.

## Deployment

The app is a standard single-file Streamlit project and deploys directly to **Streamlit Community Cloud**:

1. Push the repository to GitHub.
2. Create a new app at <https://share.streamlit.io> and point it at `app.py`.
3. Deploy — no secrets or environment variables are required.

## Roadmap

- [ ] Multi-file / multi-sheet uploads
- [ ] Saved filter presets
- [ ] Additional KPIs (AOV, repeat-customer rate)
- [ ] PDF/Excel export of the dashboard
- [ ] Optional authentication for shared deployments

## License

Released under the [MIT License](LICENSE).

## Author

**Lawal Ajose** — Lagos, Nigeria
[GitHub](https://github.com/lawalajose) · [ajoselawal@gmail.com](mailto:ajoselawal@gmail.com)

---

Built with Python, Streamlit, Pandas and Plotly.
