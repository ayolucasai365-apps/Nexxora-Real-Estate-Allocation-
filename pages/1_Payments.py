import io

import pandas as pd
import streamlit as st

from lib.auth import can_see_money, has_access, log_action, require_login
from lib.data import fetch_all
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
        (((a.get("plots") or {}).get("locations")) or {}).get("name", "—")
        for a in (p.get("payment_allocations") or [])
    }
    return ", ".join(sorted(names)) or "—"


def to_excel(df: pd.DataFrame) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        df.to_excel(xw, index=False, sheet_name="Payments")
    return buf.getvalue()


try:
    accounts = sb.table("company_accounts").select("id, account_name, banks(name)").eq("active", True).execute().data or []
    customers = sb.table("customers").select("id, full_name, phone").order("full_name").execute().data or []
    payments = fetch_all(
        lambda: sb.table("payments")
        .select(
            "*, customers(full_name), company_accounts(account_name, banks(name)), "
            "payment_allocations(amount, plots(plot_no, locations(name)))"
        )
        .order("paid_at", desc=True)
    )
    people = sb.table("profiles").select("id, full_name, email").execute().data or []
except Exception as e:
    print(f"[payments load] {e}")
    st.error("Could not load the payments. Please refresh the page.")
    st.stop()

pname = {p["id"]: (p.get("full_name") or p.get("email")) for p in people}
cname = {c["id"]: c["full_name"] for c in customers}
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
    find = c2.text_input("Search by client or receipt number")

    rows = []
    for p in payments:
        approved = p.get("approved_at") is not None
        if show == "Pending approval" and approved:
            continue
        if show == "Approved" and not approved:
            continue
        client = (p.get("customers") or {}).get("full_name", "—")
        if find.strip() and find.strip().lower() not in f"{client} {p['receipt_no']}".lower():
            continue
        rows.append(p)

    m1, m2, m3 = st.columns(3)
    m1.metric("Payments shown", len(rows))
    m2.metric("Total amount", naira(sum(float(p["amount"]) for p in rows)))
    m3.metric("Waiting for approval", sum(1 for p in rows if p.get("approved_at") is None))

    if rows:
        table = pd.DataFrame(
            [
                {
                    "Receipt no.": p["receipt_no"],
                    "Date": fmt(p["paid_at"]),
                    "Payment meant for": (p.get("customers") or {}).get("full_name", "—"),
                    "Paid by": p["paid_by"],
                    "Amount": naira(p["amount"]),
                    "Company bank": acct_label(p.get("company_accounts") or {}),
                    "Suggested by": p.get("suggested_by") or "—",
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
            "⬇️ Excel",
            to_excel(export),
            file_name="payments.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            on_click=log_action,
            args=("payments_exported", "excel"),
        )
        d2.download_button(
            "⬇️ CSV",
            export.to_csv(index=False).encode("utf-8-sig"),
            file_name="payments.csv",
            mime="text/csv",
            on_click=log_action,
            args=("payments_exported", "csv"),
        )

        with st.expander("🔎 Open a payment"):
            by_receipt = {p["receipt_no"]: p for p in rows}
            pick = st.selectbox("Receipt", list(by_receipt.keys()))
            p = by_receipt[pick]
            st.write(
                f"**{naira(p['amount'])}** for **{(p.get('customers') or {}).get('full_name', '—')}** · "
                f"{acct_label(p.get('company_accounts') or {})} · {fmt(p['paid_at'])}"
            )
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Land": (((a.get("plots") or {}).get("locations")) or {}).get("name", "—"),
                            "Plot": (a.get("plots") or {}).get("plot_no", "—"),
                            "Amount": naira(a["amount"]),
                        }
                        for a in (p.get("payment_allocations") or [])
                    ]
                ),
                hide_index=True,
            )
            st.caption(
                f"Entered by {pname.get(p['entered_by'], '—')}"
                f" · Approved by {pname.get(p.get('approved_by'), '—')} ({fmt(p.get('approved_at'))})"
                f" · Checked by {pname.get(p.get('checked_by'), '—')} ({fmt(p.get('checked_at'))})"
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

    # A client picked by quick add / "same person" is applied before the picker is drawn
    if "_pick_client" in st.session_state:
        st.session_state[k("client")] = st.session_state.pop("_pick_client")

    if not accounts:
        st.warning("No company bank accounts are set up yet. Ask an Admin to add them.")
        st.stop()

    st.caption("Date and time are recorded automatically when you save.")

    acct_id = st.selectbox(
        "Company bank credited",
        list(amap.keys()),
        format_func=lambda i: acct_label(amap[i]),
        key=k("acct"),
    )
    amount = st.number_input("Amount (₦)", min_value=0.0, step=1000.0, format="%.2f", key=k("amount"))
    paid_by = st.text_input("Paid by (name on the payment)", key=k("paid_by"))

    client_id = st.selectbox(
        "Payment meant for (the client who owns this payment)",
        [None] + [c["id"] for c in customers],
        format_func=lambda i: "Select client" if i is None else cname[i],
        key=k("client"),
    )

    # ---------- Quick add new client ----------
    def add_client(name: str, phone: str):
        try:
            res = sb.table("customers").insert({"full_name": name, "phone": phone or None}).execute()
            new_id = res.data[0]["id"]
            log_action("client_added", name)
            st.session_state.pop("qa_matches", None)
            st.session_state.pop("qa_different_of", None)
            st.session_state["_pick_client"] = new_id
            st.rerun()
        except st.errors.StreamlitAPIException:
            raise
        except Exception as e:
            if "23505" in str(e) or "duplicate" in str(e).lower():
                st.error(
                    "A client with exactly this name already exists. If this is a different person, "
                    "add a middle name or initial, for example Adeola H. Bello."
                )
            else:
                print(f"[add client] {e}")
                st.error("Could not add the client. Please try again.")

    with st.expander("➕ Add new client"):
        qa_name = st.text_input("Client's full name", key=k("qa_name"))
        qa_phone = st.text_input("Phone number", key=k("qa_phone"))
        if st.button("Check and add client", key=k("qa_go")):
            name = qa_name.strip()
            if len(name) < 3:
                st.error("Please enter the client's full name.")
            else:
                different = st.session_state.get("qa_different_of", set())
                if different and name.lower() not in different:
                    add_client(name, qa_phone.strip())
                else:
                    try:
                        found = (
                            sb.rpc("find_similar_customers", {"p_name": name, "p_phone": qa_phone.strip() or None})
                            .execute()
                            .data
                            or []
                        )
                    except Exception as e:
                        print(f"[similar] {e}")
                        found = []
                    if found:
                        st.session_state["qa_matches"] = {"name": name, "rows": found}
                    else:
                        add_client(name, qa_phone.strip())

        qa = st.session_state.get("qa_matches")
        if qa:
            st.warning("Possible match found. Is this the same person?")
            for m in qa["rows"]:
                st.write(f"**{m['full_name']}** · {m.get('phone') or 'no phone'} · {m['live_plots']} plot(s)")
                if st.button("Yes, same person: use this client", key=f"use_{m['id']}"):
                    st.session_state["_pick_client"] = m["id"]
                    st.session_state.pop("qa_matches", None)
                    st.rerun()
            if st.button("No, different person", key=k("qa_diff")):
                st.session_state["qa_different_of"] = {m["full_name"].strip().lower() for m in qa["rows"]}
                st.session_state.pop("qa_matches", None)
                st.info(
                    "Please add a middle name or initial to the name (for example Adeola H. Bello) "
                    "and their own phone number, then press Check and add client again."
                )

    suggested_by = st.text_input("Suggested by (staff)", key=k("suggested"))

    # ---------- Allocation ----------
    st.subheader("Allocate this payment")
    lines, remaining, ready_lines, auto = [], [], False, False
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
            log_action("payment_recorded", f"{receipt} {naira(amt)} {cname.get(client_id, '')}")
            st.session_state["saved_msg"] = f"Payment saved. Receipt {receipt}. It is now waiting for approval."
            st.session_state["pay_nonce"] = n + 1
            st.rerun()
        except st.errors.StreamlitAPIException:
            raise
        except Exception as e:
            print(f"[record payment] {e}")
            msg = getattr(e, "message", "") if getattr(e, "code", "") == "P0001" else ""
            st.error(msg or "Could not save the payment. Please check the details and try again.")
