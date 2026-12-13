"""Client search and add helpers. Built to work with thousands of clients: nothing here loads the whole list."""
import hashlib
import re

import streamlit as st

from lib.auth import log_action
from lib.data import fetch_all


def clean(text: str) -> str:
    """Removes characters that would confuse a database search."""
    return re.sub(r"[,()%*\\]", " ", text or "").strip()


def words(text: str) -> list:
    """The separate words someone typed, cleaned, at most five."""
    return [w for w in clean(text).split() if w][:5]


def match_text(query, text: str):
    """Narrows a customers query so EVERY typed word is found in the name or the phone number.
    The words can be in any order, so 'Musa Adeola' finds Adeola Musa, and a few letters are enough."""
    for w in words(text):
        query = query.or_(f"full_name.ilike.*{w}*,phone.ilike.*{w}*")
    return query


def search_customers(sb, text: str, limit: int = 15) -> list:
    if not words(text) or len(clean(text)) < 2:
        return []
    try:
        return match_text(sb.table("customers").select("id, full_name, phone"), text).order("full_name").limit(limit).execute().data or []
    except Exception as e:
        print(f"[client search] {e}")
        return []


SMALL_LIST = 20000  # up to this many clients everyone is in ONE dropdown you can type into
SHOWN_FIRST = 30    # beyond that, a search box narrows the dropdown (it starts with the first 30 A to Z)


@st.cache_data(ttl=60, show_spinner=False)
def _client_list(_sb):
    """Every client as (id, full_name, phone), A to Z. Kept for 60 seconds so the dropdown opens fast."""
    rows = fetch_all(lambda: _sb.table("customers").select("id, full_name, phone").order("full_name"))
    return [(r["id"], r["full_name"], r.get("phone") or "") for r in rows]


def client_picker(sb, key: str, label: str = "Client"):
    """ONE control to pick a client. Returns (client_id, full_name), or (None, None).

    Tap the box and either type, or scroll the list. Typing narrows the list as you go, and it looks
    at the whole line (first name, second name and phone number), so any of them finds the client.
    With more than 20,000 clients a search box appears above, because the list would be too long.

    Pair it with quick_add_client(sb, f"{key}_qa", f"_force_{key}") so a client who is added, or
    confirmed as 'same person', is selected automatically.
    """
    chosen_key, ver_key = f"{key}_chosen", f"{key}_ver"
    names = st.session_state.setdefault(f"{key}_names", {})

    forced = st.session_state.pop(f"_force_{key}", None)
    if forced:
        cid, nm, ph = forced
        names[cid] = (nm, ph or "")
        st.session_state[chosen_key] = cid
        st.session_state[ver_key] = st.session_state.get(ver_key, 0) + 1   # redraws the dropdown on the new client
        st.session_state[f"{key}_q"] = ""
    ver = st.session_state.get(ver_key, 0)

    try:
        total = sb.table("customers").select("id", count="exact").limit(1).execute().count or 0
    except Exception as e:
        print(f"[client count] {e}")
        total = 0

    q = ""
    help_text = None
    if total <= SMALL_LIST:
        try:
            rows = [{"id": a, "full_name": b, "phone": c} for a, b, c in _client_list(sb)]
        except Exception as e:
            print(f"[client list] {e}")
            rows = []
        help_text = "Type part of the first name, second name or phone number, or scroll the list and tap a name."
    else:
        q = st.text_input("Search for the client by name or phone number", key=f"{key}_q", placeholder="Start typing to narrow the list")
        rows = search_customers(sb, q, limit=30)
        if not rows:
            try:
                rows = sb.table("customers").select("id, full_name, phone").order("full_name").limit(SHOWN_FIRST).execute().data or []
            except Exception as e:
                print(f"[client first] {e}")
                rows = []

    for m in rows:
        names[m["id"]] = (m["full_name"], m.get("phone") or "")

    cur = st.session_state.get(chosen_key)
    ids = [m["id"] for m in rows]
    if cur and cur not in ids:
        ids.insert(0, cur)

    def show(i):
        nm, ph = names.get(i, ("Client", ""))
        return f"{nm} · {ph}" if ph else nm

    choice = st.selectbox(
        label, ids, index=ids.index(cur) if cur in ids else None, format_func=show,
        placeholder="Type a name, or pick from the list", help=help_text,
        key=f"{key}_one_{ver}_{hashlib.md5(q.encode()).hexdigest()[:6] if q else 0}",
    )
    st.session_state[chosen_key] = choice
    if total > SMALL_LIST:
        if len(clean(q)) >= 2 and not [m for m in rows if clean(q).lower() in (m["full_name"] + " " + (m.get("phone") or "")).lower()]:
            st.caption("No client found with that name. Use Add new client below.")
        elif not clean(q):
            st.caption(f"Showing the first {SHOWN_FIRST} clients A to Z. Type in the search box to find others.")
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
            _client_list.clear()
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
