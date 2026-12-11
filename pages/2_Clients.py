import hashlib
import io
import string

import pandas as pd
import streamlit as st

from lib.auth import can_see_money, has_access, log_action, require_login
from lib.clients import clean, quick_add_client
from lib.data import fetch_all
from lib.db import get_client
from lib.timeutil import fmt
from lib.ui import naira

st.set_page_config(page_title="Clients", page_icon="👥", layout="wide")
me = require_login()
sb = get_client()
money = can_see_money(me)
PAGE = 25


def to_excel(sheets: dict) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        for name, df in sheets.items():
            df.to_excel(xw, index=False, sheet_name=name[:31])
    return buf.getvalue()


# A client added from this page opens straight away
if "_open_client" in st.session_state:
    st.session_state["open_client"] = st.session_state.pop("_open_client")[0]
open_cid = st.session_state.get("open_client")

# =====================================================================
# ONE CLIENT
# =====================================================================
if open_cid:
    if st.button("← Back to search"):
        st.session_state.pop("open_client", None)
        st.rerun()
    try:
        c = sb.table("customers").select("id, full_name, phone").eq("id", open_cid).single().execute().data
    except Exception as e:
        print(f"[client open] {e}")
        c = None
    if not c:
        st.error("Could not open this client.")
        st.stop()

    st.title(c["full_name"])
    st.caption(f"Phone: {c.get('phone') or '-'}")

    if money:
        try:
            plots = fetch_all(lambda: sb.table("land_plot_ledger").select("*").eq("customer_id", open_cid).order("location"))
            pays = fetch_all(
                lambda: sb.table("payments")
                .select("receipt_no, paid_at, amount, suggested_by, approved_at, company_accounts(account_name, banks(name))")
                .eq("customer_id", open_cid)
                .order("paid_at", desc=True)
            )
        except Exception as e:
            print(f"[client file] {e}")
            plots, pays = [], []

        agreed = sum(float(r["agreed_price"]) for r in plots)
        paid = sum(float(r["paid_approved"]) for r in plots)
        k1, k2, k3, k4 = st.columns(4)
        k1.metric("Plots", len(plots))
        k2.metric("Total agreed", naira(agreed))
        k3.metric("Paid (approved)", naira(paid))
        k4.metric("Balance", naira(sum(float(r["balance"]) for r in plots)))

        plot_df = pd.DataFrame(
            [
                {
                    "Land": r["location"],
                    "Plot": r["plot_no"],
                    "List price": naira(r["list_price"]) if r.get("list_price") else "-",
                    "Agreed price": naira(r["agreed_price"]),
                    "Paid (approved)": naira(r["paid_approved"]),
                    "Pending": naira(r["paid_pending"]),
                    "Balance": naira(r["balance"]),
                    "Paid %": round(100 * float(r["paid_approved"]) / float(r["agreed_price"])) if float(r["agreed_price"]) else 0,
                }
                for r in plots
            ]
        )
        st.markdown("**Plots being paid for**")
        if plot_df.empty:
            st.info("This client has no plots yet. Add one under Plot Sales.")
        else:
            st.dataframe(
                plot_df, hide_index=True,
                column_config={"Paid %": st.column_config.ProgressColumn("Paid", min_value=0, max_value=100, format="%d%%")},
            )

        pay_df = pd.DataFrame(
            [
                {
                    "Date": fmt(p["paid_at"]),
                    "Receipt": p["receipt_no"],
                    "Amount": naira(p["amount"]),
                    "Company bank": (
                        ((p.get("company_accounts") or {}).get("banks") or {}).get("name", "-")
                        + (f" - {(p.get('company_accounts') or {}).get('account_name')}" if (p.get("company_accounts") or {}).get("account_name") else "")
                    ),
                    "Suggested by": p.get("suggested_by") or "-",
                    "Status": "Approved" if p.get("approved_at") else "Pending approval",
                }
                for p in pays
            ]
        )
        st.markdown("**Payment history**")
        if pay_df.empty:
            st.info("No payments yet.")
        else:
            st.dataframe(pay_df, hide_index=True)
        if not plot_df.empty or not pay_df.empty:
            st.download_button(
                "⬇️ Statement (Excel)",
                to_excel({"Plots": plot_df.drop(columns=["Paid %"], errors="ignore"), "Payments": pay_df}),
                file_name=f"statement-{c['full_name'].replace(' ', '-')}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                on_click=log_action, args=("statement_exported", c["full_name"]),
            )

    if has_access(me, "enter"):
        with st.expander("✏️ Correct this client's name or phone number"):
            new_name = st.text_input("Full name", value=c["full_name"], key=f"cl_name_{open_cid}")
            new_phone = st.text_input("Phone number", value=c.get("phone") or "", key=f"cl_phone_{open_cid}")
            if st.button("Save changes", key=f"cl_save_{open_cid}"):
                if len(new_name.strip()) < 3:
                    st.error("Please enter the client's full name.")
                else:
                    try:
                        sb.table("customers").update(
                            {"full_name": new_name.strip(), "phone": new_phone.strip() or None}
                        ).eq("id", open_cid).execute()
                        log_action("client_edited", f"{c['full_name']} -> {new_name.strip()}")
                        st.toast("Client updated.")
                        st.rerun()
                    except Exception as e:
                        if "23505" in str(e) or "duplicate" in str(e).lower():
                            st.error("Another client already has exactly this name. Add a middle name or initial to tell them apart.")
                        else:
                            print(f"[client edit] {e}")
                            st.error("Could not save the changes. Ask an Admin if the problem continues.")
    st.stop()

# =====================================================================
# SEARCH
# =====================================================================
st.title("Clients")

c1, c2 = st.columns(2)
q = c1.text_input("🔍 Search by name or phone number", key="cl_q", placeholder="Type any part of a name or number")
land_q = c2.text_input(
    "🏞️ Search by land", key="cl_land", placeholder="Type the name of the land", disabled=not money,
    help="Shows every client who bought a plot in a land matching what you type.",
)
letter = st.pills("Names starting with", ["All"] + list(string.ascii_uppercase), selection_mode="single", default="All", key="cl_letter")
letter = None if letter in (None, "All") else letter

if has_access(me, "enter"):
    quick_add_client(sb, "cl_qa", "_open_client")

t, lt = clean(q), clean(land_q)
sig = (t, lt, letter)
if st.session_state.get("cl_sig") != sig:
    st.session_state["cl_sig"] = sig
    st.session_state["cl_page"] = 0
page = st.session_state.get("cl_page", 0)

rows, total, extra = [], 0, {}
try:
    if lt and money:
        # clients who bought in a land that matches what was typed
        sold = fetch_all(
            lambda: sb.table("land_plot_ledger")
            .select("customer_id, owner, location, plot_no, agreed_price, paid_approved, balance")
            .ilike("location", f"%{lt}%")
        )
        grouped = {}
        for r in sold:
            g = grouped.setdefault(r["customer_id"], {"owner": r["owner"], "lands": set(), "plots": 0, "agreed": 0.0, "paid": 0.0, "balance": 0.0})
            g["lands"].add(r["location"])
            g["plots"] += 1
            g["agreed"] += float(r["agreed_price"])
            g["paid"] += float(r["paid_approved"])
            g["balance"] += float(r["balance"])
        people = sorted(grouped.items(), key=lambda kv: kv[1]["owner"].lower())
        if t:
            people = [kv for kv in people if t.lower() in kv[1]["owner"].lower()]
        if letter:
            people = [kv for kv in people if kv[1]["owner"].upper().startswith(letter)]
        total = len(people)
        chunk = people[page * PAGE:(page + 1) * PAGE]
        ids = [cid for cid, _ in chunk]
        phones = {}
        if ids:
            phones = {r["id"]: r.get("phone") for r in (sb.table("customers").select("id, phone").in_("id", ids).execute().data or [])}
        rows = [{"id": cid, "full_name": g["owner"], "phone": phones.get(cid)} for cid, g in chunk]
        extra = {cid: g for cid, g in chunk}
    else:
        query = sb.table("customers").select("id, full_name, phone", count="exact").order("full_name")
        if t:
            query = query.or_(f"full_name.ilike.*{t}*,phone.ilike.*{t}*")
        if letter:
            query = query.ilike("full_name", f"{letter}%")
        res = query.range(page * PAGE, page * PAGE + PAGE - 1).execute()
        rows, total = res.data or [], res.count or 0
        if money and rows:
            ids = [r["id"] for r in rows]
            for r in sb.table("land_plot_ledger").select("customer_id, location, agreed_price, paid_approved, balance").in_("customer_id", ids).execute().data or []:
                g = extra.setdefault(r["customer_id"], {"lands": set(), "plots": 0, "agreed": 0.0, "paid": 0.0, "balance": 0.0})
                g["lands"].add(r["location"])
                g["plots"] += 1
                g["agreed"] += float(r["agreed_price"])
                g["paid"] += float(r["paid_approved"])
                g["balance"] += float(r["balance"])
except Exception as e:
    print(f"[clients search] {e}")
    st.error("Could not search the clients. Please try again.")
    st.stop()

pages_total = max((total + PAGE - 1) // PAGE, 1)
st.markdown(f"**{total:,} client{'s' if total != 1 else ''} found**" + (f" · page {page + 1} of {pages_total}" if total > PAGE else ""))

if not rows:
    st.info("No clients match. Try fewer letters, or check the spelling.")
else:
    table = []
    for r in rows:
        g = extra.get(r["id"], {})
        row = {"Client": r["full_name"], "Phone": r.get("phone") or "-"}
        if money:
            row.update(
                {
                    "Land": ", ".join(sorted(g.get("lands", []))) or "-",
                    "Plots": g.get("plots", 0),
                    "Paid (approved)": naira(g.get("paid", 0)),
                    "Balance": naira(g.get("balance", 0)),
                }
            )
        table.append(row)
    try:
        event = st.dataframe(
            pd.DataFrame(table), hide_index=True, on_select="rerun", selection_mode="single-row",
            key=f"cl_table_{hashlib.md5(repr(sig).encode()).hexdigest()[:8]}_{page}",
        )
        chosen = event.selection.rows if event and event.selection else []
        if chosen:
            st.session_state["open_client"] = rows[chosen[0]]["id"]
            st.rerun()
        st.caption("Tap a row to open the client's file.")
    except TypeError:
        st.dataframe(pd.DataFrame(table), hide_index=True)
        pick = st.selectbox("Open a client", [None] + [r["id"] for r in rows],
                            format_func=lambda i: "Select a client" if i is None else next(r["full_name"] for r in rows if r["id"] == i))
        if pick:
            st.session_state["open_client"] = pick
            st.rerun()

    b1, b2, b3 = st.columns([1, 1, 4])
    if b1.button("◀ Previous", disabled=page == 0):
        st.session_state["cl_page"] = page - 1
        st.rerun()
    if b2.button("Next ▶", disabled=page + 1 >= pages_total):
        st.session_state["cl_page"] = page + 1
        st.rerun()
