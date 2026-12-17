import streamlit as st

st.set_page_config(page_title="Learn Python in Browser", page_icon="🐍", layout="wide")

st.title("🐍 Learn Python — Interactive Modules")
st.write("""
Welcome, Jigar! Use the sidebar to navigate through modules:
- Variables, data types, operators  
- Collections (lists, tuples, dicts, sets)  
- Conditions & loops, functions  
- OOP, file handling  
- HTTP requests, pandas
""")

st.info("Tip: You can edit the code examples directly in each page to experiment.")
st.caption("Built with Streamlit. Activate your venv before running: `source .venv/bin/activate`")