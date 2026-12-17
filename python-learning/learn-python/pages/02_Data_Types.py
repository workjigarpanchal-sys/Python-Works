import streamlit as st

st.title("Module 2 — Data Types & Type Conversion")

x = st.number_input("x (int)", value=10, step=1)
y = st.number_input("y (float)", value=3.5)
z = st.text_input("z (string that looks like a number)", value="25")

st.code("""
x = 10       # int
y = 3.5      # float
z = "25"     # str

print(int(y))        # 3
print(float(x))      # 10.0
print(int(z) + 5)    # 30
""", language="python")

if st.button("Run Conversions"):
    try:
        st.write("int(y):", int(y))
        st.write("float(x):", float(x))
        st.write("int(z)+5:", int(z) + 5)
    except Exception as e:
        st.error(e)