import httpx
import streamlit as st

API_BASE = "http://localhost:8000"

st.set_page_config(page_title="Tartofu", layout="wide")
st.title("Tartofu")
st.caption("Sniffing out theses across the data forest.")

with st.sidebar:
    st.header("Service health")
    try:
        r = httpx.get(f"{API_BASE}/health", timeout=2.0)
        st.success("API: " + r.json()["status"])
    except Exception as e:
        st.error(f"API down: {e}")

    try:
        r = httpx.get(f"{API_BASE}/health/db", timeout=2.0)
        st.success("DB: ok") if r.json()["db"] else st.error("DB: failed")
    except Exception as e:
        st.error(f"DB check failed: {e}")

st.info("Phase 1 scaffold — no data, no decisions, no trades yet.")
