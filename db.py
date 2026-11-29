import os
import mysql.connector
from dotenv import load_dotenv

load_dotenv()

def get_db_connection():
    return mysql.connector.connect(
        host=os.getenv("DB_HOST", "localhost"),
        user=os.getenv("DB_USER", "root"),
        password=os.getenv("DB_PASSWORD"),
        database=os.getenv("DB_NAME", "smartspend_db")
    )

if __name__ == "__main__":
    try:
        conn = get_db_connection()
        if conn.is_connected():
            print("Connected to smartspend_db successfully!")
            conn.close()
    except mysql.connector.Error as err:
        print(f"Database Connection Error: {err}")