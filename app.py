import os

import streamlit as st

# Menu order follows the app design. A page appears as soon as its file exists,
# so new pages need no change here.
PLANNED = [
    ("dashboard.py", "Dashboard", "🏠"),
    ("pages/1_Payments.py", "Payments", "💳"),
    ("pages/2_Clients.py", "Clients", "👥"),
    ("pages/3_Plot_Sales.py", "Plot Sales", "🏷️"),
    ("pages/4_Locations_Plots.py", "Locations and Plots", "📍"),
    ("pages/5_Land_and_Allocation.py", "Land and Allocation", "🗂️"),
    ("pages/6_Approvals.py", "Approvals", "✅"),
    ("pages/7_Reports.py", "Reports", "📊"),
    ("pages/8_Staff_and_Access.py", "Staff and Access", "🛡️"),
    ("pages/9_Settings.py", "Settings", "⚙️"),
]

pages = [
    st.Page(path, title=title, icon=icon, default=(path == "dashboard.py"))
    for path, title, icon in PLANNED
    if os.path.exists(path)
]
st.navigation(pages).run()
