import io
import re

import pandas as pd
import streamlit as st

from lib.auth import can_see_money, has_access, is_admin, log_action, require_login
from lib.clients import clean, search_customers
from lib.db import get_client
from lib.timeutil import fmt
from lib.ui import naira

st.set_page_config(page_title="Plot Sales", page_icon="🏷️", layout="wide")
me = require_login()
sb = get_client()

st.title("Plot Sales")
if not can_see_money(me):
    st.info("Plot sales are available to staff with payment access.")
    st.stop()


def natural(s: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", str(s))]


def to_excel(df: pd.DataFrame) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        df.to_excel(xw, index=False, sheet_name="Plot sales")
    return buf.getvalue()


try:
    lands = sb.table("locations").select("id, name, active").order("name").execute().data or []
except Exception as e:
    print(f"[plot sales load] {e}")
    st.error("Could not load plot sales. Please refresh the page.")
    st.stop()

lmap = {l["id"]: l["name"] for l in lands}
land_id_by_name = {l["name"]: l["id"] for l in lands}
can_enter = has_access(me, "enter")


def land_of(s):
    return ((s.get("plots") or {}).get("locations") or {}).get("name", "-")


def plot_of(s):
    return (s.get("plots") or {}).get("plot_no", "-")


def label_of(s):
    return f"{(s.get('customers') or {}).get('full_name', '-')} · {land_of(s)} plot {plot_of(s)}"


def plan_of(s) -> str:
    months = int(s.get("plan_months") or 0)
    if months > 0:
        return f"{months} months · {naira(float(s['agreed_price']) / months)} a month"
    return "-"


tab_names = ["Sales"] + (["New plot sale"] if can_enter else [])
tabs = st.tabs(tab_names)

# =====================================================================
# SALES LIST
# =====================================================================
with tabs[0]:
    c1, c2, c3 = st.columns([2, 1, 1])
    find = c1.text_input("Search by client name or phone", key="ps_find")
    f_land = c2.selectbox("Land", ["All"] + sorted(lmap.values()), key="ps_land")
    f_state = c3.selectbox("Show", ["All", "Active", "Fully paid", "Cancelled"], key="ps_state")

    client_ids = None
    if len(clean(find)) >= 2:
        client_ids = [c["id"] for c in search_customers(sb, find, limit=50)]

    sales, bal = [], {}
    try:
        if client_ids is None or client_ids:
            q = (
                sb.table("plot_sales")
                .select("*, customers(full_name), plots!inner(plot_no, location_id, locations(name))")
                .order("created_at", desc=True)
            )
            if client_ids is not None:
                q = q.in_("customer_id", client_ids)
            if f_land != "All":
                q = q.eq("plots.location_id", land_id_by_name[f_land])
            if f_state == "Cancelled":
                q = q.eq("status", "cancelled")
            sales = q.limit(100).execute().data or []
        if sales:
            bal = {
                r["plot_sale_id"]: r
                for r in (sb.table("plot_sale_balances").select("*").in_("plot_sale_id", [s["id"] for s in sales]).execute().data or [])
            }
    except Exception as e:
        print(f"[plot sales list] {e}")
        st.error("Could not load the sales. Please try again.")


    def state_of(s) -> str:
        b = bal.get(s["id"], {})
        if s["status"] == "cancelled":
            return "Cancelled"
        if float(b.get("paid_approved", 0)) > 0 and float(b.get("balance", 1)) <= 0:
            return "Fully paid"
        return "Active"


    rows = [s for s in sales if f_state == "All" or state_of(s) == f_state]
    live = [s for s in rows if s["status"] != "cancelled"]
    value = sum(float(s["agreed_price"]) for s in live)
    received = sum(float(bal.get(s["id"], {}).get("paid_approved", 0)) for s in live)
    m1, m2, m3 = st.columns(3)
    m1.metric("Agreed value (listed below)", naira(value))
    m2.metric("Received (approved)", naira(received))
    m3.metric("Outstanding", naira(value - received))
    st.caption("Showing the latest 100 sales that match. Search by client, or pick a land, to find others.")

    if rows:
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Client": (s.get("customers") or {}).get("full_name", "-"),
                        "Land": land_of(s),
                        "Plot": plot_of(s),
                        "List price": naira(s["list_price"]) if s.get("list_price") else "-",
                        "Agreed price": naira(s["agreed_price"]),
                        "Discount": naira(s["discount"]) if float(s.get("discount") or 0) > 0 else "-",
                        "Payment plan": plan_of(s),
                        "Paid (approved)": naira(bal.get(s["id"], {}).get("paid_approved", 0)),
                        "Pending": naira(bal.get(s["id"], {}).get("paid_pending", 0)),
                        "Balance": naira(bal.get(s["id"], {}).get("balance", s["agreed_price"])),
                        "Status": state_of(s),
                        "Recorded": fmt(s["created_at"]),
                    }
                    for s in rows
                ]
            ),
            hide_index=True,
        )
        export = pd.DataFrame(
            [
                {
                    "Client": (s.get("customers") or {}).get("full_name", ""),
                    "Land": land_of(s),
                    "Plot": plot_of(s),
                    "List price (₦)": float(s["list_price"]) if s.get("list_price") else None,
                    "Agreed price (₦)": float(s["agreed_price"]),
                    "Discount (₦)": float(s.get("discount") or 0),
                    "Discount note": s.get("discount_note") or "",
                    "Plan (months)": int(s.get("plan_months") or 0) or None,
                    "Monthly payment (₦)": round(float(s["agreed_price"]) / int(s["plan_months"]), 2) if s.get("plan_months") else None,
                    "Paid, approved (₦)": float(bal.get(s["id"], {}).get("paid_approved", 0)),
                    "Balance (₦)": float(bal.get(s["id"], {}).get("balance", s["agreed_price"])),
                    "Status": state_of(s),
                }
                for s in rows
            ]
        )
        d1, d2 = st.columns(2)
        d1.download_button(
            "⬇️ Excel", to_excel(export), file_name="plot-sales.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            on_click=log_action, args=("plot_sales_exported", "excel"),
        )
        d2.download_button(
            "⬇️ CSV", export.to_csv(index=False).encode("utf-8-sig"), file_name="plot-sales.csv",
            mime="text/csv", on_click=log_action, args=("plot_sales_exported", "csv"),
        )
    else:
        st.info("No plot sales to show.")

    if can_enter:
        with st.expander("✏️ Change a plot's agreed price"):
            changeable = [s for s in rows if s["status"] != "cancelled"]
            if not changeable:
                st.info("Search for the client above, then pick their sale here.")
            else:
                by_id = {s["id"]: s for s in changeable}
                sid = st.selectbox("Plot sale", list(by_id.keys()), format_func=lambda i: label_of(by_id[i]), key="cp_pick")
                s = by_id[sid]
                b = bal.get(sid, {})
                paid_ok = float(b.get("paid_approved", 0))
                paid_all = paid_ok + float(b.get("paid_pending", 0))
                locked = paid_ok > 0
                st.caption(
                    f"Current agreed price {naira(s['agreed_price'])} · paid {naira(paid_ok)} (approved), "
                    f"{naira(b.get('paid_pending', 0))} pending. The monthly payment follows the price automatically."
                )
                new_price = st.number_input(
                    "New agreed price (₦)", min_value=0.0, value=float(s["agreed_price"]), step=1000.0,
                    format="%.2f", key=f"cp_price_{sid}",
                )
                if locked and not is_admin(me):
                    st.info("This sale has approved payments, so its price is locked. Ask an Admin to change it.")
                else:
                    reason = st.text_input(
                        "Reason for the change" + (" (required)" if locked else " (optional)"), key=f"cp_reason_{sid}"
                    )
                    if st.button("Update price", key=f"cp_go_{sid}"):
                        if new_price <= 0:
                            st.error("Enter a price above zero.")
                        elif new_price < paid_all:
                            st.error(f"The price can't be below the {naira(paid_all)} already paid or pending.")
                        elif locked and not reason.strip():
                            st.error("A reason is required once payments are approved.")
                        else:
                            try:
                                if locked:
                                    sb.rpc(
                                        "change_agreed_price",
                                        {"p_plot_sale_id": sid, "p_new_price": new_price, "p_reason": reason.strip()},
                                    ).execute()
                                else:
                                    sb.table("plot_sales").update({"agreed_price": new_price}).eq("id", sid).execute()
                                    log_action(
                                        "price_change",
                                        f"{sid}: {s['agreed_price']} -> {new_price} | {reason.strip() or 'no reason given'}",
                                    )
                                st.toast("Price updated.")
                                st.rerun()
                            except Exception as e:
                                print(f"[price change] {e}")
                                msg = getattr(e, "message", "") if getattr(e, "code", "") == "P0001" else ""
                                st.error(msg or "Could not update the price.")

        with st.expander("🗑️ Cancel a sale that has no payments"):
            empty = [
                s for s in rows
                if s["status"] != "cancelled"
                and float(bal.get(s["id"], {}).get("paid_approved", 0)) + float(bal.get(s["id"], {}).get("paid_pending", 0)) == 0
            ]
            if not empty:
                st.info("None of the sales listed above can be cancelled. Search for the client first.")
            else:
                by_id = {s["id"]: s for s in empty}
                cid = st.selectbox("Plot sale", list(by_id.keys()), format_func=lambda i: label_of(by_id[i]), key="cx_pick")
                sure = st.checkbox("I understand this frees the plot for another client", key="cx_sure")
                if st.button("Cancel this sale", disabled=not sure, key="cx_go"):
                    try:
                        sb.table("plot_sales").update({"status": "cancelled"}).eq("id", cid).execute()
                        log_action("plot_sale_cancelled", label_of(by_id[cid]))
                        st.toast("Sale cancelled. The plot is free again.")
                        st.rerun()
                    except Exception as e:
                        print(f"[cancel sale] {e}")
                        st.error("Could not cancel the sale.")

if not can_enter:
    st.stop()

# =====================================================================
# NEW PLOT SALE
# =====================================================================
with tabs[1]:
    n = st.session_state.get("sale_nonce", 0)
    k = lambda name: f"{name}_{n}"

    msg = st.session_state.pop("sale_msg", None)
    if msg:
        st.success(msg)

    # ---------------- Client: ONE searchable dropdown ----------------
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
        "Client: click and type a name or phone number",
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

    # ---------------- Land and plot ----------------
    active_lands = [l for l in lands if l.get("active", True)]
    if not active_lands:
        st.warning("No lands are set up yet. Ask an Admin to add them under Locations and Plots.")
        st.stop()

    amap = {l["id"]: l["name"] for l in active_lands}
    land_id = st.selectbox("Land", list(amap.keys()), format_func=lambda i: amap[i], key=k("land"))
    try:
        plots_here = sb.table("plots").select("id, plot_no").eq("location_id", land_id).execute().data or []
        taken = {
            r["plot_id"]
            for r in (
                sb.table("plot_sales")
                .select("plot_id, plots!inner(location_id)")
                .eq("plots.location_id", land_id)
                .in_("status", ["active", "completed"])
                .execute()
                .data
                or []
            )
        }
    except Exception as e:
        print(f"[free plots] {e}")
        plots_here, taken = [], set()
    free = sorted([p for p in plots_here if p["id"] not in taken], key=lambda p: natural(p["plot_no"]))

    if not free:
        st.info("Every plot in this land already has a sale, or no plots have been added yet.")
        plot_id, pmap = None, {}
    else:
        pmap = {p["id"]: p["plot_no"] for p in free}
        plot_id = st.selectbox(
            f"Plot ({len(free)} available)", list(pmap.keys()), format_func=lambda i: f"Plot {pmap[i]}", key=k("plot")
        )

    # ---------------- Prices ----------------
    list_default = 0.0
    if plot_id:
        try:
            lp = sb.table("plot_prices").select("list_price").eq("plot_id", plot_id).execute().data or []
            list_default = float(lp[0]["list_price"]) if lp else 0.0
        except Exception:
            list_default = 0.0

    list_price = st.number_input(
        "List price (₦), leave 0 if there is no standard price", min_value=0.0, value=list_default,
        step=1000.0, format="%.2f", key=k(f"list_{plot_id}"),
    )
    agreed = st.number_input(
        "Agreed price for this client (₦)", min_value=0.0, value=list_default, step=1000.0,
        format="%.2f", key=k(f"agreed_{plot_id}"),
    )
    if list_price > 0 and agreed > 0:
        diff = list_price - agreed
        if diff > 0:
            st.caption(f"Discount: {naira(diff)} ({diff / list_price:.0%} off the list price)")
        elif diff < 0:
            st.caption("The agreed price is above the list price.")
        else:
            st.caption("No discount.")
    note = st.text_input("Reason for any discount (optional)", key=k("note"))

    # ---------------- Payment plan ----------------
    months = st.number_input(
        "Payment plan: number of months (leave 0 if there is no plan)", min_value=0, max_value=360, step=1, key=k("months")
    )
    monthly = round(agreed / months, 2) if months > 0 and agreed > 0 else 0.0
    if monthly > 0:
        st.success(f"Monthly payment: {naira(monthly)} for {int(months)} months (worked out automatically)")

    # ---------------- Save ----------------
    ready = client_id is not None and plot_id is not None and agreed > 0
    if st.button("Save plot sale", type="primary", disabled=not ready, key=k("save")):
        try:
            sb.table("plot_sales").insert(
                {
                    "customer_id": client_id,
                    "plot_id": plot_id,
                    "list_price": list_price or None,
                    "agreed_price": agreed,
                    "discount_note": note.strip() or None,
                    "plan_months": int(months) or None,
                    "instalment_amount": monthly or None,
                }
            ).execute()
            log_action("plot_sale_created", f"{client_name} · {amap[land_id]} plot {pmap[plot_id]} · {naira(agreed)}")
            st.session_state["sale_msg"] = (
                f"Saved: {client_name} · {amap[land_id]} plot {pmap[plot_id]} at {naira(agreed)}"
                + (f", {naira(monthly)} a month for {int(months)} months" if monthly else "")
                + ". You can add another plot for the same client."
            )
            st.session_state["sale_nonce"] = n + 1
            st.rerun()
        except Exception as e:
            if "23505" in str(e) or "duplicate" in str(e).lower():
                st.error("This plot already has a live sale. Pick another plot, or cancel the earlier sale first.")
            else:
                print(f"[plot sale] {e}")
                st.error("Could not save the plot sale. Please check the details and try again.")