import streamlit as st

st.title("Module 7 — OOP: Classes & Objects")

class Car:
    def __init__(self, brand, color):
        self.brand = brand
        self.color = color

brand = st.text_input("Brand", "BMW")
color = st.text_input("Color", "Black")

if st.button("Create Car"):
    c1 = Car(brand, color)
    st.write("Car created:", {"brand": c1.brand, "color": c1.color})