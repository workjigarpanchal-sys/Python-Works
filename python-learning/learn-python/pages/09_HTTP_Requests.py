import streamlit as st
import requests

st.title("Module 9 — HTTP Requests")

url = st.text_input("URL", "https://api.github.com")
if st.button("GET"):
    try:
        r = requests.get(url, timeout=10)
        st.write("Status:", r.status_code)
        # Try JSON, else text
        try:
            st.json(r.json())
        except Exception:
            st.code(r.text[:1000])
    except Exception as e:
        st.error(str(e))