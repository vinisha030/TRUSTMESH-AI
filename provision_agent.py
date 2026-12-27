import argparse
from contextlib import closing
import hashlib
import secrets
import sqlite3
from pathlib import Path


DB_PATH = Path(__file__).with_name("trustmesh.db")


def main():
    parser = argparse.ArgumentParser(
        description="Issue a one-time credential for a registered TRUSTMESH agent."
    )
    parser.add_argument("agent_id", help="Registered agent ID, for example AG-001")
    args = parser.parse_args()

    if not DB_PATH.exists():
        parser.error("trustmesh.db does not exist; start the app once to initialize it.")

    token = secrets.token_urlsafe(32)
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    with closing(sqlite3.connect(DB_PATH, timeout=10)) as con:
        with con:
            columns = {row[1] for row in con.execute("PRAGMA table_info(agents)")}
            if "auth_token_hash" not in columns:
                parser.error("The agent credential schema is not initialized; start the updated app first.")
            cursor = con.execute(
                "UPDATE agents SET auth_token='',auth_token_hash=? WHERE agent_id=? AND active=1",
                (digest, args.agent_id),
            )
            if cursor.rowcount != 1:
                parser.error("No active agent has that ID; no credential was issued.")

    print("One-time agent credential (copy it to the agent owner and store it securely):")
    print(token)
    print("This value is not stored in the database and cannot be recovered.")


if __name__ == "__main__":
    main()
