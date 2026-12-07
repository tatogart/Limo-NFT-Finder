import sqlite3
from pathlib import Path


class Favorites:
    def __init__(self, path: str):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        with sqlite3.connect(path) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS favorites (
                user_id INTEGER NOT NULL, address TEXT NOT NULL,
                PRIMARY KEY (user_id, address))""")

    def add(self, user_id: int, address: str) -> bool:
        with sqlite3.connect(self.path) as db:
            db.execute("BEGIN IMMEDIATE")
            exists = db.execute(
                "SELECT 1 FROM favorites WHERE user_id = ? AND address = ?", (user_id, address)
            ).fetchone()
            if exists:
                return True
            count = db.execute(
                "SELECT COUNT(*) FROM favorites WHERE user_id = ?", (user_id,)
            ).fetchone()[0]
            if count >= 100:
                return False
            db.execute("INSERT OR IGNORE INTO favorites VALUES (?, ?)", (user_id, address))
        return True

    def remove(self, user_id: int, address: str) -> None:
        with sqlite3.connect(self.path) as db:
            db.execute(
                "DELETE FROM favorites WHERE user_id = ? AND address = ?", (user_id, address)
            )

    def list(self, user_id: int) -> list[str]:
        with sqlite3.connect(self.path) as db:
            return [
                row[0]
                for row in db.execute(
                    "SELECT address FROM favorites WHERE user_id = ? ORDER BY address", (user_id,)
                )
            ]
