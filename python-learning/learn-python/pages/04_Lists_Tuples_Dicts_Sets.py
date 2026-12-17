import streamlit as st

st.title("Module 4 — Lists, Tuples, Dicts, Sets")

# Lists
st.subheader("Lists")
fruits = ["apple", "banana", "mango"]
add_item = st.text_input("Add a fruit", "")
if st.button("Append to list") and add_item:
    fruits.append(add_item)
st.write("List:", fruits)

# Tuples
st.subheader("Tuples")
point = (10, 20)
st.write("Tuple:", point, "| First item:", point[0])

# Dicts
st.subheader("Dictionaries")
person = {"name": "Jigar", "city": "Surat"}
key = st.selectbox("Key", list(person.keys()))
st.write("Value:", person[key])

# Sets
st.subheader("Sets")
nums = {1, 2, 3, 2}
st.write("Set (unique):", nums)