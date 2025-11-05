# test.py
from sqlalchemy import create_engine, text
from config import DB_URL

print("🔍 Testing connection to Supabase PostgreSQL...")

try:
    # Create engine
    engine = create_engine(DB_URL)

    # Try connecting
    with engine.connect() as conn:
        result = conn.execute(text("SELECT version();"))
        version = result.fetchone()
        print("✅ Connection successful!")
        print(f"Database version: {version[0]}")
except Exception as e:
    print("❌ Connection failed:")
    print(e)
