import io

import pandas as pd
import streamlit as st

from lib.auth import can_see_money, log_action, require_login
from lib.data import fetch_all
from lib.db import get_client
from lib.timeutil import LAGOS
from lib.ui import naira

st.set_page_config(page_title="Reports", page_icon="📊", layout="wide")
me = require_login()
sb = get_client()
st.title("Reports")

if not can_see_money(me):
    st.info("Reports are available to staff with payment access.")
    st.stop()

try:
    ledger = fetch_all(lambda: sb.table("land_plot_ledger").select("*"))
    pays = fetch_all(
        lambda: sb.table("payments").select("amount, paid_at, approved_at, company_accounts(account_name, banks(name))")
    )
except Exception as e:
    print(f"[reports load] {e}")
    st.error("Could not load the reports. Please refresh the page.")
    st.stop()

if not ledger and not pays:
    st.info("There is nothing to report yet. Reports fill in as plots are sold and payments are approved.")
    st.stop()

L = pd.DataFrame(ledger)
for col in ("agreed_price", "paid_approved", "paid_pending", "balance", "discount"):
    if col in L:
        L[col] = L[col].astype(float)

# ---- By land
if not L.empty:
    by_land = (
        L.groupby("location")
        .agg(Plots_sold=("plot_id", "count"), Value=("agreed_price", "sum"), Received=("paid_approved", "sum"),
             Pending=("paid_pending", "sum"), Outstanding=("balance", "sum"))
        .reset_index()
        .rename(columns={"location": "Land", "Plots_sold": "Plots sold"})
    )
    by_client = (
        L.groupby("owner")
        .agg(Plots=("plot_id", "count"), Value=("agreed_price", "sum"), Paid=("paid_approved", "sum"), Balance=("balance", "sum"))
        .reset_index()
        .rename(columns={"owner": "Client"})
        .sort_values("Balance", ascending=False)
    )
    disc = L[L["discount"] > 0][["owner", "location", "plot_no", "list_price", "agreed_price", "discount"]].rename(
        columns={"owner": "Client", "location": "Land", "plot_no": "Plot", "list_price": "List price",
                 "agreed_price": "Agreed price", "discount": "Discount"}
    )
else:
    by_land = by_client = disc = pd.DataFrame()

# ---- Payments by month and by company bank
P = pd.DataFrame(
    [
        {
            "when": p["paid_at"],
            "amount": float(p["amount"]),
            "approved": p.get("approved_at") is not None,
            "bank": (((p.get("company_accounts") or {}).get("banks")) or {}).get("name", "-")
            + (f" - {(p.get('company_accounts') or {}).get('account_name')}" if (p.get("company_accounts") or {}).get("account_name") else ""),
        }
        for p in pays
    ]
)
if not P.empty:
    P["when"] = pd.to_datetime(P["when"], utc=True).dt.tz_convert(LAGOS)
    P["Month"] = P["when"].dt.strftime("%Y-%m")
    monthly = P[P["approved"]].groupby("Month")["amount"].sum().reset_index().rename(columns={"amount": "Approved payments"})
    by_bank = (
        P.groupby("bank")
        .apply(lambda g: pd.Series({"Approved": g.loc[g["approved"], "amount"].sum(), "Pending": g.loc[~g["approved"], "amount"].sum()}), include_groups=False)
        .reset_index()
        .rename(columns={"bank": "Company bank"})
    )
else:
    monthly = by_bank = pd.DataFrame()


def money_cols(df, cols):
    out = df.copy()
    for c in cols:
        if c in out:
            out[c] = out[c].apply(naira)
    return out


t1, t2, t3, t4, t5 = st.tabs(["By land", "By client", "By month", "By company bank", "Discounts"])
with t1:
    if by_land.empty:
        st.info("No plots sold yet.")
    else:
        st.dataframe(money_cols(by_land, ["Value", "Received", "Pending", "Outstanding"]), hide_index=True)
        st.bar_chart(by_land.set_index("Land")[["Received", "Outstanding"]])
with t2:
    if by_client.empty:
        st.info("No clients with plots yet.")
    else:
        st.caption("Largest balances first.")
        st.dataframe(money_cols(by_client, ["Value", "Paid", "Balance"]), hide_index=True)
with t3:
    if monthly.empty:
        st.info("No approved payments yet.")
    else:
        st.dataframe(money_cols(monthly, ["Approved payments"]), hide_index=True)
        st.bar_chart(monthly.set_index("Month"))
with t4:
    if by_bank.empty:
        st.info("No payments yet.")
    else:
        st.dataframe(money_cols(by_bank, ["Approved", "Pending"]), hide_index=True)
with t5:
    if disc.empty:
        st.info("No discounts have been given.")
    else:
        st.metric("Total discount given", naira(disc["Discount"].sum()))
        st.dataframe(money_cols(disc, ["List price", "Agreed price", "Discount"]), hide_index=True)

sheets = {"By land": by_land, "By client": by_client, "By month": monthly, "By company bank": by_bank, "Discounts": disc}
buf = io.BytesIO()
with pd.ExcelWriter(buf, engine="openpyxl") as xw:
    wrote = False
    for name, df in sheets.items():
        if not df.empty:
            df.to_excel(xw, index=False, sheet_name=name)
            wrote = True
    if not wrote:
        pd.DataFrame({"Note": ["Nothing to report yet"]}).to_excel(xw, index=False, sheet_name="Reports")
st.download_button(
    "⬇️ Download all reports (Excel)", buf.getvalue(), file_name="reports.xlsx",
    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    on_click=log_action, args=("reports_exported", "excel"),
)
