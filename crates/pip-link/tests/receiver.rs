//! Acceptance: a phone pairs with Pip Desk on the local network and its captures reach the Desk's phone inbox.
use base64::{engine::general_purpose::STANDARD, Engine};
use pip_core::sessions::{Index, Source};
use pip_link::{KeyStore, MemoryKeys, Options, Receiver, Saved};
use rusqlite::Connection;
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{
    collections::HashMap,
    io::{BufRead, BufReader, Read, Write},
    net::{IpAddr, Ipv4Addr, TcpStream},
    path::Path,
    process::{Command, Stdio},
    sync::{Arc, Mutex},
    time::Duration,
};
use tempfile::tempdir;

const PNG: &str = "iVBORw0KGgoAAAANSUhEUgAAAAUAAAAECAIAAADJUWIXAAAAEklEQVR4nGNkaGBABkwoPMJ8ACBAAIjhWxzpAAAAAElFTkSuQmCC";

fn png() -> Vec<u8> {
    STANDARD.decode(PNG).unwrap()
}

fn mp4() -> Vec<u8> {
    [
        &b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom"[..],
        &[0; 64],
    ]
    .concat()
}

fn start(profile: &Path, keys: Arc<MemoryKeys>) -> Receiver {
    Receiver::start(Options {
        profile: profile.to_path_buf(),
        host: IpAddr::V4(Ipv4Addr::LOCALHOST),
        port: 0,
        name: "Sid's laptop".into(),
        keys,
        saved: Arc::new(|_: Saved| {}),
        approvals: None,
    })
    .unwrap()
}

/// Reads a pairing link's query the way the phone apps do, including Python-style "+" for spaces.
fn query(link: &str) -> HashMap<String, String> {
    let (_, query) = link.split_once('?').unwrap();
    query
        .split('&')
        .map(|pair| {
            let (name, value) = pair.split_once('=').unwrap();
            let value = value.replace('+', " ");
            let mut bytes = Vec::new();
            let mut rest = value.as_bytes();
            while let Some((&b, tail)) = rest.split_first() {
                if b == b'%' {
                    let hex = std::str::from_utf8(&tail[..2]).unwrap();
                    bytes.push(u8::from_str_radix(hex, 16).unwrap());
                    rest = &tail[2..];
                } else {
                    bytes.push(b);
                    rest = tail;
                }
            }
            (name.to_owned(), String::from_utf8(bytes).unwrap())
        })
        .collect()
}

/// Talks to the laptop like the phone apps: it trusts only the certificate named in the pairing link.
struct PinnedPhone {
    host: String,
    port: u16,
    fingerprint: String,
    code: String,
    name: String,
    token: String,
    id: String,
}

impl PinnedPhone {
    fn new(link: &str) -> Self {
        assert!(link.starts_with("pip://pair?"), "{link}");
        let values = query(link);
        let address = values["u"].strip_prefix("https://").unwrap();
        let (host, port) = address.rsplit_once(':').unwrap();
        Self {
            host: host.to_owned(),
            port: port.parse().unwrap(),
            fingerprint: values["f"].clone(),
            code: values["c"].clone(),
            name: values["n"].clone(),
            token: String::new(),
            id: String::new(),
        }
    }

    fn request(
        &self,
        route: &str,
        body: &[u8],
        kind: &str,
        headers: &[(&str, String)],
        length: Option<usize>,
    ) -> (u16, Value) {
        let stream = TcpStream::connect((self.host.as_str(), self.port)).unwrap();
        stream
            .set_read_timeout(Some(Duration::from_secs(10)))
            .unwrap();
        stream
            .set_write_timeout(Some(Duration::from_secs(10)))
            .unwrap();
        let connector = native_tls::TlsConnector::builder()
            .danger_accept_invalid_certs(true)
            .danger_accept_invalid_hostnames(true)
            .build()
            .unwrap();
        let mut tls = connector.connect(&self.host, stream).unwrap();
        let presented = tls.peer_certificate().unwrap().unwrap().to_der().unwrap();
        assert_eq!(
            format!("{:x}", Sha256::digest(presented)),
            self.fingerprint,
            "The laptop's certificate doesn't match the pairing link."
        );
        let mut head = format!(
            "POST /v1/{route} HTTP/1.1\r\nHost: {}:{}\r\nContent-Type: {kind}\r\nContent-Length: {}\r\nConnection: close\r\n",
            self.host,
            self.port,
            length.unwrap_or(body.len())
        );
        if !self.token.is_empty() {
            head.push_str(&format!("Authorization: Bearer {}\r\n", self.token));
        }
        for (name, value) in headers {
            head.push_str(&format!("{name}: {value}\r\n"));
        }
        head.push_str("\r\n");
        tls.write_all(head.as_bytes()).unwrap();
        tls.write_all(body).unwrap();
        tls.flush().unwrap();
        let mut reply = Vec::new();
        let mut buffer = [0; 8192];
        loop {
            match tls.read(&mut buffer) {
                Ok(0) => break,
                Ok(n) => reply.extend_from_slice(&buffer[..n]),
                Err(_) if !reply.is_empty() => break,
                Err(error) => panic!("no reply: {error}"),
            }
        }
        let text = String::from_utf8(reply).unwrap();
        let (status, rest) = text.split_once("\r\n").unwrap();
        let (headers, payload) = rest.split_once("\r\n\r\n").unwrap();
        assert!(headers.contains("Cache-Control: no-store"), "{headers}");
        let code = status.split(' ').nth(1).unwrap().parse().unwrap();
        let value = if payload.is_empty() {
            Value::Null
        } else {
            serde_json::from_str(payload).unwrap()
        };
        (code, value)
    }

    fn json(&self, route: &str, value: Value) -> (u16, Value) {
        let body = value.to_string();
        self.request(route, body.as_bytes(), "application/json", &[], None)
    }

    fn capture(&self, body: &[u8], kind: &str, note: Option<&str>) -> u16 {
        let mut headers = vec![("X-Pip-Device", self.id.clone())];
        if let Some(note) = note {
            headers.push(("X-Pip-Note", STANDARD.encode(note)));
        }
        self.request("capture", body, kind, &headers, None).0
    }

    fn pair(&mut self) -> (u16, Value) {
        let (status, reply) = self.json("pair", json!({ "code": self.code }));
        if status == 201 {
            self.token = reply["token"].as_str().unwrap().to_owned();
            self.id = reply["id"].as_str().unwrap().to_owned();
        }
        (status, reply)
    }
}

#[test]
fn a_paired_phone_saves_to_the_desk_inbox_until_it_is_removed() {
    let dir = tempdir().unwrap();
    let profile = dir.path().join("phone-inbox");
    let kinds = Arc::new(Mutex::new(Vec::new()));
    let seen = kinds.clone();
    let receiver = Receiver::start(Options {
        profile: profile.clone(),
        host: IpAddr::V4(Ipv4Addr::LOCALHOST),
        port: 0,
        name: "Sid's laptop".into(),
        keys: Arc::new(MemoryKeys::default()),
        saved: Arc::new(move |saved: Saved| seen.lock().unwrap().push(saved.kind)),
        approvals: None,
    })
    .unwrap();
    let invite = receiver.invite("Sid's iPhone").unwrap();
    let mut phone = PinnedPhone::new(&invite.link);
    assert_eq!(
        (phone.host.as_str(), phone.port),
        ("127.0.0.1", receiver.port())
    );
    assert_eq!(phone.fingerprint, receiver.fingerprint());
    assert_eq!(phone.name, "Sid's laptop");
    let (status, device) = phone.pair();
    assert_eq!(
        (
            status,
            &device["name"],
            &device["role"],
            &device["features"]
        ),
        (
            201,
            &json!("Sid's iPhone"),
            &json!("phone"),
            &json!(["capture", "search", "approve"])
        )
    );
    assert_eq!(
        PinnedPhone::new(&invite.link).pair().0,
        401,
        "A pairing code worked twice"
    );

    assert_eq!(phone.capture(&png(), "image/png", Some("for my desk")), 201);
    let link = b"https://example.org/brass-hinge";
    assert_eq!(phone.capture(link, "text/plain", None), 201);
    assert_eq!(phone.capture(&mp4(), "video/mp4", None), 201);
    // The phone resends when a reply is lost. The laptop keeps one save.
    assert_eq!(phone.capture(&png(), "image/png", Some("for my desk")), 201);
    // The phone sets these aside instead of retrying them.
    assert_eq!(phone.capture(b"GIF89a", "image/gif", None), 415);
    assert_eq!(phone.capture(b"not a picture", "image/png", None), 400);
    assert_eq!(phone.capture(&[b'a'; 262145], "text/plain", None), 413);
    let declared = phone.request("capture", b"", "image/png", &[], Some(70_000_000));
    assert_eq!(declared.0, 413);
    let another = [("X-Pip-Device", "another".to_owned())];
    assert_eq!(
        phone
            .request("capture", &png(), "image/png", &another, None)
            .0,
        409
    );

    let db = Connection::open(profile.join("journal.sqlite")).unwrap();
    let mut rows = db
        .prepare(
            "SELECT s.kind, s.note, s.project FROM saves s JOIN phone_work w ON w.save_id=s.id
             JOIN source_event e ON e.artefact=s.id AND e.origin='Phone app' ORDER BY s.kind",
        )
        .unwrap();
    let rows: Vec<(String, String, String)> = rows
        .query_map([], |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?)))
        .unwrap()
        .map(Result::unwrap)
        .collect();
    assert_eq!(
        rows,
        [
            ("Image".into(), "for my desk".into(), "AIML".into()),
            ("Link".into(), "".into(), "AIML".into()),
            ("Video".into(), "".into(), "AIML".into())
        ]
    );
    assert_eq!(*kinds.lock().unwrap(), ["Image", "Link", "Video", "Image"]);
    let (status, found) = phone.json("search", json!({ "query": "brass hinge" }));
    assert_eq!(status, 200);
    let result = found["result"].as_str().unwrap();
    assert!(result.contains("brass-hinge"), "{found}");
    assert_eq!(phone.json("search", json!({ "query": "  " })).0, 400);
    let focus = json!({ "request_id": "one", "active": true });
    assert_eq!(phone.json("focus", focus).0, 404);

    assert!(receiver.revoke(&phone.id).unwrap());
    assert!(receiver.phones().unwrap().is_empty());
    assert_eq!(phone.capture(&png(), "image/png", None), 401);
}

#[test]
fn a_paired_phone_answers_a_waiting_claude_code_request() {
    let dir = tempdir().unwrap();
    let sessions = Index::open(dir.path()).unwrap();
    let receiver = Receiver::start(Options {
        profile: dir.path().join("phone-inbox"),
        host: IpAddr::V4(Ipv4Addr::LOCALHOST),
        port: 0,
        name: "Sid's laptop".into(),
        keys: Arc::new(MemoryKeys::default()),
        saved: Arc::new(|_: Saved| {}),
        approvals: Some(Index::open(dir.path()).unwrap()),
    })
    .unwrap();
    let mut phone = PinnedPhone::new(&receiver.invite("Sid's iPhone").unwrap().link);
    assert_eq!(phone.pair().0, 201);

    let (status, off) = phone.json("approvals", json!({}));
    assert_eq!(
        (status, &off["enabled"], &off["approvals"]),
        (200, &json!(false), &json!([]))
    );
    sessions.enable(Source::Claude, true).unwrap();
    sessions.set_hook(Source::Claude, true).unwrap();
    sessions.set_approvals(true).unwrap();
    let (_, on) = phone.json("approvals", json!({}));
    let now = on["now"].as_i64().unwrap();
    assert_eq!((&on["enabled"], &on["approvals"]), (&json!(true), &json!([])));

    // Recorded the way Pip's Claude Code hook records it.
    let db = Connection::open(dir.path().join("coding-sessions.sqlite3")).unwrap();
    db.execute(
        "INSERT INTO approvals(id,session,project,tool,detail,risk,asked,expires)
         VALUES('3sXvYbP0VQ6nH1m9cW2aKe8u','00000000-0000-4000-8000-000000000001','pip','Bash','cargo test -p pip-link','high',?1,?1+90)",
        [now],
    )
    .unwrap();
    let (status, list) = phone.json("approvals", json!({}));
    assert_eq!(status, 200);
    assert_eq!(
        list["approvals"],
        json!([{
            "id": "3sXvYbP0VQ6nH1m9cW2aKe8u",
            "project": "pip",
            "title": "",
            "tool": "Bash",
            "detail": "cargo test -p pip-link",
            "risk": "high",
            "expires": now + 90
        }])
    );

    let id = "3sXvYbP0VQ6nH1m9cW2aKe8u";
    assert_eq!(phone.json("approve", json!({ "id": id })).0, 400);
    assert_eq!(phone.json("approve", json!({ "id": id, "allow": "yes" })).0, 400);
    assert_eq!(
        phone.json("approve", json!({ "id": id, "allow": true })),
        (200, json!({ "answered": true }))
    );
    let (status, again) = phone.json("approve", json!({ "id": id, "allow": false }));
    assert_eq!(
        (status, again["error"].as_str().unwrap()),
        (410, "This request was already answered or has expired.")
    );
    let decision: String = db
        .query_row("SELECT decision FROM approvals", [], |r| r.get(0))
        .unwrap();
    assert_eq!(decision, "allow");

    let stranger = PinnedPhone {
        token: "not-a-token".into(),
        ..PinnedPhone::new(&receiver.invite("Someone else").unwrap().link)
    };
    assert_eq!(stranger.json("approvals", json!({})).0, 401);
    assert_eq!(stranger.json("approve", json!({ "id": id, "allow": true })).0, 401);
    assert!(receiver.revoke(&phone.id).unwrap());
    assert_eq!(phone.json("approvals", json!({})).0, 401);
}

#[test]
fn a_laptop_pairs_at_most_three_phones() {
    let dir = tempdir().unwrap();
    let keys = Arc::new(MemoryKeys::default());
    let receiver = start(&dir.path().join("phone-inbox"), keys);
    let late = receiver.invite("Fourth phone").unwrap();
    for name in ["One", "Two", "Three"] {
        let link = receiver.invite(name).unwrap().link;
        assert_eq!(PinnedPhone::new(&link).pair().0, 201);
    }
    let refused = receiver.invite("Four").unwrap_err();
    assert!(refused.contains("three"), "{refused}");
    assert_eq!(PinnedPhone::new(&late.link).pair().0, 409);
    let phones = receiver.phones().unwrap();
    let names: Vec<_> = phones.iter().map(|p| p.name.as_str()).collect();
    assert_eq!(names, ["One", "Two", "Three"]);
    assert!(receiver.revoke(&phones[0].id).unwrap());
    let link = receiver.invite("Replacement").unwrap().link;
    assert_eq!(PinnedPhone::new(&link).pair().0, 201);
}

#[test]
fn the_laptop_keeps_its_certificate_and_a_new_one_ends_old_pairings() {
    let dir = tempdir().unwrap();
    let profile = dir.path().join("phone-inbox");
    let keys = Arc::new(MemoryKeys::default());
    let receiver = start(&profile, keys.clone());
    let mut phone = PinnedPhone::new(&receiver.invite("Phone").unwrap().link);
    assert_eq!(phone.pair().0, 201);
    let port = receiver.port();
    drop(receiver);
    let address = (Ipv4Addr::LOCALHOST, port).into();
    assert!(
        TcpStream::connect_timeout(&address, Duration::from_secs(2)).is_err(),
        "the receiver kept listening after it stopped"
    );

    let receiver = start(&profile, keys);
    assert_eq!(receiver.fingerprint(), phone.fingerprint);
    phone.port = receiver.port();
    assert_eq!(phone.capture(&png(), "image/png", None), 201);
    drop(receiver);

    // A laptop that lost its key can't prove it is the paired laptop, so its phones pair again.
    let receiver = start(&profile, Arc::new(MemoryKeys::default()));
    assert_ne!(receiver.fingerprint(), phone.fingerprint);
    assert!(receiver.phones().unwrap().is_empty());
}

#[test]
fn the_certificate_fits_in_windows_credential_manager() {
    let dir = tempdir().unwrap();
    let keys = Arc::new(MemoryKeys::default());
    Receiver::start(Options {
        profile: dir.path().join("phone-inbox"),
        host: IpAddr::V4(Ipv4Addr::LOCALHOST),
        port: 0,
        name: "N".repeat(64),
        keys: keys.clone(),
        saved: Arc::new(|_: Saved| {}),
        approvals: None,
    })
    .unwrap();
    // Credential Manager keeps 2,560 bytes, 1,280 UTF-16 characters. A LAN address adds 8.
    let stored = keys.load().unwrap().unwrap();
    assert!(
        stored.encode_utf16().count() + 8 <= 1280,
        "{} characters",
        stored.len()
    );
}

#[test]
fn closing_the_desk_connection_stops_the_receiver() {
    let dir = tempdir().unwrap();
    let mut helper = Command::new(env!("CARGO_BIN_EXE_pip-link"))
        .arg("--profile")
        .arg(dir.path().join("phone-inbox"))
        .args(["--host", "127.0.0.1", "--port", "0"])
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()
        .unwrap();
    let mut input = helper.stdin.take().unwrap();
    let mut output = BufReader::new(helper.stdout.take().unwrap());
    let mut ask = |request: Option<Value>| -> Value {
        if let Some(request) = request {
            writeln!(input, "{request}").unwrap();
            input.flush().unwrap();
        }
        let mut line = String::new();
        output.read_line(&mut line).unwrap();
        serde_json::from_str(&line).unwrap()
    };
    let ready = ask(None);
    assert_eq!(ready["ready"], true);
    let url = ready["url"].as_str().unwrap();
    assert!(url.starts_with("https://127.0.0.1:"), "{ready}");
    let invite = ask(Some(json!({ "invite": "Desk phone" })));
    let mut phone = PinnedPhone::new(invite["invite"]["link"].as_str().unwrap());
    assert_eq!(phone.fingerprint, ready["fingerprint"]);
    assert_eq!(phone.pair().0, 201);
    let devices = ask(Some(json!({ "devices": true })))["devices"].clone();
    assert_eq!(devices[0]["name"], "Desk phone");
    let remaining = ask(Some(json!({ "revoke": phone.id })));
    assert_eq!(remaining["devices"], json!([]));
    assert!(ask(Some(json!({ "unknown": 1 })))["error"].is_string());
    drop(input);
    assert!(helper.wait().unwrap().success());
    let address = (Ipv4Addr::LOCALHOST, phone.port).into();
    assert!(TcpStream::connect_timeout(&address, Duration::from_secs(2)).is_err());
}
