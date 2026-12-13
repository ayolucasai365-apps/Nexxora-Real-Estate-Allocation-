import io

import pandas as pd
import streamlit as st

from lib.auth import can_see_money, has_access, log_action, require_login
from lib.clients import clean, search_customers
from lib.db import get_client
from lib.timeutil import fmt
from lib.ui import naira

st.set_page_config(page_title="Payments", page_icon="💳", layout="wide")
me = require_login()
sb = get_client()

ALLOC = "Allocate now (₦)"

st.title("Payments")
if not can_see_money(me):
    st.info("Payments are available to staff with payment access.")
    st.stop()


def acct_label(a: dict) -> str:
    bank = (a.get("banks") or {}).get("name", "Bank")
    return f"{bank} · {a['account_name']}" if a.get("account_name") else bank


def lands_of(p: dict) -> str:
    names = {
        (((a.get("plots") or {}).get("locations")) or {}).get("name", "-")
        for a in (p.get("payment_allocations") or [])
    }
    return ", ".join(sorted(names)) or "-"


def to_excel(df: pd.DataFrame) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        df.to_excel(xw, index=False, sheet_name="Payments")
    return buf.getvalue()


SELECT = (
    "*, customers(full_name), company_accounts(account_name, banks(name)), "
    "payment_allocations(amount, plots(plot_no, locations(name)))"
)

try:
    accounts = sb.table("company_accounts").select("id, account_name, banks(name)").eq("active", True).execute().data or []
    people = sb.table("profiles").select("id, full_name, email").execute().data or []
    waiting_total = sb.table("payments").select("id", count="exact").is_("approved_at", "null").limit(1).execute().count or 0
except Exception as e:
    print(f"[payments load] {e}")
    st.error("Could not load the payments. Please refresh the page.")
    st.stop()

pname = {p["id"]: (p.get("full_name") or p.get("email")) for p in people}
amap = {a["id"]: a for a in accounts}

can_enter = has_access(me, "enter")
tab_names = ["Ledger"] + (["New payment"] if can_enter else [])
tabs = st.tabs(tab_names)

# =====================================================================
# LEDGER
# =====================================================================
with tabs[0]:
    c1, c2 = st.columns([1, 2])
    show = c1.selectbox("Show", ["All", "Pending approval", "Approved"])
    find = c2.text_input("Search by client name, phone or receipt number", key="pay_find")

    rows = []
    try:
        q = sb.table("payments").select(SELECT).order("paid_at", desc=True)
        if show == "Pending approval":
            q = q.is_("approved_at", "null")
        elif show == "Approved":
            q = q.not_.is_("approved_at", "null")
        t = clean(find)
        if len(t) >= 2:
            ids = [c["id"] for c in search_customers(sb, t, limit=50)]
            flt = f"receipt_no.ilike.*{t}*"
            if ids:
                flt += f",customer_id.in.({','.join(ids)})"
            q = q.or_(flt)
        rows = q.limit(100).execute().data or []
    except Exception as e:
        print(f"[payments ledger] {e}")
        st.error("Could not load the ledger. Please try again.")

    m1, m2, m3 = st.columns(3)
    m1.metric("Payments shown", len(rows))
    m2.metric("Total of those shown", naira(sum(float(p["amount"]) for p in rows)))
    m3.metric("Waiting for approval (all)", waiting_total)
    st.caption("Showing the latest 100 payments that match. Search by client or receipt to find older ones.")

    if rows:
        table = pd.DataFrame(
            [
                {
                    "Receipt no.": p["receipt_no"],
                    "Date": fmt(p["paid_at"]),
                    "Payment meant for": (p.get("customers") or {}).get("full_name", "-"),
                    "Paid by": p["paid_by"],
                    "Amount": naira(p["amount"]),
                    "Company bank": acct_label(p.get("company_accounts") or {}),
                    "Suggested by": p.get("suggested_by") or "-",
                    "Land": lands_of(p),
                    "Status": "🔒 Approved" if p.get("approved_at") else "Pending approval",
                    "Checked": "Yes" if p.get("checked_at") else "No",
                }
                for p in rows
            ]
        )
        st.dataframe(table, hide_index=True)

        export = pd.DataFrame(
            [
                {
                    "Receipt no.": p["receipt_no"],
                    "Date": fmt(p["paid_at"]),
                    "Payment meant for": (p.get("customers") or {}).get("full_name", ""),
                    "Paid by": p["paid_by"],
                    "Amount (₦)": float(p["amount"]),
                    "Company bank": acct_label(p.get("company_accounts") or {}),
                    "Suggested by": p.get("suggested_by") or "",
                    "Land": lands_of(p),
                    "Approved": "Yes" if p.get("approved_at") else "No",
                    "Checked": "Yes" if p.get("checked_at") else "No",
                }
                for p in rows
            ]
        )
        d1, d2 = st.columns(2)
        d1.download_button(
            "⬇️ Excel", to_excel(export), file_name="payments.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            on_click=log_action, args=("payments_exported", "excel"),
        )
        d2.download_button(
            "⬇️ CSV", export.to_csv(index=False).encode("utf-8-sig"), file_name="payments.csv",
            mime="text/csv", on_click=log_action, args=("payments_exported", "csv"),
        )

        with st.expander("🔎 Open a payment"):
            by_receipt = {p["receipt_no"]: p for p in rows}
            pick = st.selectbox("Receipt", list(by_receipt.keys()))
            p = by_receipt[pick]
            st.write(
                f"**{naira(p['amount'])}** for **{(p.get('customers') or {}).get('full_name', '-')}** · "
                f"{acct_label(p.get('company_accounts') or {})} · {fmt(p['paid_at'])}"
            )
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Land": (((a.get("plots") or {}).get("locations")) or {}).get("name", "-"),
                            "Plot": (a.get("plots") or {}).get("plot_no", "-"),
                            "Amount": naira(a["amount"]),
                        }
                        for a in (p.get("payment_allocations") or [])
                    ]
                ),
                hide_index=True,
            )
            st.caption(
                f"Entered by {pname.get(p['entered_by'], '-')}"
                f" · Approved by {pname.get(p.get('approved_by'), '-')} ({fmt(p.get('approved_at'))})"
                f" · Checked by {pname.get(p.get('checked_by'), '-')} ({fmt(p.get('checked_at'))})"
            )
    else:
        st.info("No payments to show.")

if not can_enter:
    st.stop()

# =====================================================================
# NEW PAYMENT
# =====================================================================
with tabs[1]:
    n = st.session_state.get("pay_nonce", 0)
    k = lambda name: f"{name}_{n}"

    saved = st.session_state.pop("saved_msg", None)
    if saved:
        st.success(saved)

    if not accounts:
        st.warning("No company bank accounts are set up yet. Ask an Admin to add them under Settings.")
        st.stop()

    st.caption("Date and time are recorded automatically when you save.")

    acct_id = st.selectbox(
        "Company bank credited", list(amap.keys()), format_func=lambda i: acct_label(amap[i]), key=k("acct")
    )
    amount = st.number_input("Amount (₦)", min_value=0.0, step=1000.0, format="%.2f", key=k("amount"))
    paid_by = st.text_input("Paid by (name on the payment)", key=k("paid_by"))

    # ---------------- Payment meant for: ONE searchable dropdown ----------------
    sel_key = k("client_sel")

    def add_client_cb():
        """Runs before the page reloads: saves the new client and selects them."""
        first = clean(st.session_state.get(k("nc_first"), ""))
        last = clean(st.session_state.get(k("nc_last"), ""))
        phone = clean(st.session_state.get(k("nc_phone"), ""))
        if not (first and last):
            return
        full = f"{first} {last}"
        try:
            res = sb.table("customers").insert({"full_name": full, "phone": phone or None}).execute()
            log_action("customer_created", full)
            st.session_state[sel_key] = res.data[0]["id"]
            st.session_state[k("nc_first")] = ""
            st.session_state[k("nc_last")] = ""
            st.session_state[k("nc_phone")] = ""
            st.session_state[k("nc_msg")] = f"Added {full} and selected them."
        except Exception as e:
            print(f"[add client] {e}")
            st.session_state[k("nc_err")] = True

    try:
        cust_rows = (
            sb.table("customers").select("id, full_name, phone").order("full_name").limit(5000).execute().data or []
        )
    except Exception as e:
        print(f"[load clients] {e}")
        cust_rows = []
        st.error("Could not load the client list. Please refresh the page.")

    cust_by_id = {c["id"]: c for c in cust_rows}

    def client_label(i):
        c = cust_by_id[i]
        ph = c.get("phone")
        return f"{c.get('full_name', '-')} · {ph}" if ph else c.get("full_name", "-")

    client_id = st.selectbox(
        "Payment meant for:   type a name or phone number to search",
        list(cust_by_id.keys()),
        index=None,
        format_func=client_label,
        placeholder="Start typing, e.g. Adeola",
        key=sel_key,
    )
    client_name = (cust_by_id[client_id].get("full_name") or "-") if client_id else None

    if st.session_state.pop(k("nc_err"), False):
        st.error("Could not add the client. Please check the details and try again.")
    nc_msg = st.session_state.pop(k("nc_msg"), None)
    if nc_msg:
        st.success(nc_msg)

    with st.expander("➕ Not in the list? Add new client"):
        a, b = st.columns(2)
        a.text_input("First name", key=k("nc_first"))
        b.text_input("Last name", key=k("nc_last"))
        st.text_input("Phone number (optional)", key=k("nc_phone"))
        st.button(
            "Add and select client",
            key=k("nc_add"),
            on_click=add_client_cb,
            disabled=not (clean(st.session_state.get(k("nc_first"), "")) and clean(st.session_state.get(k("nc_last"), ""))),
        )

    suggested_by = st.text_input("Suggested by (staff)", key=k("suggested"))

    # ---------- Allocation ----------
    st.subheader("Allocate this payment")
    lines, remaining, ready_lines, auto, ledger = [], [], False, False, []
    if client_id is None:
        st.info("Select the client first. Their plots will appear here.")
    else:
        try:
            ledger = (
                sb.table("land_plot_ledger")
                .select("plot_sale_id, location, plot_no, agreed_price, paid_approved, paid_pending, balance")
                .eq("customer_id", client_id)
                .order("location")
                .execute()
                .data
                or []
            )
        except Exception as e:
            print(f"[ledger] {e}")
            ledger = []
        if not ledger:
            st.info("This client has no plots yet. Record their plot sale first (Plot Sales menu).")
        else:
            remaining = [
                max(float(r["agreed_price"]) - float(r["paid_approved"]) - float(r["paid_pending"]), 0.0)
                for r in ledger
            ]
            auto = st.checkbox(
                "Allocate automatically (fills this client's plots in order)",
                value=(len(ledger) == 1),
                key=k(f"auto_{client_id}"),
                help="Untick to split the payment yourself across several plots.",
            )
            if auto:
                left = round(float(amount or 0), 2)
                lines = []
                for r in remaining:
                    take = round(min(r, left), 2)
                    lines.append(take)
                    left = round(left - take, 2)
                st.dataframe(
                    pd.DataFrame(
                        {
                            "Land": [r["location"] for r in ledger],
                            "Plot": [r["plot_no"] for r in ledger],
                            "Remaining before": [naira(x) for x in remaining],
                            "Allocated now": [naira(v) for v in lines],
                        }
                    ),
                    hide_index=True,
                )
            else:
                df = pd.DataFrame(
                    {
                        "Land": [r["location"] for r in ledger],
                        "Plot": [r["plot_no"] for r in ledger],
                        "Agreed price": [naira(r["agreed_price"]) for r in ledger],
                        "Paid so far": [naira(float(r["paid_approved"]) + float(r["paid_pending"])) for r in ledger],
                        "Remaining": [naira(x) for x in remaining],
                        ALLOC: [0.0] * len(ledger),
                    }
                )
                edited = st.data_editor(
                    df,
                    hide_index=True,
                    key=k(f"alloc_{client_id}"),
                    disabled=[c for c in df.columns if c != ALLOC],
                    column_config={ALLOC: st.column_config.NumberColumn(ALLOC, min_value=0.0, step=1000.0, format="%.2f")},
                )
                lines = [round(float(v or 0), 2) for v in edited[ALLOC]]
            ready_lines = True

    total = round(sum(lines), 2)
    amt = round(float(amount or 0), 2)
    over = [i for i, v in enumerate(lines) if v > remaining[i] + 0.004]
    ok_total = ready_lines and amt > 0 and total == amt

    if ready_lines and amt > 0:
        if total != amt:
            if auto and total < amt:
                st.error(f"This amount is more than the {naira(total)} this client still owes on their plots.")
            elif total == 0:
                st.info("Nothing is allocated yet. Type the amount against a plot above, or tick Allocate automatically.")
            else:
                st.error(f"Allocated: {naira(total)} of {naira(amt)}. Allocations must add up to the amount paid.")
        elif over:
            st.error(
                "A line is more than the plot's remaining balance: "
                + ", ".join(f"{ledger[i]['location']} plot {ledger[i]['plot_no']}" for i in over)
            )
        else:
            st.success(f"Allocated: {naira(total)} of {naira(amt)}")

    ready = ok_total and not over and bool(paid_by.strip()) and client_id is not None and acct_id is not None
    if st.button("Save payment", type="primary", disabled=not ready, key=k("save")):
        payload = [
            {"plot_sale_id": ledger[i]["plot_sale_id"], "amount": lines[i]}
            for i in range(len(lines))
            if lines[i] > 0
        ]
        try:
            pid = (
                sb.rpc(
                    "record_payment",
                    {
                        "p_company_account_id": acct_id,
                        "p_amount": amt,
                        "p_paid_by": paid_by.strip(),
                        "p_customer_id": client_id,
                        "p_suggested_by": suggested_by.strip() or None,
                        "p_allocations": payload,
                    },
                )
                .execute()
                .data
            )
            receipt = sb.table("payments").select("receipt_no").eq("id", pid).single().execute().data["receipt_no"]
            log_action("payment_recorded", f"{receipt} {naira(amt)} {client_name or ''}")
            st.session_state["saved_msg"] = f"Payment saved. Receipt {receipt}. It is now waiting for approval."
            st.session_state["pay_nonce"] = n + 1
            st.rerun()
        except Exception as e:
            print(f"[record payment] {e}")
            msg = getattr(e, "message", "") if getattr(e, "code", "") == "P0001" else ""
            st.error(msg or "Could not save the payment. Please check the details and try again.")
