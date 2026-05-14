"""Initialize the PostgreSQL/PostGIS schema for Muğla Akıllı Göz."""

from __future__ import annotations

from pathlib import Path

from dotenv import load_dotenv

from database import _connect, is_database_configured


def main() -> None:
    load_dotenv()
    if not is_database_configured():
        raise SystemExit("DATABASE_URL veya PGDATABASE ayarlanmalı.")

    schema_path = Path(__file__).resolve().parents[1] / "db" / "schema.sql"
    with _connect() as conn:
        conn.execute(schema_path.read_text(encoding="utf-8"))
        conn.commit()
    print("PostgreSQL/PostGIS şeması hazır.")


if __name__ == "__main__":
    main()
