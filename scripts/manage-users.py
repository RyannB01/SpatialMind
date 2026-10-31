"""Create a local account interactively; passwords never appear in arguments/logs."""
import argparse
import getpass
import secrets
import sqlite3
import sys
from pathlib import Path
from uuid import uuid4
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend.app.access import password_digest

parser=argparse.ArgumentParser()
parser.add_argument("username")
parser.add_argument("--local-role",choices=["owner","editor","viewer"],default="viewer")
args=parser.parse_args()
password=getpass.getpass("Password (at least 12 characters): ")
if len(password)<12 or password!=getpass.getpass("Repeat password: "):
    raise SystemExit("Passwords must match and contain at least 12 characters")
path=Path(__file__).resolve().parents[1] / "backend/state/spatialmind.sqlite3"
if not path.exists():
    raise SystemExit("Start the backend once to initialize its local database")
salt=secrets.token_hex(16); user_id=str(uuid4())
with sqlite3.connect(path) as db:
    if db.execute("SELECT 1 FROM users WHERE username=?",(args.username,)).fetchone():
        raise SystemExit("Username already exists")
    db.execute("INSERT INTO users VALUES (?,?,?,?)",(user_id,args.username,salt,password_digest(password,salt)))
    db.execute("INSERT INTO memberships VALUES ('local',?,?)",(user_id,args.local_role))
print("Account created. Set SPATIALMIND_AUTH_REQUIRED=1 and restart the backend to require sign-in.")
