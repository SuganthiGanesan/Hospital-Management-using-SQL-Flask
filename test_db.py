import mysql.connector

db = mysql.connector.connect(
    host="localhost",
    user="root",
    password="12345",     # try this
    database="health"
)

print("Database connected successfully!")
