import streamlit as st

st.title("Module 6 — Functions")

def greet(name: str) -> str:
    return f"Hello, {name}"

name = st.text_input("Name", "Jigar")
if st.button("Greet"):
    st.success(greet(name))

def max_of_three(a, b, c):
    return max(a, b, c)

a = st.number_input("a", value=1.0)
b = st.number_input("b", value=5.0)
c = st.number_input("c", value=3.0)
if st.button("Max of three"):
    st.info(max_of_three(a, b, c))