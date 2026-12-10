import pandas as pd
import streamlit as st

from lib.auth import is_admin, log_action, require_login
from lib.db import get_client

st.set_page_config(page_title="Settings", page_icon="⚙️", layout="wide")
me = require_login()
sb = get_client()
st.title("Settings")

if not is_admin(me):
    st.info("Only an Admin can change settings.")
    st.stop()

try:
    banks = sb.table("banks").select("id, name").eq("active", True).order("name").execute().data or []
    accts = sb.table("company_accounts").select("id, account_name, active, banks(name)").order("id").execute().data or []
    remarks = sb.table("remark_options").select("id, label, active").order("id").execute().data or []
    statuses = sb.table("payment_statuses").select("code, label").order("code").execute().data or []
    branches = sb.table("branches").select("id, name").order("name").execute().data or []
except Exception as e:
    print(f"[settings load] {e}")
    st.error("Could not load the settings. Please refresh the page.")
    st.stop()

bank_name = {b["id"]: b["name"] for b in banks}
t1, t2, t3, t4 = st.tabs(["Company bank accounts", "Accounts remarks", "Payment statuses", "Branches"])


def save(action, detail, fn, ok="Saved."):
    try:
        fn()
        log_action(action, detail)
        st.toast(ok)
        st.rerun()
    except st.errors.StreamlitAPIException:
        raise
    except Exception as e:
        print(f"[settings {action}] {e}")
        st.error("Could not save. The entry may already exist.")


# ---------- Company bank accounts ----------
with t1:
    st.caption("These are the company accounts shown in the 'Company bank credited' list on every payment.")
    if accts:
        st.dataframe(
            pd.DataFrame(
                [{"Bank": (a.get("banks") or {}).get("name", "-"), "Account label": a.get("account_name") or "-",
                  "Active": "Yes" if a.get("active") else "No"} for a in accts]
            ),
            hide_index=True,
        )
    with st.expander("➕ Add a company account"):
        bid = st.selectbox("Bank", [b["id"] for b in banks], format_func=lambda i: bank_name[i], key="st_bank")
        label = st.text_input("Account label (for example Main collections)", key="st_label")
        if st.button("Add account"):
            save("company_account_added", f"{bank_name[bid]} {label}",
                 lambda: sb.table("company_accounts").insert({"bank_id": bid, "account_name": label.strip() or None}).execute(),
                 "Account added.")
    if accts:
        with st.expander("🔁 Switch an account on or off"):
            by = {a["id"]: a for a in accts}
            aid = st.selectbox("Account", list(by.keys()), format_func=lambda i: f"{(by[i].get('banks') or {}).get('name', '-')} - {by[i].get('account_name') or ''}", key="st_acct")
            on = by[aid].get("active", True)
            if st.button("Switch off" if on else "Switch on", key="st_acct_btn"):
                save("company_account_active", f"{aid} -> {not on}",
                     lambda: sb.table("company_accounts").update({"active": not on}).eq("id", aid).execute())

# ---------- Remarks ----------
with t2:
    st.caption("Options the accounts department picks from when adding a remark.")
    if remarks:
        st.dataframe(pd.DataFrame([{"Remark": r["label"], "Active": "Yes" if r["active"] else "No"} for r in remarks]), hide_index=True)
    with st.expander("➕ Add a remark"):
        rl = st.text_input("Remark", key="st_remark")
        if st.button("Add remark"):
            if len(rl.strip()) < 2:
                st.error("Please type the remark.")
            else:
                save("remark_added", rl.strip(), lambda: sb.table("remark_options").insert({"label": rl.strip()}).execute(), "Remark added.")
    if remarks:
        with st.expander("🔁 Switch a remark on or off"):
            by = {r["id"]: r for r in remarks}
            rid = st.selectbox("Remark", list(by.keys()), format_func=lambda i: by[i]["label"], key="st_rem_pick")
            on = by[rid]["active"]
            if st.button("Switch off" if on else "Switch on", key="st_rem_btn"):
                save("remark_active", f"{by[rid]['label']} -> {not on}",
                     lambda: sb.table("remark_options").update({"active": not on}).eq("id", rid).execute())

# ---------- Statuses ----------
with t3:
    st.caption("The statuses staff can set on a payment. 'outstanding' is the starting status and should stay.")
    st.dataframe(pd.DataFrame([{"Code": s["code"], "Shown as": s["label"]} for s in statuses]), hide_index=True)
    with st.expander("➕ Add a status"):
        code = st.text_input("Code (lowercase letters and underscores, for example part_paid)", key="st_code")
        lab = st.text_input("Shown as (for example Part paid)", key="st_slabel")
        if st.button("Add status"):
            clean = code.strip().lower().replace(" ", "_")
            if not clean.replace("_", "").isalpha() or len(lab.strip()) < 2:
                st.error("Use letters and underscores only for the code, and give it a name.")
            else:
                save("status_added", clean, lambda: sb.table("payment_statuses").insert({"code": clean, "label": lab.strip()}).execute(), "Status added.")

# ---------- Branches ----------
with t4:
    st.dataframe(pd.DataFrame([{"Branch": b["name"]} for b in branches]), hide_index=True)
    with st.expander("➕ Add a branch"):
        bn = st.text_input("Branch name", key="st_branch")
        if st.button("Add branch"):
            if len(bn.strip()) < 2:
                st.error("Please type the branch name.")
            else:
                save("branch_added", bn.strip(), lambda: sb.table("branches").insert({"name": bn.strip()}).execute(), "Branch added.")
