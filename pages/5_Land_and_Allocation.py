import io
import re

import pandas as pd
import streamlit as st

from lib.auth import can_see_money, log_action, require_login
from lib.data import fetch_all
from lib.db import get_client
from lib.folders import folder_card, state_bar
from lib.timeutil import fmt
from lib.ui import naira

st.set_page_config(page_title="Land and Allocation", page_icon="🗂️", layout="wide")
me = require_login()
sb = get_client()
st.title("Land and Allocation")

if not can_see_money(me):
    st.info("Land files are available to staff with payment access.")
    st.stop()

NO_STATE = "none"
NO_STATE_COLOR = "#64748B"


def natural(s):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", str(s))]


def to_excel(sheets: dict) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        for name, df in sheets.items():
            df.to_excel(xw, index=False, sheet_name=name[:31])
    return buf.getvalue()


try:
    states = sb.table("states").select("id, name, color, active").eq("active", True).order("name").execute().data or []
    lands = sb.table("locations").select("id, name, active, state_id").order("name").execute().data or []
    totals = {r["location_id"]: r for r in (sb.table("land_totals").select("*").execute().data or [])}
except Exception as e:
    print(f"[lands load] {e}")
    st.error("Could not load the lands. Please run the latest SQL update (06_states_and_scale.sql) and refresh.")
    st.stop()

smap = {s["id"]: s for s in states}
lmap = {l["id"]: l for l in lands}


def stats_of(land_ids):
    out = {"lands": 0, "sold": 0, "value": 0.0, "received": 0.0, "balance": 0.0}
    for lid in land_ids:
        t = totals.get(lid, {})
        out["lands"] += 1
        out["sold"] += int(t.get("plots_sold", 0) or 0)
        out["value"] += float(t.get("value", 0) or 0)
        out["received"] += float(t.get("received", 0) or 0)
        out["balance"] += float(t.get("outstanding", 0) or 0)
    return out


def state_key_of(land):
    sid = land.get("state_id")
    return sid if sid in smap else NO_STATE


def color_of(key) -> str:
    return smap[key]["color"] if key in smap else NO_STATE_COLOR


def name_of(key) -> str:
    return smap[key]["name"] if key in smap else "No state yet"


def go(state=None, land=None):
    st.session_state["open_state"] = state
    st.session_state["open_land"] = land
    st.rerun()


open_land = st.session_state.get("open_land")
if open_land not in lmap:
    open_land = None
open_state = st.session_state.get("open_state")
if open_state != NO_STATE and open_state not in smap:
    open_state = None

# =====================================================================
# LEVEL 1: STATES
# =====================================================================
if open_land is None and open_state is None:
    find = st.text_input("🔍 Search for a land by name", key="land_find_all", placeholder="Type the name of a land")
    if find.strip():
        hits = [l for l in lands if find.strip().lower() in l["name"].lower()]
        st.markdown(f"**{len(hits)} land(s) found**")
        cols = st.columns(3)
        for i, l in enumerate(hits):
            key = state_key_of(l)
            s = stats_of([l["id"]])
            with cols[i % 3]:
                folder_card(l["name"], color_of(key), [("Plots sold", s["sold"]), ("Outstanding", naira(s["balance"]))], subtitle=name_of(key))
                if st.button("Open land file", key=f"hit_{l['id']}"):
                    go(key, l["id"])
        if not hits:
            st.info("No land matches that name.")
        st.stop()

    if not lands:
        st.info("No lands have been added yet. An Admin can add them under Locations and Plots.")
        st.stop()

    st.caption("Open a state to see its lands.")
    groups = [(s["id"], [l["id"] for l in lands if l.get("state_id") == s["id"]]) for s in states]
    loose = [l["id"] for l in lands if state_key_of(l) == NO_STATE]
    if loose:
        groups.append((NO_STATE, loose))
    cols = st.columns(3)
    for i, (key, ids) in enumerate(groups):
        s = stats_of(ids)
        with cols[i % 3]:
            folder_card(
                name_of(key), color_of(key),
                [("Lands", s["lands"]), ("Plots sold", s["sold"]), ("Received", naira(s["received"])), ("Outstanding", naira(s["balance"]))],
            )
            if st.button("Open", key=f"state_{key}"):
                go(key, None)
    st.stop()

# =====================================================================
# LEVEL 2: LANDS INSIDE A STATE
# =====================================================================
if open_land is None:
    if st.button("← All states"):
        go(None, None)
    state_bar(name_of(open_state), color_of(open_state))
    inside = [l for l in lands if state_key_of(l) == open_state]
    find = st.text_input("🔍 Search for a land in this state", key=f"land_find_{open_state}", placeholder="Type the name of the land")
    if find.strip():
        inside = [l for l in inside if find.strip().lower() in l["name"].lower()]
    s = stats_of([l["id"] for l in inside])
    m = st.columns(4)
    m[0].metric("Lands", s["lands"])
    m[1].metric("Plots sold", s["sold"])
    m[2].metric("Received", naira(s["received"]))
    m[3].metric("Outstanding", naira(s["balance"]))
    if not inside:
        st.info("No lands here yet." if not find.strip() else "No land matches that name.")
        st.stop()
    cols = st.columns(3)
    for i, l in enumerate(inside):
        t = stats_of([l["id"]])
        with cols[i % 3]:
            folder_card(
                l["name"], color_of(open_state),
                [("Plots sold", t["sold"]), ("Value", naira(t["value"])), ("Received", naira(t["received"])), ("Outstanding", naira(t["balance"]))],
                subtitle="" if l.get("active", True) else "Inactive",
            )
            if st.button("Open land file", key=f"open_{l['id']}"):
                go(open_state, l["id"])
    st.stop()

# =====================================================================
# LEVEL 3: ONE LAND
# =====================================================================
land = lmap[open_land]
land_state = state_key_of(land)
if st.button(f"← {name_of(land_state)}"):
    go(land_state, None)
state_bar(f"{name_of(land_state)} › {land['name']}", color_of(land_state))

try:
    ledger = fetch_all(lambda: sb.table("land_plot_ledger").select("*").eq("location_id", open_land))
    plots = fetch_all(lambda: sb.table("plots").select("id, plot_no").eq("location_id", open_land))
    entries = fetch_all(
        lambda: sb.table("land_payment_entries").select("*").eq("location_id", open_land).order("paid_at", desc=True)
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

f1, f2 = st.columns([1, 2])
show = f1.selectbox("Show", ["All plots", "Free", "Sold", "Fully paid", "With a balance"])
find = f2.text_input("Search by owner name or plot number", key=f"plot_find_{open_land}")


def keep(r):
    if find.strip() and find.strip().lower() not in f"{r['Owner']} {r['Plot']}".lower():
        return False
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
        pd.DataFrame(shown), hide_index=True,
        column_config={"Paid %": st.column_config.ProgressColumn("Paid", min_value=0, max_value=100, format="%d%%")},
    )
else:
    st.info("No plots match.")

# ---------- Plot file ----------
st.subheader("Plot file")
sold = [p for p in sorted(plots, key=lambda p: natural(p["plot_no"])) if p["id"] in by_plot]
pn = {p["id"]: p["plot_no"] for p in plots}
pick = st.selectbox(
    "Open a plot",
    [None] + [p["id"] for p in sold],
    format_func=lambda i: "Select a plot" if i is None else f"Plot {pn[i]} - {by_plot[i]['owner']}",
    key=f"plotfile_{open_land}",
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
