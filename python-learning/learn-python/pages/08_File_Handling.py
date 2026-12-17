import streamlit as st
from pathlib import Path

st.title("Module 8 — File Handling")

text = st.text_area("Text to save", "Hello Jigar!")
filename = st.text_input("Filename", "data.txt")

if st.button("Write File"):
    Path(filename).write_text(text, encoding="utf-8")
    st.success(f"Wrote to {filename}")

if st.button("Read File"):
    p = Path(filename)
    if p.exists():
        st.code(p.read_text(encoding="utf-8"))
    else:
        st.error("File not found.")