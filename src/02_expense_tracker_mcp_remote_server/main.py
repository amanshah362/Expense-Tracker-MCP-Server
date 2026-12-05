
import os
import json
import turso_serverless

from pathlib import Path
from fastmcp import FastMCP


# ============================================================
# CONFIGURATION
# ============================================================

BASE_DIR = Path(__file__).resolve().parent

CATEGORIES_PATH = BASE_DIR / "categories.json"

TURSO_DATABASE_URL = os.environ["TURSO_DATABASE_URL"]
TURSO_AUTH_TOKEN = os.environ["TURSO_AUTH_TOKEN"]


# ============================================================
# FASTMCP SERVER
# ============================================================

mcp = FastMCP(name="Expense-Tracker")


# ============================================================
# DATABASE CONNECTION
# ============================================================

def get_db_connection():
    """Create a connection to the remote Turso database."""

    return turso_serverless.connect(
        TURSO_DATABASE_URL,
        auth_token=TURSO_AUTH_TOKEN
    )


# ============================================================
# DATABASE INITIALIZATION
# ============================================================

def init_db():
    """Create expenses table if it does not exist."""

    conn = get_db_connection()

    try:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS expenses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                date TEXT NOT NULL,
                amount REAL NOT NULL,
                category TEXT NOT NULL,
                subcategory TEXT DEFAULT '',
                note TEXT DEFAULT ''
            )
        """)

        conn.commit()

    finally:
        conn.close()


# Initialize database when server starts
init_db()


# ============================================================
# HELPER FUNCTION
# ============================================================

def rows_to_dicts(cursor):
    """Convert database rows into dictionaries."""

    columns = [column[0] for column in cursor.description]

    return [
        dict(zip(columns, row))
        for row in cursor.fetchall()
    ]


# ============================================================
# TOOL 1: ADD EXPENSE
# ============================================================

@mcp.tool()
def add_expense(
    date: str,
    amount: float,
    category: str,
    subcategory: str = "",
    note: str = ""
):
    """Add a new expense entry to the database."""

    if amount <= 0:
        return {
            "status": "error",
            "message": "Expense amount must be greater than zero."
        }

    conn = get_db_connection()

    try:
        cur = conn.execute(
            """
            INSERT INTO expenses
            (date, amount, category, subcategory, note)
            VALUES (?, ?, ?, ?, ?)
            """,
            (date, amount, category, subcategory, note)
        )

        expense_id = cur.lastrowid

        conn.commit()

        return {
            "status": "ok",
            "id": expense_id,
            "message": "Expense added successfully."
        }

    finally:
        conn.close()


# ============================================================
# TOOL 2: UPDATE EXPENSE
# ============================================================

@mcp.tool()
def update_expense(
    id: int,
    date: str | None = None,
    amount: float | None = None,
    category: str | None = None,
    subcategory: str | None = None,
    note: str | None = None
):
    """Update an existing expense. Only provided fields change."""

    fields = {
        "date": date,
        "amount": amount,
        "category": category,
        "subcategory": subcategory,
        "note": note
    }

    updates = {
        key: value
        for key, value in fields.items()
        if value is not None
    }

    if not updates:
        return {
            "status": "error",
            "message": "No fields provided to update."
        }

    if "amount" in updates and updates["amount"] <= 0:
        return {
            "status": "error",
            "message": "Expense amount must be greater than zero."
        }

    set_clause = ", ".join(
        f"{column} = ?" for column in updates
    )

    params = list(updates.values()) + [id]

    conn = get_db_connection()

    try:
        cur = conn.execute(
            f"UPDATE expenses SET {set_clause} WHERE id = ?",
            params
        )

        if cur.rowcount == 0:
            return {
                "status": "error",
                "message": f"No expense found with id {id}."
            }

        conn.commit()

        return {
            "status": "ok",
            "id": id,
            "updated_fields": list(updates.keys()),
            "message": "Expense updated successfully."
        }

    finally:
        conn.close()


# ============================================================
# TOOL 3: DELETE EXPENSE
# ============================================================

@mcp.tool()
def delete_expense(id: int):
    """Delete an expense using its ID."""

    conn = get_db_connection()

    try:
        cur = conn.execute(
            "DELETE FROM expenses WHERE id = ?",
            (id,)
        )

        if cur.rowcount == 0:
            return {
                "status": "error",
                "message": f"No expense found with id {id}."
            }

        conn.commit()

        return {
            "status": "ok",
            "deleted_id": id,
            "message": "Expense deleted successfully."
        }

    finally:
        conn.close()


# ============================================================
# TOOL 4: LIST EXPENSES
# ============================================================

@mcp.tool()
def list_expenses(start_date: str, end_date: str):
    """List all expenses within an inclusive date range."""

    conn = get_db_connection()

    try:
        cur = conn.execute(
            """
            SELECT
                id,
                date,
                amount,
                category,
                subcategory,
                note
            FROM expenses
            WHERE date BETWEEN ? AND ?
            ORDER BY date ASC, id ASC
            """,
            (start_date, end_date)
        )

        return rows_to_dicts(cur)

    finally:
        conn.close()


# ============================================================
# TOOL 5: SUMMARIZE EXPENSES
# ============================================================

@mcp.tool()
def summarize(
    start_date: str,
    end_date: str,
    category: str | None = None
):
    """Summarize expenses by category within an inclusive date range."""

    query = """
        SELECT
            category,
            SUM(amount) AS total_amount
        FROM expenses
        WHERE date BETWEEN ? AND ?
    """

    params = [start_date, end_date]

    if category is not None:
        query += " AND category = ?"
        params.append(category)

    query += " GROUP BY category ORDER BY category ASC"

    conn = get_db_connection()

    try:
        cur = conn.execute(query, params)

        return rows_to_dicts(cur)

    finally:
        conn.close()


# ============================================================
# RESOURCE: EXPENSE CATEGORIES
# ============================================================

@mcp.resource(
    "expense://categories",
    mime_type="application/json"
)
def categories():
    """Read expense categories from categories.json."""

    with open(CATEGORIES_PATH, "r", encoding="utf-8") as file:
        return json.load(file)


# ============================================================
# START HTTP SERVER
# ============================================================

if __name__ == "__main__":
    mcp.run(
        transport="http",
        host="0.0.0.0",
        port=8000
    )
