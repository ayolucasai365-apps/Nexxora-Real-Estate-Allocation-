"""Shared 'Add new client' widget with the same-name check, used on any page that needs a client."""
import streamlit as st

from lib.auth import log_action


def quick_add_client(sb, prefix: str, pick_key: str):
    """Draws the 'Add new client' expander.

    When a client is chosen ("same person") or created, their id is stored in
    st.session_state[pick_key] and the page reruns. The page should move that id into
    its client picker BEFORE the picker is drawn:
        if pick_key in st.session_state:
            st.session_state["my_picker"] = st.session_state.pop(pick_key)
    """
    k = lambda name: f"{prefix}_{name}"

    def add(name: str, phone: str):
        try:
            res = sb.table("customers").insert({"full_name": name, "phone": phone or None}).execute()
            new_id = res.data[0]["id"]
            log_action("client_added", name)
            st.session_state.pop(k("matches"), None)
            st.session_state.pop(k("different_of"), None)
            st.session_state[pick_key] = new_id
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
                    st.session_state[pick_key] = m["id"]
                    st.session_state.pop(k("matches"), None)
                    st.rerun()
            if st.button("No, different person", key=k("diff")):
                st.session_state[k("different_of")] = {m["full_name"].strip().lower() for m in matches}
                st.session_state.pop(k("matches"), None)
                st.info(
                    "Please add a middle name or initial to the name (for example Adeola H. Bello) "
                    "and their own phone number, then press Check and add client again."
                )
