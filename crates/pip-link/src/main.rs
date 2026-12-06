//! Receives from paired phones until standard input closes, for tests and development.
//! Requests arrive one JSON object per line on standard input, and each reply is one JSON line:
//! `{"invite": name}`, `{"devices": true}` and `{"revoke": id}`. The first line reports readiness.
//! Its certificate lasts for this process, so phones pair again after each run.
use pip_link::{lan_address, laptop_name, MemoryKeys, Options, Receiver, Saved, PORT};
use serde_json::{json, Value};
use std::{
    io::{self, BufRead, Write},
    net::IpAddr,
    path::PathBuf,
    process::ExitCode,
    sync::Arc,
};

fn reply(value: Value) {
    let mut out = io::stdout().lock();
    let _ = writeln!(out, "{value}");
    let _ = out.flush();
}

fn main() -> ExitCode {
    let mut profile = None;
    let mut host = None;
    let mut port = PORT;
    let mut args = std::env::args().skip(1);
    while let Some(arg) = args.next() {
        let value = args.next();
        match (arg.as_str(), value) {
            ("--profile", Some(value)) => profile = Some(PathBuf::from(value)),
            ("--host", Some(value)) => host = value.parse::<IpAddr>().ok(),
            ("--port", Some(value)) => port = value.parse().unwrap_or(PORT),
            _ => {
                eprintln!("Usage: pip-link --profile FOLDER [--host ADDRESS] [--port PORT]");
                return ExitCode::from(2);
            }
        }
    }
    let Some(profile) = profile else {
        eprintln!("Usage: pip-link --profile FOLDER [--host ADDRESS] [--port PORT]");
        return ExitCode::from(2);
    };
    let Some(host) = host.or_else(lan_address) else {
        reply(
            json!({ "error": "Connect this laptop to a home or office Wi-Fi or wired network to receive from your phone." }),
        );
        return ExitCode::from(2);
    };
    let receiver = match Receiver::start(Options {
        profile,
        host,
        port,
        name: laptop_name(),
        keys: Arc::new(MemoryKeys::default()),
        saved: Arc::new(|_: Saved| {}),
        approvals: None,
    }) {
        Ok(receiver) => receiver,
        Err(error) => {
            reply(json!({ "error": error }));
            return ExitCode::from(2);
        }
    };
    let devices = |receiver: &Receiver| match receiver.phones() {
        Ok(phones) => json!({ "devices": phones }),
        Err(error) => json!({ "error": error }),
    };
    let ready = devices(&receiver);
    reply(json!({
        "ready": true,
        "url": receiver.url(),
        "fingerprint": receiver.fingerprint(),
        "devices": ready["devices"],
    }));
    for line in io::stdin().lock().lines() {
        let Ok(line) = line else { break };
        let request: Value = serde_json::from_str(&line).unwrap_or_default();
        let response = if let Some(name) = request.get("invite") {
            match receiver.invite(name.as_str().unwrap_or_default()) {
                Ok(invite) => json!({ "invite": invite }),
                Err(error) => json!({ "error": error }),
            }
        } else if let Some(id) = request.get("revoke") {
            match receiver.revoke(id.as_str().unwrap_or_default()) {
                Ok(_) => devices(&receiver),
                Err(error) => json!({ "error": error }),
            }
        } else if request.get("devices").is_some() {
            devices(&receiver)
        } else {
            json!({ "error": "Unknown request." })
        };
        reply(response);
    }
    drop(receiver);
    ExitCode::SUCCESS
}
