import streamlit as st

st.title("Module 1 — Variables")
st.write("Variables store values. Python infers the type automatically.")

name = st.text_input("Your name", value="Jigar")
age = st.number_input("Your age", min_value=0, max_value=120, value=27, step=1)
height = st.number_input("Your height (in feet)", value=5.8)

st.code(f"""
name = "{name}"
age = {age}
height = {height}

print(name)
print(age)
print(type(height))
""", language="python")

if st.button("Run Example"):
    st.write("**Output:**")
    st.write(name)
    st.write(age)
    st.write(str(type(height)))
