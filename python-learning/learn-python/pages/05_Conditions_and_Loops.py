import streamlit as st

st.title("Module 5 — Conditions & Loops")

age = st.number_input("Age", value=20)
st.write("Condition result:", "Adult" if age >= 18 else "Minor")

n = st.number_input("Loop up to n", value=5, min_value=0, step=1)
if st.button("Run For Loop"):
    output = [i for i in range(int(n))]
    st.write(output)