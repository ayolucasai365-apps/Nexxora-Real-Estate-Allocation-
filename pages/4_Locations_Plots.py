import html
import re

import pandas as pd
import streamlit as st

from lib.auth import can_see_money, is_admin, log_action, require_login
from lib.data import fetch_all
from lib.db import get_client
from lib.folders import safe_color
from lib.ui import naira

st.set_page_config(page_title="Locations and Plots", page_icon="📍", layout="wide")
me = require_login()
sb = get_client()
st.title("Locations and Plots")
admin = is_admin(me)
money = can_see_money(me)


def natural(s):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", str(s))]


try:
    states = sb.table("states").select("id, name, color, active").order("name").execute().data or []
    lands = sb.table("locations").select("id, name, active, state_id").order("name").execute().data or []
except Exception as e:
    print(f"[locations load] {e}")
    st.error("Could not load the lands. Please run the latest SQL update (06_states_and_scale.sql) and refresh.")
    st.stop()

smap = {s["id"]: s for s in states}
lmap = {l["id"]: l for l in lands}


def state_name(sid) -> str:
    return smap[sid]["name"] if sid in smap else "No state yet"


# ---------- States overview (clickable) ----------
def pick_state(value):
    st.session_state["sel_state"] = value


st.subheader("States")
if states:
    has_unassigned = any(l.get("state_id") not in smap for l in lands)

    sel = st.session_state.get("sel_state", "ALL")
    valid = {"ALL"} | set(smap.keys()) | ({"NONE"} if has_unassigned else set())
    if sel not in valid:
        sel = "ALL"
        st.session_state["sel_state"] = "ALL"

    # one entry per button: (key, value, label, colour)
    buttons = [("sbtn_all", "ALL", "All states", "#475569")]
    for i, s in enumerate(states):
        buttons.append(
            (f"sbtn_{i}", s["id"], s["name"] + ("" if s.get("active", True) else " (inactive)"), safe_color(s["color"]))
        )
    if has_unassigned:
        buttons.append(("sbtn_none", "NONE", "No state yet", "#6B7280"))

    css = [
        "<style>",
        '[class*="st-key-state_chips"]{display:flex;flex-direction:row;flex-wrap:wrap;gap:8px;}',
        '[class*="st-key-state_chips"] > div{width:auto !important;flex:0 0 auto;}',
    ]
    for key, value, _label, color in buttons:
        is_sel = value == sel
        css.append(
            f".st-key-{key} button{{background:{color};color:#fff;font-weight:600;border-radius:999px;"
            f"padding:4px 16px;border:2px solid {'#fff' if is_sel else 'transparent'};"
            f"opacity:{1 if (is_sel or sel == 'ALL') else 0.55};}}"
        )
        css.append(f".st-key-{key} button:hover{{color:#fff;filter:brightness(1.12);border-color:#fff;}}")
        css.append(f".st-key-{key} button p{{color:#fff;}}")
    css.append("</style>")
    st.markdown("".join(css), unsafe_allow_html=True)

    with st.container(key="state_chips"):
        for key, value, label, _color in buttons:
            st.button(label, key=key, on_click=pick_state, args=(value,))
    st.caption("Tap a state to see only its lands. Tap All states to see every land.")
else:
    sel = "ALL"
    st.info("No states yet." + (" Add the first one in Admin tools below." if admin else " An Admin can add them."))

# ---------- Lands and plots ----------
st.subheader("Lands and plots")
if sel == "ALL":
    shown_lands = lands
elif sel == "NONE":
    shown_lands = [l for l in lands if l.get("state_id") not in smap]
else:
    shown_lands = [l for l in lands if l.get("state_id") == sel]

lid = None
if not lands:
    st.info("No lands have been added yet." + (" Add the first one below." if admin else " An Admin can add them."))
elif not shown_lands:
    st.info(f"No lands in {state_name(sel) if sel != 'NONE' else 'this group'} yet. Tap All states to see the others.")
else:
    lid = st.selectbox(
        "Land", [l["id"] for l in shown_lands],
        format_func=lambda i: f"{lmap[i]['name']} · {state_name(lmap[i].get('state_id'))}"
        + ("" if lmap[i].get("active", True) else " (inactive)"),
        key=f"land_pick_{sel}",
    )
    try:
        plots = fetch_all(lambda: sb.table("plots").select("id, plot_no").eq("location_id", lid))
        sold = {
            r["plot_id"]: r
            for r in (fetch_all(lambda: sb.table("land_plot_ledger").select("plot_id, owner").eq("location_id", lid)) if money else [])
        }
        prices = {}
        if money and plots:
            for r in fetch_all(
                lambda: sb.table("plot_prices").select("plot_id, list_price, plots!inner(location_id)").eq("plots.location_id", lid)
            ):
                prices[r["plot_id"]] = float(r["list_price"])
    except Exception as e:
        print(f"[plots load] {e}")
        plots, sold, prices = [], {}, {}

    a, b, c = st.columns(3)
    a.metric("Plots", len(plots))
    if money:
        b.metric("Sold", len(sold))
        c.metric("Free", len(plots) - len(sold))

    if plots:
        rows = []
        for p in sorted(plots, key=lambda p: natural(p["plot_no"])):
            row = {"Plot": p["plot_no"]}
            if money:
                row["Status"] = "Sold" if p["id"] in sold else "Free"
                row["Owner"] = sold[p["id"]]["owner"] if p["id"] in sold else "-"
                row["List price"] = naira(prices[p["id"]]) if p["id"] in prices else "-"
            rows.append(row)
        st.dataframe(pd.DataFrame(rows), hide_index=True)
    else:
        st.info("This land has no plots yet.")

if not admin:
    st.caption("Only an Admin can add states, lands, plots and prices.")
    st.stop()

st.divider()
st.subheader("Admin tools")

# ---------- States ----------
with st.expander("➕ Add a state"):
    ns_name = st.text_input("State or branch name (for example Abuja)", key="ns_name")
    ns_color = st.color_picker("Folder colour", value="#1D4ED8", key="ns_color")
    if st.button("Add state"):
        if len(ns_name.strip()) < 2:
            st.error("Please enter the name.")
        else:
            try:
                sb.table("states").insert({"name": ns_name.strip(), "color": ns_color}).execute()
                log_action("state_added", ns_name.strip())
                st.toast("State added.")
                st.rerun()
            except Exception as e:
                print(f"[add state] {e}")
                st.error("Could not add the state. The name may already exist.")

if states:
    with st.expander("🎨 Change a state's name, colour or status"):
        sid = st.selectbox("State", [s["id"] for s in states], format_func=lambda i: smap[i]["name"], key="es_pick")
        cur = smap[sid]
        es_name = st.text_input("Name", value=cur["name"], key=f"es_name_{sid}")
        es_color = st.color_picker("Folder colour", value=safe_color(cur["color"]), key=f"es_color_{sid}")
        es_on = st.toggle("Active", value=cur.get("active", True), key=f"es_on_{sid}")
        if st.button("Save state", key=f"es_save_{sid}"):
            if len(es_name.strip()) < 2:
                st.error("Please enter the name.")
            else:
                try:
                    sb.table("states").update({"name": es_name.strip(), "color": es_color, "active": es_on}).eq("id", sid).execute()
                    log_action("state_changed", f"{cur['name']} -> {es_name.strip()}")
                    st.toast("State saved.")
                    st.rerun()
                except Exception as e:
                    print(f"[edit state] {e}")
                    st.error("Could not save the state.")

if states:
    with st.expander("🗑️ Delete a state entered by mistake"):
        del_id = st.selectbox("State", [s["id"] for s in states], format_func=lambda i: smap[i]["name"], key="ds_pick")
        in_it = [l["name"] for l in lands if l.get("state_id") == del_id]
        if in_it:
            st.warning(
                f"{smap[del_id]['name']} still has {len(in_it)} land(s): {', '.join(in_it[:8])}"
                + ("..." if len(in_it) > 8 else "")
                + ". Move them to another state first, then you can delete it. "
                "If you only want to hide it, use Change a state's name, colour or status and switch off Active."
            )
        else:
            sure = st.checkbox("I understand this deletes the state for good", key=f"ds_sure_{del_id}")
            if st.button("Delete state", disabled=not sure, key=f"ds_go_{del_id}"):
                try:
                    sb.table("states").delete().eq("id", del_id).execute()
                    log_action("state_deleted", smap[del_id]["name"])
                    st.toast("State deleted.")
                    st.rerun()
                except Exception as e:
                    print(f"[delete state] {e}")
                    st.error("Could not delete the state. Make sure no land is still inside it.")

# ---------- Lands ----------
with st.expander("➕ Add a land"):
    new_land = st.text_input("Land name", key="new_land")
    state_ids = [None] + [s["id"] for s in states]
    new_state = st.selectbox(
        "Which state is it in?", state_ids, format_func=lambda i: "No state yet" if i is None else smap[i]["name"], key="new_land_state"
    )
    if st.button("Add land"):
        name = new_land.strip()
        if len(name) < 2:
            st.error("Please enter the land's name.")
        else:
            try:
                sb.table("locations").insert({"name": name, "state_id": new_state}).execute()
                log_action("land_added", name)
                st.toast("Land added.")
                st.rerun()
            except Exception as e:
                print(f"[add land] {e}")
                st.error("Could not add the land. The name may already exist.")

if lands:
    with st.expander("🔀 Move a land to another state"):
        mv_land = st.selectbox("Land", list(lmap.keys()), format_func=lambda i: f"{lmap[i]['name']} · {state_name(lmap[i].get('state_id'))}", key="mv_land")
        mv_state = st.selectbox(
            "Move to", [None] + [s["id"] for s in states],
            format_func=lambda i: "No state yet" if i is None else smap[i]["name"], key="mv_state",
        )
        if st.button("Move land"):
            try:
                sb.table("locations").update({"state_id": mv_state}).eq("id", mv_land).execute()
                log_action("land_moved", f"{lmap[mv_land]['name']} -> {state_name(mv_state)}")
                st.toast("Land moved.")
                st.rerun()
            except Exception as e:
                print(f"[move land] {e}")
                st.error("Could not move the land.")

    if lid is None:
        st.caption("Pick a state that has lands to add plots, set prices or change a land's status.")
    else:
        with st.expander("➕ Add plots to the land selected above, with an optional list price"):
            st.caption(f"Plots are added to {lmap[lid]['name']}. Plot numbers that already exist are skipped.")
            f1, f2, f3 = st.columns(3)
            first = f1.number_input("From plot number", min_value=1, value=1, step=1, key="pl_from")
            last = f2.number_input("To plot number", min_value=1, value=10, step=1, key="pl_to")
            price = f3.number_input("List price (₦), 0 for none", min_value=0.0, step=1000.0, format="%.2f", key="pl_price")
            if st.button("Add plots"):
                if last < first or last - first > 499:
                    st.error("Choose a range of up to 500 plots, with the end not before the start.")
                else:
                    nums = [str(n) for n in range(int(first), int(last) + 1)]
                    try:
                        sb.table("plots").upsert(
                            [{"location_id": lid, "plot_no": n} for n in nums],
                            on_conflict="location_id,plot_no", ignore_duplicates=True,
                        ).execute()
                        if price > 0:
                            ids = sb.table("plots").select("id").eq("location_id", lid).in_("plot_no", nums).execute().data or []
                            sb.table("plot_prices").upsert(
                                [{"plot_id": r["id"], "list_price": price} for r in ids], on_conflict="plot_id"
                            ).execute()
                        log_action("plots_added", f"{lmap[lid]['name']} {nums[0]}-{nums[-1]}")
                        st.toast(f"Plots {nums[0]} to {nums[-1]} are in place.")
                        st.rerun()
                    except Exception as e:
                        print(f"[add plots] {e}")
                        st.error("Could not add the plots. Please try again.")

        with st.expander("💰 Set the list price for a range of plots"):
            g1, g2, g3 = st.columns(3)
            pf = g1.number_input("From plot number", min_value=1, value=1, step=1, key="lp_from")
            pt = g2.number_input("To plot number", min_value=1, value=10, step=1, key="lp_to")
            pp = g3.number_input("List price (₦)", min_value=0.0, step=1000.0, format="%.2f", key="lp_price")
            if st.button("Set list price"):
                if pp <= 0 or pt < pf or pt - pf > 499:
                    st.error("Enter a price above zero and a range of up to 500 plots.")
                else:
                    nums = [str(n) for n in range(int(pf), int(pt) + 1)]
                    try:
                        ids = sb.table("plots").select("id").eq("location_id", lid).in_("plot_no", nums).execute().data or []
                        if not ids:
                            st.error("None of those plot numbers exist in this land yet.")
                        else:
                            sb.table("plot_prices").upsert(
                                [{"plot_id": r["id"], "list_price": pp} for r in ids], on_conflict="plot_id"
                            ).execute()
                            log_action("list_price_set", f"{lmap[lid]['name']} {nums[0]}-{nums[-1]} {naira(pp)}")
                            st.toast(f"List price set for {len(ids)} plot(s).")
                            st.rerun()
                    except Exception as e:
                        print(f"[list price] {e}")
                        st.error("Could not set the price. Please try again.")

        with st.expander("🔁 Make this land active or inactive"):
            is_on = lmap[lid].get("active", True)
            st.write(f"{lmap[lid]['name']} is currently **{'active' if is_on else 'inactive'}**. Inactive lands stay in the records but are hidden from new plot sales.")
            if st.button("Make inactive" if is_on else "Make active"):
                try:
                    sb.table("locations").update({"active": not is_on}).eq("id", lid).execute()
                    log_action("land_active_changed", f"{lmap[lid]['name']} -> {not is_on}")
                    st.rerun()
                except Exception as e:
                    print(f"[land active] {e}")
                    st.error("Could not change this land.")