import streamlit as st
import pandas as pd
from io import StringIO

st.title("Module 10 — Pandas Basics")

st.subheader("Create DataFrame")
data = {"name": ["Jigar", "Amit"], "age": [27, 30]}
df = pd.DataFrame(data)
st.dataframe(df)

st.subheader("Load CSV")
csv_text = st.text_area("Paste small CSV content", "name,age\nJigar,27\nAmit,30")
if st.button("Read CSV"):
    df2 = pd.read_csv(StringIO(csv_text))
    st.dataframe(df2)
    st.write("Describe:")
    st.write(df2.describe(include="all"))
