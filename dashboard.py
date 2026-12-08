import pandas as pd
import streamlit as st

from lib.auth import can_see_money, require_login
from lib.db import get_client
from lib.timeutil import LAGOS, fmt, now_lagos
from lib.ui import hero, naira, stat_cards

st.set_page_config(page_title="Dashboard", page_icon="🏠", layout="wide")
me = require_login()
hero("Dashboard", f"Welcome, {me.get('full_name') or me.get('email')}")

if not can_see_money(me):
    st.info("Payment figures are shown to staff with payment access.")
    st.stop()

sb = get_client()
try:
    pay = pd.DataFrame(
        sb.table("payments")
        .select("receipt_no, paid_at, amount, approved_at, checked_at, customers(full_name)")
        .order("paid_at", desc=True)
        .execute()
        .data
        or []
    )
    ledger = pd.DataFrame(
        sb.table("land_plot_ledger").select("location, paid_approved, balance").execute().data or []
    )
except Exception as e:
    print(f"[dashboard] {e}")
    st.error("Could not load the dashboard figures. Please refresh the page.")
    st.stop()

today_start = now_lagos().replace(hour=0, minute=0, second=0, microsecond=0)
if pay.empty:
    paid_today, awaiting_approval, awaiting_check = 0, 0, 0
else:
    pay["when"] = pd.to_datetime(pay["paid_at"], utc=True).dt.tz_convert(LAGOS)
    paid_today = pay.loc[pay["when"] >= today_start, "amount"].astype(float).sum()
    awaiting_approval = int(pay["approved_at"].isna().sum())
    awaiting_check = int(pay["checked_at"].isna().sum())
outstanding = float(ledger["balance"].astype(float).sum()) if not ledger.empty else 0.0

stat_cards(
    [
        ("Payments today", naira(paid_today), "Nigerian time"),
        ("Awaiting approval", awaiting_approval, "Not yet approved", "warn"),
        ("Awaiting check", awaiting_check, "Not yet checked", "warn"),
        ("Outstanding balances", naira(outstanding), "Across all lands", "alert"),
    ]
)

left, right = st.columns([3, 2])
with left:
    st.subheader("Recent payments")
    if pay.empty:
        st.info("No payments recorded yet.")
    else:
        recent = pay.head(8)
        st.dataframe(
            pd.DataFrame(
                {
                    "Receipt no.": recent["receipt_no"],
                    "Client": recent["customers"].apply(lambda c: (c or {}).get("full_name", "—")),
                    "Amount": recent["amount"].apply(naira),
                    "Status": recent["approved_at"].apply(lambda v: "Pending approval" if pd.isna(v) else "Approved"),
                    "Date": recent["paid_at"].apply(fmt),
                }
            ),
            hide_index=True,
        )
with right:
    st.subheader("Payments by land")
    if ledger.empty:
        st.info("Nothing allocated to a land yet.")
    else:
        by_land = ledger.assign(paid_approved=ledger["paid_approved"].astype(float)).groupby("location")["paid_approved"].sum()
        st.bar_chart(by_land)
