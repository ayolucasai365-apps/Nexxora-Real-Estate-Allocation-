import pandas as pd
import streamlit as st

from lib.auth import can_see_money, has_access, is_admin, log_action, require_login
from lib.clients import clean, search_customers
from lib.data import fetch_all
from lib.db import get_client
from lib.timeutil import fmt
from lib.ui import naira

st.set_page_config(page_title="Approvals", page_icon="✅", layout="wide")
me = require_login()
sb = get_client()
st.title("Approvals")

if not can_see_money(me):
    st.info("Approvals are available to staff with payment access.")
    st.stop()

can_approve, can_check, can_acc, admin = (
    has_access(me, "approve"), has_access(me, "check"), has_access(me, "accounts"), is_admin(me),
)

SELECT = (
    "*, customers(full_name), company_accounts(account_name, banks(name)), "
    "payment_allocations(amount, plots(plot_no, locations(name)))"
)


def acct_label(a: dict) -> str:
    bank = (a.get("banks") or {}).get("name", "Bank")
    return f"{bank} - {a['account_name']}" if a.get("account_name") else bank


def lands_of(p: dict) -> str:
    names = {
        (((a.get("plots") or {}).get("locations")) or {}).get("name", "-")
        for a in (p.get("payment_allocations") or [])
    }
    return ", ".join(sorted(names)) or "-"


def rpc_error(e) -> str:
    msg = getattr(e, "message", "") if getattr(e, "code", "") == "P0001" else ""
    return msg or "That did not work. Please try again, or ask an Admin if it keeps happening."


def count(query) -> int:
    return query.limit(1).execute().count or 0


try:
    people = sb.table("profiles").select("id, full_name, email").execute().data or []
    statuses = sb.table("payment_statuses").select("code, label").execute().data or []
    remarks = sb.table("remark_options").select("id, label").eq("active", True).execute().data or []
    accounts = sb.table("company_accounts").select("id, account_name, banks(name)").eq("active", True).execute().data or []
    n_approval = count(sb.table("payments").select("id", count="exact").is_("approved_at", "null"))
    n_check = count(sb.table("payments").select("id", count="exact").not_.is_("approved_at", "null").is_("checked_at", "null"))
    n_all = count(sb.table("payments").select("id", count="exact"))
except Exception as e:
    print(f"[approvals load] {e}")
    st.error("Could not load the payments. Please refresh the page.")
    st.stop()

pname = {p["id"]: (p.get("full_name") or p.get("email")) for p in people}
slabel = {s["code"]: s["label"] for s in statuses}
rlabel = {r["id"]: r["label"] for r in remarks}
amap = {a["id"]: a for a in accounts}

c1, c2, c3 = st.columns(3)
c1.metric("Waiting for approval", n_approval)
c2.metric("Approved, waiting for check", n_check)
c3.metric("All payments", n_all)

VIEWS = ["Waiting for approval", "Waiting for check", "All payments"]
view = st.segmented_control("Show", VIEWS, default=VIEWS[0], key="ap_view", label_visibility="collapsed") or VIEWS[0]
find = st.text_input("Find a receipt number or client", key="ap_find", placeholder="Optional")

try:
    q = sb.table("payments").select(SELECT).order("paid_at", desc=True)
    if view == "Waiting for approval":
        q = q.is_("approved_at", "null")
    elif view == "Waiting for check":
        q = q.not_.is_("approved_at", "null").is_("checked_at", "null")
    t = clean(find)
    if len(t) >= 2:
        ids = [c["id"] for c in search_customers(sb, t, limit=50)]
        flt = f"receipt_no.ilike.*{t}*"
        if ids:
            flt += f",customer_id.in.({','.join(ids)})"
        q = q.or_(flt)
    rows = q.limit(100).execute().data or []
except Exception as e:
    print(f"[approvals list] {e}")
    st.error("Could not load this list. Please try again.")
    st.stop()

if not rows:
    st.info("Nothing here right now.")
    st.stop()
st.caption("Showing the latest 100. Use the search box to find others.")

st.dataframe(
    pd.DataFrame(
        [
            {
                "Receipt no.": p["receipt_no"],
                "Date": fmt(p["paid_at"]),
                "Client": (p.get("customers") or {}).get("full_name", "-"),
                "Amount": naira(p["amount"]),
                "Land": lands_of(p),
                "Entered by": pname.get(p["entered_by"], "-"),
                "Approved": "Yes" if p.get("approved_at") else "No",
                "Checked": "Yes" if p.get("checked_at") else "No",
            }
            for p in rows
        ]
    ),
    hide_index=True,
)

by_id = {p["id"]: p for p in rows}
pid = st.selectbox(
    "Open a payment",
    list(by_id.keys()),
    format_func=lambda i: f"{by_id[i]['receipt_no']} · {(by_id[i].get('customers') or {}).get('full_name', '-')} · {naira(by_id[i]['amount'])}",
)
p = by_id[pid]

# ---------- Payment card ----------
st.subheader(f"{p['receipt_no']} · {naira(p['amount'])}")
st.write(
    f"**Payment meant for:** {(p.get('customers') or {}).get('full_name', '-')}  \n"
    f"**Company bank credited:** {acct_label(p.get('company_accounts') or {})}  \n"
    f"**Paid by:** {p['paid_by']} · **Suggested by:** {p.get('suggested_by') or '-'}  \n"
    f"**Date:** {fmt(p['paid_at'])} · **Entered by:** {pname.get(p['entered_by'], '-')}"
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
st.write(
    f"**Status:** {slabel.get(p['status'], p['status'])} · "
    f"**Approved:** {pname.get(p.get('approved_by'), 'not yet')}"
    + (f" ({fmt(p.get('approved_at'))})" if p.get("approved_at") else "")
    + f" · **Checked:** {pname.get(p.get('checked_by'), 'not yet')}"
    + (f" ({fmt(p.get('checked_at'))})" if p.get("checked_at") else "")
    + (f" · **Accounts remark:** {rlabel.get(p['accounts_remark_id'], '-')}" if p.get("accounts_remark_id") else "")
)

# ---------- Approve ----------
own = p["entered_by"] == me["id"]
if p.get("approved_at"):
    st.success("🔒 Approved and locked. Changes need an Admin and a written reason.")
elif not can_approve:
    st.info("You do not have approval access.")
elif own and not admin:
    st.button("Approve payment", disabled=True, key=f"ap_off_{pid}")
    st.error("You entered this payment, so you cannot approve it.")
else:
    if st.button("✅ Approve payment", type="primary", key=f"ap_{pid}"):
        try:
            sb.rpc("approve_payment", {"p_payment_id": pid}).execute()
            log_action("payment_approved", p["receipt_no"])
            st.toast("Approved and locked.")
            st.rerun()
        except Exception as e:
            print(f"[approve] {e}")
            st.error(rpc_error(e))

# ---------- Check ----------
if p.get("approved_at") and not p.get("checked_at") and can_check:
    if st.button("☑️ Mark as checked", key=f"ck_{pid}"):
        try:
            sb.rpc("check_payment", {"p_payment_id": pid}).execute()
            log_action("payment_checked", p["receipt_no"])
            st.toast("Marked as checked.")
            st.rerun()
        except Exception as e:
            print(f"[check] {e}")
            st.error(rpc_error(e))

# ---------- Status ----------
with st.expander("Status"):
    codes = [s["code"] for s in statuses]
    if codes:
        new_status = st.selectbox(
            "Set status", codes, index=codes.index(p["status"]) if p["status"] in codes else 0,
            format_func=lambda c: slabel[c], key=f"st_{pid}",
        )
        note = st.text_input("Note (optional)", key=f"stn_{pid}")
        if st.button("Update status", key=f"stb_{pid}"):
            try:
                sb.rpc("set_payment_status", {"p_payment_id": pid, "p_status": new_status, "p_note": note.strip() or None}).execute()
                log_action("payment_status", f"{p['receipt_no']} -> {new_status}")
                st.toast("Status updated.")
                st.rerun()
            except Exception as e:
                print(f"[status] {e}")
                st.error(rpc_error(e))

# ---------- Accounts remark ----------
if can_acc:
    with st.expander("Accounts remark"):
        if remarks:
            rid = st.selectbox("Remark", [r["id"] for r in remarks], format_func=lambda i: rlabel[i], key=f"rm_{pid}")
            if st.button("Save remark", key=f"rmb_{pid}"):
                try:
                    sb.rpc("add_accounts_remark", {"p_payment_id": pid, "p_remark_id": rid}).execute()
                    log_action("accounts_remark", f"{p['receipt_no']}: {rlabel[rid]}")
                    st.toast("Remark saved.")
                    st.rerun()
                except Exception as e:
                    print(f"[remark] {e}")
                    st.error(rpc_error(e))
        else:
            st.info("No remark options yet. An Admin can add them under Settings.")

# ---------- Audit trail ----------
with st.expander("Audit trail"):
    try:
        audit = sb.table("payment_audit").select("*").eq("payment_id", pid).order("done_at").execute().data or []
        log = sb.table("payment_status_log").select("*").eq("payment_id", pid).order("set_at").execute().data or []
    except Exception as e:
        print(f"[audit] {e}")
        audit, log = [], []
    events = [
        {"When": fmt(a["done_at"]), "Who": pname.get(a["done_by"], "-"), "What": a["action"], "Reason": a.get("reason") or "", "_t": a["done_at"]}
        for a in audit
    ] + [
        {"When": fmt(s["set_at"]), "Who": pname.get(s["set_by"], "-"), "What": f"status: {slabel.get(s['status'], s['status'])}", "Reason": s.get("note") or "", "_t": s["set_at"]}
        for s in log
    ]
    if events:
        events.sort(key=lambda e: e["_t"])
        st.dataframe(pd.DataFrame(events).drop(columns=["_t"]), hide_index=True)
    else:
        st.caption("Nothing recorded yet.")

# ---------- Amend (admin only) ----------
if admin:
    with st.expander("✏️ Amend this payment (Admin only, a reason is required)"):
        try:
            sales = fetch_all(lambda: sb.table("land_plot_ledger").select("*").eq("customer_id", p["customer_id"]))
            mine = {
                r["plot_sale_id"]: float(r["amount"])
                for r in (sb.table("payment_allocations").select("plot_sale_id, amount").eq("payment_id", pid).execute().data or [])
            }
        except Exception as e:
            print(f"[amend load] {e}")
            sales, mine = [], {}
        if not sales or not accounts:
            st.info("Nothing to amend here.")
        else:
            acct_ids = list(amap.keys())
            cur_acct = p["company_account_id"] if p["company_account_id"] in amap else acct_ids[0]
            new_acct = st.selectbox("Company bank credited", acct_ids, index=acct_ids.index(cur_acct),
                                    format_func=lambda i: acct_label(amap[i]), key=f"am_acct_{pid}")
            new_amt = st.number_input("Amount (₦)", min_value=0.0, value=float(p["amount"]), step=1000.0, format="%.2f", key=f"am_amt_{pid}")
            new_by = st.text_input("Paid by", value=p["paid_by"], key=f"am_by_{pid}")
            df = pd.DataFrame(
                {
                    "Land": [r["location"] for r in sales],
                    "Plot": [r["plot_no"] for r in sales],
                    "Room left": [
                        naira(float(r["agreed_price"]) - float(r["paid_approved"]) - float(r["paid_pending"]) + mine.get(r["plot_sale_id"], 0.0))
                        for r in sales
                    ],
                    "Amount (₦)": [mine.get(r["plot_sale_id"], 0.0) for r in sales],
                }
            )
            edited = st.data_editor(
                df, hide_index=True, key=f"am_tbl_{pid}", disabled=["Land", "Plot", "Room left"],
                column_config={"Amount (₦)": st.column_config.NumberColumn("Amount (₦)", min_value=0.0, step=1000.0, format="%.2f")},
            )
            lines = [round(float(v or 0), 2) for v in edited["Amount (₦)"]]
            total = round(sum(lines), 2)
            if total != round(new_amt, 2):
                st.error(f"Allocated {naira(total)} of {naira(new_amt)}. The lines must add up to the amount.")
            reason = st.text_input("Reason for the change (required)", key=f"am_reason_{pid}")
            ok = total == round(new_amt, 2) and total > 0 and bool(reason.strip()) and bool(new_by.strip())
            if st.button("Save amendment", disabled=not ok, key=f"am_go_{pid}"):
                payload = [{"plot_sale_id": sales[i]["plot_sale_id"], "amount": lines[i]} for i in range(len(lines)) if lines[i] > 0]
                try:
                    sb.rpc(
                        "amend_payment",
                        {
                            "p_payment_id": pid, "p_reason": reason.strip(), "p_company_account_id": new_acct,
                            "p_amount": round(new_amt, 2), "p_paid_by": new_by.strip(),
                            "p_customer_id": p["customer_id"], "p_allocations": payload,
                        },
                    ).execute()
                    log_action("payment_amended", f"{p['receipt_no']} | {reason.strip()}")
                    st.toast("Payment amended. The old values are kept in the audit trail.")
                    st.rerun()
                except Exception as e:
                    print(f"[amend] {e}")
                    st.error(rpc_error(e))
