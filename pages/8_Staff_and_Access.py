import pandas as pd
import streamlit as st

from lib.auth import ACCESS_LABELS, access_summary, get_branches, is_admin, log_action, require_login
from lib.db import get_client

st.set_page_config(page_title="Staff and Access", page_icon="🛡️", layout="wide")
me = require_login()
sb = get_client()
st.title("Staff and Access")

if not is_admin(me):
    st.info("Only an Admin can manage staff and access.")
    st.stop()

try:
    people = sb.table("profiles").select("*, branches(name)").order("full_name").execute().data or []
    branches = get_branches()
except Exception as e:
    print(f"[staff load] {e}")
    st.error("Could not load the staff list. Please refresh the page.")
    st.stop()

if not people:
    st.info("No staff profiles yet. They appear here once Nexxora creates their logins.")
    st.stop()

pmap = {p["id"]: p for p in people}
bname = {b["id"]: b["name"] for b in branches}
active_admins = [p for p in people if p.get("role") == "admin" and p.get("is_active")]

st.dataframe(
    pd.DataFrame(
        [
            {
                "Name": p.get("full_name") or "-",
                "Email": p.get("email") or "-",
                "Access": access_summary(p),
                "Status": "Active" if p.get("is_active") else "Inactive",
                "Branch": (p.get("branches") or {}).get("name", "All branches" if p.get("role") == "admin" else "-"),
            }
            for p in people
        ]
    ),
    hide_index=True,
)

st.subheader("Manage access")
pid = st.selectbox(
    "Choose a person", list(pmap.keys()),
    format_func=lambda i: f"{pmap[i].get('full_name') or pmap[i].get('email')} ({pmap[i].get('email')})"
    + ("  ← you" if i == me["id"] else ""),
)
p = pmap[pid]
is_me = pid == me["id"]

name = st.text_input("Full name", value=p.get("full_name") or "", key=f"sa_name_{pid}")

if is_me:
    # Your own account has no switches, so nobody can lock themselves out by mistake.
    st.success("This is your own account. You are an Admin with full access, and it cannot be switched off from here.")
    st.markdown(
        "**What you can do**\n"
        "- Enter payments and approve them yourself\n"
        "- Check payments, add accounts remarks and set statuses\n"
        "- Change a locked payment, with a written reason\n"
        "- Manage staff, states, lands, plots, banks and settings"
    )
    if st.button("Save my name", key=f"sa_savename_{pid}"):
        if len(name.strip()) < 2:
            st.error("Please enter a name.")
        else:
            try:
                sb.table("profiles").update({"full_name": name.strip()}).eq("id", pid).execute()
                st.session_state["profile"] = (
                    sb.table("profiles").select("*, branches(name)").eq("id", me["id"]).single().execute().data
                )
                log_action("name_changed", p.get("email") or "")
                st.toast("Name saved.")
                st.rerun()
            except Exception as e:
                print(f"[name save] {e}")
                st.error("Could not save the name.")
else:
    active = st.toggle("Active (can sign in)", value=bool(p.get("is_active")), key=f"sa_active_{pid}")
    make_admin = st.toggle(
        "Admin / owner (full control: can enter and approve their own payments, change locked payments, manage staff)",
        value=p.get("role") == "admin", key=f"sa_admin_{pid}",
    )
    st.markdown("**What can this person do?**")
    chosen = [
        code
        for code, label in ACCESS_LABELS.items()
        if st.toggle(label, value=code in (p.get("access") or []), key=f"sa_{code}_{pid}", disabled=make_admin)
    ]
    if make_admin:
        st.caption("An Admin can do everything, so the individual switches are not needed. For a second person who should approve but not enter payments, leave Admin off and switch on only Approve payments.")

    branch_ids = [None] + list(bname.keys())
    cur_branch = p.get("branch_id") if p.get("branch_id") in bname else None
    branch = st.selectbox(
        "Branch", branch_ids, index=branch_ids.index(cur_branch),
        format_func=lambda i: "No branch / all" if i is None else bname[i], key=f"sa_branch_{pid}",
    )

    if st.button("Save access", type="primary", key=f"sa_save_{pid}"):
        was_active_admin = p.get("role") == "admin" and p.get("is_active")
        loses_admin = was_active_admin and (not make_admin or not active)
        if len(name.strip()) < 2:
            st.error("Please enter a name.")
        elif loses_admin and len(active_admins) <= 1:
            st.error("This is the only active Admin, so they cannot be switched off or changed. Make someone else an Admin first.")
        else:
            try:
                sb.table("profiles").update(
                    {
                        "full_name": name.strip(),
                        "role": "admin" if make_admin else "staff",
                        "access": [] if make_admin else chosen,
                        "is_active": active,
                        "branch_id": branch,
                    }
                ).eq("id", pid).execute()
                log_action("access_changed", f"{p.get('email')}: admin={make_admin} access={chosen} active={active}")
                st.toast("Access saved.")
                st.rerun()
            except Exception as e:
                print(f"[access save] {e}")
                st.error("Could not save the changes. Please try again.")

with st.expander("What each access level allows"):
    ticks = {
        "Enter payments": ["See payments", "Enter payment", "Set status"],
        "Approve payments": ["See payments", "Approve payment", "Set status"],
        "Check payments": ["See payments", "Check payment", "Set status"],
        "Add accounts remarks": ["See payments", "Set status", "Add accounts remark"],
        "Admin": ["See payments", "Enter payment", "Approve payment", "Set status", "Check payment", "Add accounts remark", "Change locked payment", "Manage staff and settings"],
    }
    cols = ["See payments", "Enter payment", "Approve payment", "Set status", "Check payment", "Add accounts remark", "Change locked payment", "Manage staff and settings"]
    st.dataframe(
        pd.DataFrame([{"Access": k, **{c: ("✔" if c in v else "-") for c in cols}} for k, v in ticks.items()]),
        hide_index=True,
    )
    st.caption("Everyone except an Admin is stopped from approving a payment they entered themselves. General staff (no access switched on) cannot see payments or prices.")

with st.expander("➕ Add or remove a login"):
    st.write(
        "For security, new logins are created by Nexxora, not inside the app. Contact Nexxora with the person's name and email. "
        "As soon as their login exists, they appear in the list above and you can switch on their access here. "
        "Passwords are also reset through Nexxora."
    )
