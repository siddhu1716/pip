"""Device identities and explicit focus approvals in the laptop's private profile."""
from contextlib import contextmanager, closing
import hashlib
import secrets
import sqlite3
import time
import uuid


def digest(secret):
    return hashlib.sha256(secret.encode()).hexdigest()


PHONE_LIMIT = 3


class DeviceLimit(ValueError):
    def __init__(self):
        super().__init__("This laptop already has three paired phones. Remove one on the laptop, then pair again.")


def phones(db):
    return db.execute("SELECT count(*) FROM paired_device WHERE role='phone'").fetchone()[0]


class Endpoints:
    def __init__(self,home):
        self.path=home/"journal.sqlite"
        with self.db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS device_invite(hash TEXT PRIMARY KEY,label TEXT NOT NULL,
                    role TEXT NOT NULL,expires REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS paired_device(id TEXT PRIMARY KEY,credential TEXT UNIQUE NOT NULL,
                    label TEXT NOT NULL,role TEXT NOT NULL,paired REAL NOT NULL,muted INTEGER NOT NULL DEFAULT 1,
                    camera INTEGER NOT NULL DEFAULT 0);
                CREATE TABLE IF NOT EXISTS device_focus(id TEXT PRIMARY KEY,device TEXT NOT NULL REFERENCES paired_device(id) ON DELETE CASCADE,
                    request_key TEXT NOT NULL,active INTEGER NOT NULL,status TEXT NOT NULL,created REAL NOT NULL,
                    UNIQUE(device,request_key));
                CREATE TABLE IF NOT EXISTS endpoint_audit(id INTEGER PRIMARY KEY,device TEXT,action TEXT NOT NULL,at REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS shortcut_focus(active INTEGER NOT NULL, created REAL NOT NULL);
            """)

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.path,timeout=8)) as db:
            db.row_factory=sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA secure_delete=ON")
            with db:yield db

    def audit(self,db,device,action):
        db.execute("INSERT INTO endpoint_audit(device,action,at) VALUES(?,?,?)",(device,action,time.time()))

    def invite(self,label,role,lifetime=300):
        label=label.strip()
        if not label or len(label)>70 or role not in ("phone","robot"):
            raise ValueError("Choose a device name and a phone or robot role.")
        code=secrets.token_urlsafe(18)
        with self.db() as db:
            db.execute("DELETE FROM device_invite WHERE expires<=?",(time.time(),))
            db.execute("INSERT INTO device_invite VALUES(?,?,?,?)",(digest(code),label,role,time.time()+lifetime))
        return code

    def pair(self,code,required_role=None):
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            row=db.execute("SELECT * FROM device_invite WHERE hash=? AND expires>?",(digest(code),time.time())).fetchone()
            if not row or (required_role and row["role"]!=required_role):return None
            # The invite stays usable if a phone is removed before it expires.
            if row["role"]=="phone" and phones(db)>=PHONE_LIMIT:raise DeviceLimit()
            key=secrets.token_urlsafe(32);ident=uuid.uuid4().hex
            db.execute("DELETE FROM device_invite WHERE hash=?",(row["hash"],))
            db.execute("INSERT INTO paired_device(id,credential,label,role,paired) VALUES(?,?,?,?,?)",
                       (ident,digest(key),row["label"],row["role"],time.time()))
            self.audit(db,ident,"pair")
        return {"id":ident,"token":key,"role":row["role"],"name":row["label"]}

    def authenticate(self,token):
        if not token or len(token)>128:return None
        with self.db() as db:
            row=db.execute("SELECT id,label,role,muted,camera FROM paired_device WHERE credential=?",(digest(token),)).fetchone()
            return dict(row) if row else None

    def devices(self):
        with self.db() as db:
            return [dict(r) for r in db.execute("SELECT id,label,role,muted,camera,paired FROM paired_device ORDER BY paired")]

    def revoke(self,ident):
        with self.db() as db:
            count=db.execute("DELETE FROM paired_device WHERE id=?",(ident,)).rowcount
            if count:self.audit(db,ident,"revoke")
        return bool(count)

    def sensors(self,device,muted,camera):
        if type(muted) is not bool or type(camera) is not bool:raise ValueError("Choose both sensor states.")
        with self.db() as db:
            db.execute("UPDATE paired_device SET muted=?, camera=? WHERE id=? AND role='robot'",(muted,camera,device))

    def request_focus(self,device,key,active,approval):
        if type(active) is not bool or not isinstance(key,str) or not 1<=len(key)<=100:
            raise ValueError("A request ID and focus state are required.")
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            row=db.execute("SELECT * FROM device_focus WHERE device=? AND request_key=?",(device,key)).fetchone()
            if row:
                if bool(row["active"])!=active:raise ValueError("This request ID has a different target.")
                return row["id"]
            ident=uuid.uuid4().hex
            db.execute("INSERT INTO device_focus VALUES(?,?,?,?,?,?)",(ident,device,key,active,"waiting" if approval else "ready",time.time()))
            self.audit(db,device,"focus requested")
            return ident

    def approvals(self):
        with self.db() as db:
            return [dict(r) for r in db.execute("""SELECT f.id,f.active,d.label FROM device_focus f JOIN paired_device d ON d.id=f.device
                WHERE f.status='waiting' ORDER BY f.created""")]

    def review(self,ident,allow,reviewer):
        if type(allow) is not bool:raise ValueError("Approval must be explicit.")
        with self.db() as db:
            changed=db.execute("UPDATE device_focus SET status=? WHERE id=? AND status='waiting'",
                               ("ready" if allow else "declined",ident)).rowcount
            if changed:self.audit(db,reviewer,"approved focus" if allow else "declined focus")
        return bool(changed)

    def queue_shortcut_focus(self, active):
        with self.db() as db:
            db.execute("INSERT INTO shortcut_focus(active,created) VALUES(?,?)", (active,time.time()))

    def apply_focus(self,journal):
        # Both the journal and the receipt commit in the same SQLite transaction.
        with journal.db:
            journal.db.execute("BEGIN IMMEDIATE")
            entries=journal.db.execute("""
                SELECT id,active,created,'paired device' AS source,rowid AS sequence
                  FROM device_focus WHERE status='ready'
                UNION ALL
                SELECT NULL,active,created,'iPhone Shortcut',rowid FROM shortcut_focus
                ORDER BY created,sequence
            """).fetchall()
            if not entries:return False
            for row in entries:
                journal.change_focus(bool(row["active"]), row["source"])
                if row["id"] is not None:
                    journal.db.execute("UPDATE device_focus SET status='applied' WHERE id=?",(row["id"],))
            journal.db.execute("DELETE FROM shortcut_focus")
        journal.export()
        return True
