import io

import pandas as pd
import streamlit as st

from lib.auth import can_see_money, has_access, log_action, require_login
from lib.clients import quick_add_client
from lib.data import fetch_all
from lib.db import get_client
from lib.timeutil import fmt
from lib.ui import naira

st.set_page_config(page_title="Clients", page_icon="👥", layout="wide")
me = require_login()
sb = get_client()
st.title("Clients")
money = can_see_money(me)


def to_excel(sheets: dict) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        for name, df in sheets.items():
            df.to_excel(xw, index=False, sheet_name=name[:31])
    return buf.getvalue()


try:
    customers = fetch_all(lambda: sb.table("customers").select("id, full_name, phone").order("full_name"))
    ledger = (
        fetch_all(lambda: sb.table("land_plot_ledger").select("customer_id, agreed_price, paid_approved, paid_pending, balance"))
        if money
        else []
    )
except Exception as e:
    print(f"[clients load] {e}")
    st.error("Could not load the clients. Please refresh the page.")
    st.stop()

agg = {}
for r in ledger:
    a = agg.setdefault(r["customer_id"], {"plots": 0, "agreed": 0.0, "paid": 0.0, "balance": 0.0})
    a["plots"] += 1
    a["agreed"] += float(r["agreed_price"])
    a["paid"] += float(r["paid_approved"])
    a["balance"] += float(r["balance"])

cmap = {c["id"]: c for c in customers}

# ---------- Overview ----------
find = st.text_input("Search by name or phone")
rows = [c for c in customers if not find.strip() or find.strip().lower() in f"{c['full_name']} {c.get('phone') or ''}".lower()]
m1, m2, m3 = st.columns(3)
m1.metric("Clients", len(rows))
if money:
    m2.metric("Total agreed", naira(sum(agg.get(c["id"], {}).get("agreed", 0) for c in rows)))
    m3.metric("Outstanding", naira(sum(agg.get(c["id"], {}).get("balance", 0) for c in rows)))

if rows:
    table = []
    for c in rows:
        a = agg.get(c["id"], {})
        row = {"Client": c["full_name"], "Phone": c.get("phone") or "-"}
        if money:
            row.update(
                {
                    "Plots": a.get("plots", 0),
                    "Agreed": naira(a.get("agreed", 0)),
                    "Paid (approved)": naira(a.get("paid", 0)),
                    "Balance": naira(a.get("balance", 0)),
                }
            )
        table.append(row)
    st.dataframe(pd.DataFrame(table), hide_index=True)
else:
    st.info("No clients found.")

# ---------- Open a client ----------
st.subheader("Client file")
if "_pick_client_page" in st.session_state:
    st.session_state["cl_pick"] = st.session_state.pop("_pick_client_page")

cid = st.selectbox(
    "Open a client",
    [None] + [c["id"] for c in customers],
    format_func=lambda i: "Select a client" if i is None else cmap[i]["full_name"],
    key="cl_pick",
)
if has_access(me, "enter"):
    quick_add_client(sb, "cl_qa", "_pick_client_page")

if cid:
    c = cmap[cid]
    st.markdown(f"### {c['full_name']}")
    st.caption(f"Phone: {c.get('phone') or '-'}")

    if money:
        try:
            plots = fetch_all(lambda: sb.table("land_plot_ledger").select("*").eq("customer_id", cid).order("location"))
            pays = fetch_all(
                lambda: sb.table("payments")
                .select("receipt_no, paid_at, amount, suggested_by, approved_at, company_accounts(account_name, banks(name))")
                .eq("customer_id", cid)
                .order("paid_at", desc=True)
            )
        except Exception as e:
            print(f"[client file] {e}")
            plots, pays = [], []

        a = agg.get(cid, {})
        k1, k2, k3, k4 = st.columns(4)
        k1.metric("Plots", a.get("plots", 0))
        k2.metric("Total agreed", naira(a.get("agreed", 0)))
        k3.metric("Paid (approved)", naira(a.get("paid", 0)))
        k4.metric("Balance", naira(a.get("balance", 0)))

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
                plot_df,
                hide_index=True,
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
                on_click=log_action,
                args=("statement_exported", c["full_name"]),
            )

    if has_access(me, "enter"):
        with st.expander("✏️ Correct this client's name or phone number"):
            new_name = st.text_input("Full name", value=c["full_name"], key=f"cl_name_{cid}")
            new_phone = st.text_input("Phone number", value=c.get("phone") or "", key=f"cl_phone_{cid}")
            if st.button("Save changes", key=f"cl_save_{cid}"):
                if len(new_name.strip()) < 3:
                    st.error("Please enter the client's full name.")
                else:
                    try:
                        sb.table("customers").update(
                            {"full_name": new_name.strip(), "phone": new_phone.strip() or None}
                        ).eq("id", cid).execute()
                        log_action("client_edited", f"{c['full_name']} -> {new_name.strip()}")
                        st.toast("Client updated.")
                        st.rerun()
                    except Exception as e:
                        if "23505" in str(e) or "duplicate" in str(e).lower():
                            st.error("Another client already has exactly this name. Add a middle name or initial to tell them apart.")
                        else:
                            print(f"[client edit] {e}")
                            st.error("Could not save the changes. Ask an Admin if the problem continues.")
