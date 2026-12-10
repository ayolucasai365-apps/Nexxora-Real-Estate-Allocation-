import re

import pandas as pd
import streamlit as st

from lib.auth import can_see_money, is_admin, log_action, require_login
from lib.data import fetch_all
from lib.db import get_client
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
    lands = sb.table("locations").select("id, name, active").order("name").execute().data or []
except Exception as e:
    print(f"[locations load] {e}")
    st.error("Could not load the lands. Please refresh the page.")
    st.stop()

lmap = {l["id"]: l for l in lands}

if not lands:
    st.info("No lands have been added yet." + (" Add the first one below." if admin else " An Admin can add them."))
else:
    lid = st.selectbox(
        "Land", list(lmap.keys()),
        format_func=lambda i: lmap[i]["name"] + ("" if lmap[i].get("active", True) else " (inactive)"),
    )
    try:
        plots = fetch_all(lambda: sb.table("plots").select("id, plot_no").eq("location_id", lid))
        sold = {
            r["plot_id"]: r
            for r in (fetch_all(lambda: sb.table("land_plot_ledger").select("plot_id, owner").eq("location_id", lid)) if money else [])
        }
        prices = {}
        if money and plots:
            for r in fetch_all(lambda: sb.table("plot_prices").select("plot_id, list_price")):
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
    st.caption("Only an Admin can add lands, plots and prices.")
    st.stop()

st.divider()
st.subheader("Admin tools")

with st.expander("➕ Add a land"):
    new_land = st.text_input("Land name", key="new_land")
    if st.button("Add land"):
        name = new_land.strip()
        if len(name) < 2:
            st.error("Please enter the land's name.")
        else:
            try:
                sb.table("locations").insert({"name": name}).execute()
                log_action("land_added", name)
                st.toast("Land added.")
                st.rerun()
            except Exception as e:
                print(f"[add land] {e}")
                st.error("Could not add the land. The name may already exist.")

if lands:
    with st.expander("➕ Add plots to a land, with an optional list price"):
        st.caption(f"Plots are added to the land selected above ({lmap[lid]['name']}). Plot numbers that already exist are skipped.")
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
