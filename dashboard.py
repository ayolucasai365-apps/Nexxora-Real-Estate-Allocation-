import pandas as pd
import streamlit as st

from datetime import timezone

from lib.auth import can_see_money, require_login
from lib.data import fetch_all
from lib.db import get_client
from lib.timeutil import fmt, now_lagos
from lib.ui import hero, naira, stat_cards

st.set_page_config(page_title="Dashboard", page_icon="🏠", layout="wide")
me = require_login()
hero("Dashboard", f"Welcome, {me.get('full_name') or me.get('email')}")

if not can_see_money(me):
    st.info("Payment figures are shown to staff with payment access.")
    st.stop()

sb = get_client()


def count(query) -> int:
    return query.limit(1).execute().count or 0


try:
    start = now_lagos().replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc).isoformat()
    today = fetch_all(lambda: sb.table("payments").select("amount").gte("paid_at", start))
    awaiting_approval = count(sb.table("payments").select("id", count="exact").is_("approved_at", "null"))
    awaiting_check = count(sb.table("payments").select("id", count="exact").not_.is_("approved_at", "null").is_("checked_at", "null"))
    totals = sb.table("land_totals").select("location, received, outstanding").execute().data or []
    recent = (
        sb.table("payments").select("receipt_no, paid_at, amount, approved_at, customers(full_name)")
        .order("paid_at", desc=True).limit(8).execute().data or []
    )
except Exception as e:
    print(f"[dashboard] {e}")
    st.error("Could not load the dashboard figures. Please refresh the page.")
    st.stop()

paid_today = sum(float(r["amount"]) for r in today)
outstanding = sum(float(r["outstanding"] or 0) for r in totals)

stat_cards(
    [
        ("Payments today", naira(paid_today), "Nigerian time"),
        ("Awaiting approval", awaiting_approval, "Not yet approved", "warn"),
        ("Awaiting check", awaiting_check, "Approved, not yet checked", "warn"),
        ("Outstanding balances", naira(outstanding), "Across all lands", "alert"),
    ]
)

left, right = st.columns([3, 2])
with left:
    st.subheader("Recent payments")
    if not recent:
        st.info("No payments recorded yet.")
    else:
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Receipt no.": r["receipt_no"],
                        "Client": (r.get("customers") or {}).get("full_name", "-"),
                        "Amount": naira(r["amount"]),
                        "Status": "Approved" if r.get("approved_at") else "Pending approval",
                        "Date": fmt(r["paid_at"]),
                    }
                    for r in recent
                ]
            ),
            hide_index=True,
        )
with right:
    st.subheader("Received by land")
    data = {r["location"]: float(r["received"] or 0) for r in totals if float(r["received"] or 0) > 0}
    if not data:
        st.info("Nothing received on a land yet.")
    else:
        st.bar_chart(pd.Series(data, name="Received"))
