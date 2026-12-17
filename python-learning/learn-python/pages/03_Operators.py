import streamlit as st

st.title("Module 3 — Operators")

a = st.number_input("a", value=10)
b = st.number_input("b", value=3)

if st.button("Compute"):
    st.write("a + b =", a + b)
    st.write("a - b =", a - b)
    st.write("a * b =", a * b)
    st.write("a / b =", a / b if b != 0 else "∞ (division by zero)")
    st.write("a // b =", a // b if b != 0 else "undefined")
    st.write("a ** b =", a ** b)
    st.write("a % b =", a % b if b != 0 else "undefined")

st.caption("Comparison: ==, !=, <, <=, >, >= | Logical: and, or, not")