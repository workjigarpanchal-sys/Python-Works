# app.py
import streamlit as st

st.title("Hello, Jigar! 👋")
name = st.text_input("Enter your name:")
if name:
    st.success(f"Welcome to Python, {name}!")