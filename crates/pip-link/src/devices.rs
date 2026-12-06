//! Paired phones and one-use pairing codes, in the tables endpoint_store.py keeps.
use crate::{random, FEATURES};
use pip_core::{migration::phone::PhoneInbox, LibraryError};
use rusqlite::{params, Connection, OptionalExtension, TransactionBehavior};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::{
    sync::Arc,
    time::{SystemTime, UNIX_EPOCH},
};

pub const PHONE_LIMIT: usize = 3;
pub const LIMIT: &str =
    "This laptop already has three paired phones. Remove one on the laptop, then pair again.";

const SCHEMA: &str = "
    CREATE TABLE IF NOT EXISTS device_invite(hash TEXT PRIMARY KEY,label TEXT NOT NULL,
        role TEXT NOT NULL,expires REAL NOT NULL);
    CREATE TABLE IF NOT EXISTS paired_device(id TEXT PRIMARY KEY,credential TEXT UNIQUE NOT NULL,
        label TEXT NOT NULL,role TEXT NOT NULL,paired REAL NOT NULL,muted INTEGER NOT NULL DEFAULT 1,
        camera INTEGER NOT NULL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS endpoint_audit(id INTEGER PRIMARY KEY,device TEXT,action TEXT NOT NULL,at REAL NOT NULL);";

/// A phone paired with this laptop.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Phone {
    pub id: String,
    pub name: String,
    pub paired: i64,
}

/// What a phone receives once, when it pairs.
#[derive(Serialize)]
pub struct Identity {
    id: String,
    token: String,
    role: &'static str,
    name: String,
    features: [&'static str; 2],
}

pub enum Paired {
    Phone(Identity),
    Expired,
    Full,
}

pub struct Peer {
    pub id: String,
    pub role: String,
}

pub struct Devices {
    inbox: Arc<PhoneInbox>,
}

fn digest(secret: &str) -> String {
    format!("{:x}", Sha256::digest(secret.as_bytes()))
}

fn now() -> f64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map_or(0.0, |d| d.as_secs_f64())
}

fn audit(db: &Connection, device: &str, action: &str) -> rusqlite::Result<usize> {
    db.execute(
        "INSERT INTO endpoint_audit(device,action,at) VALUES(?1,?2,?3)",
        params![device, action, now()],
    )
}

fn phones(db: &Connection) -> rusqlite::Result<usize> {
    db.query_row(
        "SELECT count(*) FROM paired_device WHERE role='phone'",
        [],
        |r| r.get::<_, i64>(0),
    )
    .map(|count| count as usize)
}

impl Devices {
    pub fn open(inbox: Arc<PhoneInbox>) -> Result<Self, LibraryError> {
        inbox.connection()?.execute_batch(SCHEMA)?;
        Ok(Self { inbox })
    }

    pub fn invite(&self, label: &str, lifetime: f64) -> Result<String, LibraryError> {
        let label = label.trim();
        if label.is_empty() || label.chars().count() > 70 {
            return Err(LibraryError::Input("Choose a name for the phone."));
        }
        let code = random::token::<18>()?;
        let db = self.inbox.connection()?;
        db.execute("DELETE FROM device_invite WHERE expires<=?1", [now()])?;
        db.execute(
            "INSERT INTO device_invite VALUES(?1,?2,'phone',?3)",
            params![digest(&code), label, now() + lifetime],
        )?;
        Ok(code)
    }

    pub fn pair(&self, code: &str) -> Result<Paired, LibraryError> {
        let mut db = self.inbox.connection()?;
        let tx = db.transaction_with_behavior(TransactionBehavior::Immediate)?;
        let hash = digest(code);
        let label: Option<String> = tx
            .query_row(
                "SELECT label FROM device_invite WHERE hash=?1 AND expires>?2 AND role='phone'",
                params![hash, now()],
                |r| r.get(0),
            )
            .optional()?;
        let Some(label) = label else {
            return Ok(Paired::Expired);
        };
        // The invite stays usable if a phone is removed before it expires.
        if phones(&tx)? >= PHONE_LIMIT {
            return Ok(Paired::Full);
        }
        let token = random::token::<32>()?;
        let id = random::hex::<16>()?;
        tx.execute("DELETE FROM device_invite WHERE hash=?1", [&hash])?;
        tx.execute(
            "INSERT INTO paired_device(id,credential,label,role,paired) VALUES(?1,?2,?3,'phone',?4)",
            params![id, digest(&token), label, now()],
        )?;
        audit(&tx, &id, "pair")?;
        tx.commit()?;
        Ok(Paired::Phone(Identity {
            id,
            token,
            role: "phone",
            name: label,
            features: FEATURES,
        }))
    }

    pub fn authenticate(&self, token: &str) -> Result<Option<Peer>, LibraryError> {
        if token.is_empty() || token.len() > 128 {
            return Ok(None);
        }
        let db = self.inbox.connection()?;
        let peer = db
            .query_row(
                "SELECT id,role FROM paired_device WHERE credential=?1",
                [digest(token)],
                |r| {
                    Ok(Peer {
                        id: r.get(0)?,
                        role: r.get(1)?,
                    })
                },
            )
            .optional()?;
        Ok(peer)
    }

    pub fn phones(&self) -> Result<Vec<Phone>, LibraryError> {
        let db = self.inbox.connection()?;
        let mut stmt = db.prepare(
            "SELECT id,label,paired FROM paired_device WHERE role='phone' ORDER BY paired",
        )?;
        let rows = stmt.query_map([], |r| {
            Ok(Phone {
                id: r.get(0)?,
                name: r.get(1)?,
                paired: r.get::<_, f64>(2)? as i64,
            })
        })?;
        Ok(rows.collect::<rusqlite::Result<_>>()?)
    }

    pub fn revoke(&self, id: &str) -> Result<bool, LibraryError> {
        let mut db = self.inbox.connection()?;
        let tx = db.transaction_with_behavior(TransactionBehavior::Immediate)?;
        let removed = tx.execute("DELETE FROM paired_device WHERE id=?1", [id])? > 0;
        if removed {
            audit(&tx, id, "revoke")?;
        }
        tx.commit()?;
        Ok(removed)
    }

    /// Phones pin the laptop's certificate, so a new one ends every pairing and pending code.
    pub fn forget_all(&self) -> Result<(), LibraryError> {
        let mut db = self.inbox.connection()?;
        let tx = db.transaction_with_behavior(TransactionBehavior::Immediate)?;
        let ids: Vec<String> = tx
            .prepare("SELECT id FROM paired_device")?
            .query_map([], |r| r.get(0))?
            .collect::<rusqlite::Result<_>>()?;
        tx.execute("DELETE FROM paired_device", [])?;
        tx.execute("DELETE FROM device_invite", [])?;
        for id in ids {
            audit(&tx, &id, "revoke: new laptop certificate")?;
        }
        tx.commit()?;
        Ok(())
    }
}
