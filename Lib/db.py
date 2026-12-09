import streamlit as st
from supabase import create_client, Client


def get_client() -> Client:
    """One Supabase client per browser session, so every user's own login
    (and therefore their Row Level Security permissions) is used."""
    if "sb" not in st.session_state:
        st.session_state["sb"] = create_client(
            st.secrets["SUPABASE_URL"], st.secrets["SUPABASE_ANON_KEY"]
        )
    return st.session_state["sb"]
