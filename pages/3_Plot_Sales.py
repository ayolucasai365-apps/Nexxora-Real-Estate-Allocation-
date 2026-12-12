# =====================================================================
# NEW PLOT SALE
# =====================================================================
with tabs[1]:
    n = st.session_state.get("sale_nonce", 0)
    k = lambda name: f"{name}_{n}"

    msg = st.session_state.pop("sale_msg", None)
    if msg:
        st.success(msg)

    def sale_client_picker(key: str):
        """One box: type a name or phone, pick from suggestions, or add a new client."""
        created = st.session_state.get(f"{key}_created")  # (id, name) after a quick add

        q = st.text_input("Client: type a name or phone number", key=f"{key}_q")
        matches = search_customers(sb, q, limit=20) if len(clean(q)) >= 2 else []
        by_id = {c["id"]: c for c in matches}

        def fmt_client(i):
            c = by_id[i]
            ph = c.get("phone")
            return f"{c.get('full_name', '-')} · {ph}" if ph else c.get("full_name", "-")

        picked = None
        if matches:
            picked = st.selectbox(
                f"Suggestions ({len(matches)})",
                [None] + list(by_id.keys()),
                format_func=lambda i: "Choose a client..." if i is None else fmt_client(i),
                key=f"{key}_pick",
            )
        elif len(clean(q)) >= 2:
            st.caption("No client found. Add them below.")

        with st.expander("➕ Not listed? Add a new client", expanded=bool(len(clean(q)) >= 2 and not matches)):
            a, b = st.columns(2)
            first = a.text_input("First name", key=f"{key}_first")
            last = b.text_input("Last name", key=f"{key}_last")
            new_phone = st.text_input(
                "Phone number",
                value=q if q.strip().replace("+", "").isdigit() else "",
                key=f"{key}_phone",
            )
            if st.button("Add and select client", key=f"{key}_add", disabled=not (clean(first) and clean(last))):
                full = f"{clean(first)} {clean(last)}"
                try:
                    res = sb.table("customers").insert({"full_name": full, "phone": clean(new_phone) or None}).execute()
                    st.session_state[f"{key}_created"] = (res.data[0]["id"], full)
                    log_action("customer_created", full)
                    st.rerun()
                except Exception as e:
                    print(f"[quick add client] {e}")
                    st.error("Could not add the client. Please check the details and try again.")

        if picked:
            st.success(f"Selected: {by_id[picked].get('full_name', '-')}")
            return picked, by_id[picked].get("full_name", "-")
        if created:
            st.success(f"Selected: {created[1]} (just added)")
            return created
        return None, None

    client_id, client_name = sale_client_picker(k("sc"))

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

    months = st.number_input(
        "Payment plan: number of months (leave 0 if there is no plan)", min_value=0, max_value=360, step=1, key=k("months")
    )
    monthly = round(agreed / months, 2) if months > 0 and agreed > 0 else 0.0
    if monthly > 0:
        st.success(f"Monthly payment: {naira(monthly)} for {int(months)} months (worked out automatically)")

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