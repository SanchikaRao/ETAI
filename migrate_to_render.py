import os

from dotenv import load_dotenv
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import URL

load_dotenv()

# ============================================================
# LOCAL DATABASE
# ============================================================

local_url = URL.create(
    drivername="postgresql+psycopg2",
    username=os.getenv("POSTGRES_USER"),
    password=os.getenv("POSTGRES_PASSWORD"),
    host=os.getenv("POSTGRES_HOST"),
    port=int(os.getenv("POSTGRES_PORT", "5432")),
    database=os.getenv("POSTGRES_DB"),
)

local_engine = create_engine(local_url)

# ============================================================
# RENDER DATABASE
# ============================================================

render_url = os.getenv("RENDER_DATABASE_URL")

if not render_url:
    raise RuntimeError("RENDER_DATABASE_URL is missing from .env")

render_engine = create_engine(render_url)

# ============================================================
# TABLES TO MIGRATE
#
# Order matters because of foreign keys.
# spatial_ref_sys is intentionally NOT copied.
# ============================================================

tables = [
    "suppliers",
    "ports",
    "refineries",
    "shipping_routes",

    "risk_events",
    "risk_score_history",
    "intelligence_sources",
    "alerts",

    "scenarios",
    "simulation_runs",
    "simulation_impacts",
    "digital_twin_snapshots",
    "simulation_timeline",

    "recommendations",
    "alternative_options",
    "decision_actions",
    "action_outcomes",
]

print("\n========================================")
print("ETAI DATABASE MIGRATION")
print("LOCAL POSTGRESQL -> RENDER POSTGRESQL")
print("========================================\n")

# ============================================================
# VERIFY BOTH DATABASES
# ============================================================

with local_engine.connect() as local_conn:
    print(
        "Local database:",
        local_conn.execute(text("SELECT current_database()")).scalar(),
    )

with render_engine.connect() as render_conn:
    print(
        "Render database:",
        render_conn.execute(text("SELECT current_database()")).scalar(),
    )

print("\nConnections successful.\n")

local_inspector = inspect(local_engine)
render_inspector = inspect(render_engine)

local_tables = set(local_inspector.get_table_names())
render_tables = set(render_inspector.get_table_names())

# ============================================================
# CLEAR EXISTING RENDER DATA SAFELY
# ============================================================

delete_order = [
    "action_outcomes",
    "decision_actions",
    "alternative_options",
    "recommendations",

    "simulation_timeline",
    "digital_twin_snapshots",
    "simulation_impacts",
    "simulation_runs",
    "scenarios",

    "alerts",
    "risk_score_history",
    "intelligence_sources",
    "risk_events",

    "shipping_routes",
    "refineries",
    "ports",
    "suppliers",
]

print("Clearing existing Render data...")

with render_engine.begin() as render_conn:
    for table in delete_order:
        if table in render_tables:
            render_conn.execute(text(f'DELETE FROM "{table}"'))
            print(f"  cleared {table}")

print("Existing Render data cleared.\n")

# ============================================================
# COPY DATA
# ============================================================

with local_engine.connect() as local_conn:
    with render_engine.begin() as render_conn:

        for table in tables:

            if table not in local_tables:
                print(f"SKIP {table}: not present locally")
                continue

            if table not in render_tables:
                print(f"SKIP {table}: not present on Render")
                continue

            rows = local_conn.execute(
                text(f'SELECT * FROM "{table}"')
            ).mappings().all()

            print(f"{table}: {len(rows)} local rows")

            if not rows:
                continue

            

            columns = list(rows[0].keys())

            column_sql = ", ".join(
                f'"{column}"' for column in columns
            )

            value_sql = ", ".join(
                f":{column}" for column in columns
            )

            insert_sql = text(
                f'INSERT INTO "{table}" '
                f'({column_sql}) '
                f'VALUES ({value_sql})'
            )

            render_conn.execute(
                insert_sql,
                [dict(row) for row in rows],
            )

            print(f"  -> copied {len(rows)} rows")

print("\nData copy completed.")

# ============================================================
# RESET POSTGRESQL ID SEQUENCES
# ============================================================

with render_engine.begin() as conn:

    for table in tables:

        if table not in render_tables:
            continue

        columns = {
            column["name"]
            for column in inspect(render_engine).get_columns(table)
        }

        if "id" not in columns:
            continue

        sequence = conn.execute(
            text(
                "SELECT pg_get_serial_sequence(:table_name, 'id')"
            ),
            {"table_name": table},
        ).scalar()

        if sequence:
            conn.execute(
                text(
                    f"""
                    SELECT setval(
                        '{sequence}',
                        COALESCE(
                            (SELECT MAX(id) FROM "{table}"),
                            1
                        ),
                        true
                    )
                    """
                )
            )

print("Sequences reset.")

# ============================================================
# FINAL VERIFICATION
# ============================================================

print("\nFINAL RENDER COUNTS")
print("----------------------------------------")

with render_engine.connect() as conn:

    for table in tables:

        if table not in render_tables:
            continue

        count = conn.execute(
            text(f'SELECT COUNT(*) FROM "{table}"')
        ).scalar()

        print(f"{table}: {count}")

print("\nMigration finished successfully.")