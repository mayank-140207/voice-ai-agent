import os, pathlib, psycopg
from datetime import datetime, timezone
from dotenv import load_dotenv
from pymongo import MongoClient

load_dotenv()
pg = psycopg.connect(os.environ["PG_URL"], autocommit=True)
mongo = MongoClient(os.environ["MONGO_URL"]).voice_agent

def reset():
    pg.execute(pathlib.Path("schema.sql").read_text())
    for name in ("transcripts", "extractions", "decisions"):
        mongo[name].delete_many({})

def log(collection, **doc):
    mongo[collection].insert_one({**doc, "at": datetime.now(timezone.utc)})

def save_response(visit_id, key, outcome):
    pg.execute("INSERT INTO call_responses(visit_id,key,outcome) VALUES(%s,%s,%s)",
               (visit_id, key, outcome))

def book(visit_id, slot, status, reason):
    """Try each technician; the UNIQUE constraint rejects a taken slot."""
    for tech in (1, 2, 3):
        try:
            pg.execute("""INSERT INTO schedule(visit_id,technician_id,slot,status,reason)
              VALUES(%s,%s,%s,%s,%s) ON CONFLICT (visit_id) DO UPDATE SET
              technician_id=excluded.technician_id, slot=excluded.slot,
              status=excluded.status, reason=excluded.reason""",
              (visit_id, tech, slot, status, reason))
            return tech
        except psycopg.errors.UniqueViolation:
            continue
    return None

def current_slot(visit_id):
    row = pg.execute("SELECT slot FROM schedule WHERE visit_id=%s", (visit_id,)).fetchone()
    return row[0] if row else None
