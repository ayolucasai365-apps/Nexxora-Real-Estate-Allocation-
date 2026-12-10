import io
import re

import pandas as pd
import streamlit as st

from lib.auth import can_see_money, log_action, require_login
from lib.data import fetch_all
from lib.db import get_client
from lib.timeutil import fmt
from lib.ui import naira

st.set_page_config(page_title="Land and Allocation", page_icon="🗂️", layout="wide")
me = require_login()
sb = get_client()
st.title("Land and Allocation")

if not can_see_money(me):
    st.info("Land files are available to staff with payment access.")
    st.stop()


def natural(s):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", str(s))]


def to_excel(sheets: dict) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        for name, df in sheets.items():
            df.to_excel(xw, index=False, sheet_name=name[:31])
    return buf.getvalue()


try:
    lands = sb.table("locations").select("id, name, active").order("name").execute().data or []
except Exception as e:
    print(f"[lands load] {e}")
    st.error("Could not load the lands. Please refresh the page.")
    st.stop()

lmap = {l["id"]: l for l in lands}
open_id = st.session_state.get("open_land")
if open_id not in lmap:
    open_id = None

# =====================================================================
# ALL LANDS (folders)
# =====================================================================
if open_id is None:
    try:
        ledger_all = fetch_all(
            lambda: sb.table("land_plot_ledger").select("location_id, agreed_price, paid_approved, paid_pending, balance")
        )
    except Exception as e:
        print(f"[land ledger] {e}")
        ledger_all = []
    stats = {}
    for r in ledger_all:
        s = stats.setdefault(r["location_id"], {"sold": 0, "value": 0.0, "received": 0.0, "balance": 0.0})
        s["sold"] += 1
        s["value"] += float(r["agreed_price"])
        s["received"] += float(r["paid_approved"])
        s["balance"] += float(r["balance"])

    if not lands:
        st.info("No lands have been added yet. An Admin can add them under Locations and Plots.")
        st.stop()

    st.caption("Open a land to see its plots, owners, payments and balances.")
    cols = st.columns(3)
    for i, l in enumerate(lands):
        s = stats.get(l["id"], {"sold": 0, "value": 0.0, "received": 0.0, "balance": 0.0})
        try:
            total = sb.table("plots").select("id", count="exact").eq("location_id", l["id"]).limit(1).execute().count or 0
        except Exception:
            total = 0
        with cols[i % 3]:
            with st.container(border=True):
                st.markdown(f"### 🗂️ {l['name']}")
                st.caption(f"{s['sold']} of {total} plots sold" + ("" if l.get("active", True) else " · inactive"))
                st.write(f"Value: **{naira(s['value'])}**")
                st.write(f"Received: **{naira(s['received'])}**")
                st.write(f"Outstanding: **{naira(s['balance'])}**")
                if st.button("Open land file", key=f"open_{l['id']}"):
                    st.session_state["open_land"] = l["id"]
                    st.rerun()
    st.stop()

# =====================================================================
# ONE LAND
# =====================================================================
land = lmap[open_id]
if st.button("← All lands"):
    st.session_state.pop("open_land", None)
    st.rerun()
st.header(f"🗂️ {land['name']}")

try:
    ledger = fetch_all(lambda: sb.table("land_plot_ledger").select("*").eq("location_id", open_id))
    plots = fetch_all(lambda: sb.table("plots").select("id, plot_no").eq("location_id", open_id))
    entries = fetch_all(
        lambda: sb.table("land_payment_entries").select("*").eq("location_id", open_id).order("paid_at", desc=True)
    )
except Exception as e:
    print(f"[land file] {e}")
    st.error("Could not load this land file. Please refresh the page.")
    st.stop()

by_plot = {r["plot_id"]: r for r in ledger}
value = sum(float(r["agreed_price"]) for r in ledger)
received = sum(float(r["paid_approved"]) for r in ledger)
pending = sum(float(r["paid_pending"]) for r in ledger)
balance = sum(float(r["balance"]) for r in ledger)

m = st.columns(5)
m[0].metric("Plots", f"{len(ledger)} sold / {len(plots)}")
m[1].metric("Total value", naira(value))
m[2].metric("Received (approved)", naira(received))
m[3].metric("Pending approval", naira(pending))
m[4].metric("Outstanding", naira(balance))

rows = []
for p in sorted(plots, key=lambda p: natural(p["plot_no"])):
    r = by_plot.get(p["id"])
    if r:
        agreed, paid = float(r["agreed_price"]), float(r["paid_approved"])
        if float(r["balance"]) <= 0 and paid > 0:
            status = "Fully paid"
        elif paid > 0 or float(r["paid_pending"]) > 0:
            status = "Part paid"
        else:
            status = "Sold, no payment yet"
        rows.append(
            {
                "Plot": p["plot_no"],
                "Owner": r["owner"],
                "Agreed price": naira(agreed),
                "Discount": naira(r["discount"]) if float(r.get("discount") or 0) > 0 else "-",
                "Paid (approved)": naira(paid),
                "Pending": naira(r["paid_pending"]),
                "Balance": naira(r["balance"]),
                "Paid %": round(100 * paid / agreed) if agreed else 0,
                "Status": status,
            }
        )
    else:
        rows.append(
            {"Plot": p["plot_no"], "Owner": "-", "Agreed price": "-", "Discount": "-", "Paid (approved)": "-",
             "Pending": "-", "Balance": "-", "Paid %": 0, "Status": "Free"}
        )

show = st.selectbox("Show", ["All plots", "Free", "Sold", "Fully paid", "With a balance"])
def keep(r):
    if show == "Free":
        return r["Status"] == "Free"
    if show == "Sold":
        return r["Status"] != "Free"
    if show == "Fully paid":
        return r["Status"] == "Fully paid"
    if show == "With a balance":
        return r["Status"] in ("Part paid", "Sold, no payment yet")
    return True

shown = [r for r in rows if keep(r)]
if shown:
    st.dataframe(
        pd.DataFrame(shown),
        hide_index=True,
        column_config={"Paid %": st.column_config.ProgressColumn("Paid", min_value=0, max_value=100, format="%d%%")},
    )
else:
    st.info("No plots match this filter.")

# ---------- Plot file ----------
st.subheader("Plot file")
sold = [p for p in sorted(plots, key=lambda p: natural(p["plot_no"])) if p["id"] in by_plot]
pn = {p["id"]: p["plot_no"] for p in plots}
pick = st.selectbox(
    "Open a plot",
    [None] + [p["id"] for p in sold],
    format_func=lambda i: "Select a plot" if i is None else f"Plot {pn[i]} - {by_plot[i]['owner']}",
    key=f"plotfile_{open_id}",
)
if pick:
    r = by_plot[pick]
    st.markdown(f"**Plot {pn[pick]}** · owner **{r['owner']}**")
    a1, a2, a3, a4 = st.columns(4)
    a1.metric("List price", naira(r["list_price"]) if r.get("list_price") else "-")
    a2.metric("Agreed price", naira(r["agreed_price"]))
    a3.metric("Paid (approved)", naira(r["paid_approved"]))
    a4.metric("Balance", naira(r["balance"]))
    mine = [e for e in entries if e["plot_sale_id"] == r["plot_sale_id"]]
    if mine:
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Date": fmt(e["paid_at"]),
                        "Receipt": e["receipt_no"],
                        "Owner": e["owner"],
                        "Amount": naira(e["amount"]),
                        "Company bank": e["company_bank"],
                        "Suggested by": e.get("suggested_by") or "-",
                        "Status": "Approved" if e["approved"] else "Pending approval",
                    }
                    for e in mine
                ]
            ),
            hide_index=True,
        )
    else:
        st.info("No payments on this plot yet.")

# ---------- Download ----------
plots_df = pd.DataFrame(rows).drop(columns=["Paid %"])
pay_df = pd.DataFrame(
    [
        {
            "Date": fmt(e["paid_at"]),
            "Receipt": e["receipt_no"],
            "Plot": e["plot_no"],
            "Owner": e["owner"],
            "Amount (₦)": float(e["amount"]),
            "Company bank": e["company_bank"],
            "Suggested by": e.get("suggested_by") or "",
            "Status": "Approved" if e["approved"] else "Pending approval",
        }
        for e in entries
    ]
)
st.download_button(
    "⬇️ Download this land file (Excel)",
    to_excel({"Plots": plots_df, "Payments": pay_df}),
    file_name=f"land-file-{land['name'].replace(' ', '-')}.xlsx",
    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    on_click=log_action,
    args=("land_file_exported", land["name"]),
)
