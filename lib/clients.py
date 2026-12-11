"""Client search and add helpers. Built to work with thousands of clients: nothing here loads the whole list."""
import re

import streamlit as st

from lib.auth import log_action


def clean(text: str) -> str:
    """Removes characters that would confuse a database search."""
    return re.sub(r"[,()%*\\]", " ", text or "").strip()


def search_customers(sb, text: str, limit: int = 15) -> list:
    t = clean(text)
    if len(t) < 2:
        return []
    try:
        return (
            sb.table("customers")
            .select("id, full_name, phone")
            .or_(f"full_name.ilike.*{t}*,phone.ilike.*{t}*")
            .order("full_name")
            .limit(limit)
            .execute()
            .data
            or []
        )
    except Exception as e:
        print(f"[client search] {e}")
        return []


def client_picker(sb, key: str, label: str = "Client"):
    """Search-as-you-type client picker. Returns (client_id, full_name), or (None, None).

    Pair it with quick_add_client(sb, f"{key}_qa", f"_force_{key}") so a client who is
    added, or confirmed as 'same person', is selected automatically.
    """
    chosen_key = f"{key}_chosen"
    names = st.session_state.setdefault(f"{key}_names", {})

    forced = st.session_state.pop(f"_force_{key}", None)
    if forced:
        cid, nm, ph = forced
        names[cid] = (nm, ph or "")
        st.session_state[chosen_key] = cid
        st.session_state[f"{key}_q"] = ""

    q = st.text_input(f"{label}: type a name or phone number to search", key=f"{key}_q", placeholder="For example: Adeola")
    matches = search_customers(sb, q)
    for m in matches:
        names[m["id"]] = (m["full_name"], m.get("phone") or "")

    cur = st.session_state.get(chosen_key)
    ids = [m["id"] for m in matches]
    if cur and cur not in ids:
        ids.insert(0, cur)
    options = [None] + ids

    def show(i):
        if i is None:
            return "Select client"
        nm, ph = names.get(i, ("Client", ""))
        return f"{nm} · {ph}" if ph else nm

    choice = st.selectbox(label, options, index=options.index(cur) if cur in options else 0, format_func=show)
    st.session_state[chosen_key] = choice
    if len(clean(q)) >= 2 and not matches:
        st.caption("No client found with that name. Use Add new client below.")
    return choice, (names.get(choice, ("", ""))[0] if choice else None)


def quick_add_client(sb, prefix: str, pick_key: str):
    """Draws the 'Add new client' expander with the same-name check.

    When a client is created, or confirmed as 'same person', st.session_state[pick_key] is set to
    (id, full_name, phone) and the page reruns.
    """
    k = lambda name: f"{prefix}_{name}"

    def add(name: str, phone: str):
        try:
            res = sb.table("customers").insert({"full_name": name, "phone": phone or None}).execute()
            new_id = res.data[0]["id"]
            log_action("client_added", name)
            st.session_state.pop(k("matches"), None)
            st.session_state.pop(k("different_of"), None)
            st.session_state[pick_key] = (new_id, name, phone or "")
            st.rerun()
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
        name_in = st.text_input("Client's full name", key=k("name"))
        phone_in = st.text_input("Phone number", key=k("phone"))
        if st.button("Check and add client", key=k("go")):
            name = name_in.strip()
            if len(name) < 3:
                st.error("Please enter the client's full name.")
            else:
                different = st.session_state.get(k("different_of"), set())
                if different and name.lower() not in different:
                    add(name, phone_in.strip())
                else:
                    try:
                        found = (
                            sb.rpc("find_similar_customers", {"p_name": name, "p_phone": phone_in.strip() or None})
                            .execute()
                            .data
                            or []
                        )
                    except Exception as e:
                        print(f"[similar] {e}")
                        found = []
                    if found:
                        st.session_state[k("matches")] = found
                    else:
                        add(name, phone_in.strip())

        matches = st.session_state.get(k("matches"))
        if matches:
            st.warning("Possible match found. Is this the same person?")
            for m in matches:
                st.write(f"**{m['full_name']}** · {m.get('phone') or 'no phone'} · {m['live_plots']} plot(s)")
                if st.button("Yes, same person: use this client", key=k(f"use_{m['id']}")):
                    st.session_state[pick_key] = (m["id"], m["full_name"], m.get("phone") or "")
                    st.session_state.pop(k("matches"), None)
                    st.rerun()
            if st.button("No, different person", key=k("diff")):
                st.session_state[k("different_of")] = {m["full_name"].strip().lower() for m in matches}
                st.session_state.pop(k("matches"), None)
                st.info(
                    "Please add a middle name or initial to the name (for example Adeola H. Bello) "
                    "and their own phone number, then press Check and add client again."
                )
