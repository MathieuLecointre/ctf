import os
import sqlite3

DEFAULT_DB = "/tmp/database.db" if os.name != "nt" else os.path.join(os.path.dirname(__file__), "database.db")
DB_PATH = os.environ.get("DB_PATH", DEFAULT_DB)
DEFAULT_FLAG = "CTF{local_dev_placeholder_flag}"


def init_database():
    flag = os.environ.get("FLAG", DEFAULT_FLAG)
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    cursor.execute("DROP TABLE IF EXISTS users")
    cursor.execute("DROP TABLE IF EXISTS secret_vault")

    cursor.execute("""
        CREATE TABLE users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            email TEXT NOT NULL,
            is_active INTEGER DEFAULT 1
        )
    """)

    cursor.execute("""
        CREATE TABLE secret_vault (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            vault_name TEXT NOT NULL,
            flag TEXT NOT NULL
        )
    """)

    cursor.executemany("""
        INSERT INTO users (username, email, is_active) VALUES (?, ?, ?)
    """, [
        ("alice", "alice@u-picardie.fr", 1),
        ("bob", "bob@u-picardie.fr", 1),
        ("charlie", "charlie@u-picardie.fr", 1),
        ("admin", "admin@u-picardie.fr", 1)
    ])

    cursor.execute("""
        INSERT INTO secret_vault (vault_name, flag) VALUES (?, ?)
    """, ("vault_root_master", flag))

    conn.commit()
    conn.close()


if __name__ == "__main__":
    init_database()
