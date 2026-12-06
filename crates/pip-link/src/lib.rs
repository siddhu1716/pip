//! Pip Desk's receiver for phones paired on the local network. It serves the phone apps'
//! pairing, capture, search and approval contract over HTTPS with a pinned certificate, and
//! saves each capture into the phone library with the rules of the Python transports.
mod devices;
mod http;
mod identity;

pub use devices::Phone;
pub use pip_core::migration::phone::Saved;

use base64::{
    engine::general_purpose::{STANDARD, URL_SAFE_NO_PAD},
    Engine,
};
use devices::{Devices, Paired, Peer};
use http::{Failure, Request};
use pip_core::{
    migration::phone::{Capture, PhoneInbox},
    sessions::Index,
    LibraryError,
};
use rustls::{ServerConfig, ServerConnection, StreamOwned};
use serde::Serialize;
use serde_json::{json, Map, Value};
use std::{
    fs,
    io::{self, Read, Write},
    net::{IpAddr, Ipv4Addr, SocketAddr, TcpListener, TcpStream, UdpSocket},
    path::PathBuf,
    sync::{
        atomic::{AtomicBool, AtomicUsize, Ordering},
        Arc, Mutex,
    },
    thread::{self, JoinHandle},
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};

/// The port the phone apps expect Pip Desk on.
pub const PORT: u16 = 47634;
const FEATURES: [&str; 3] = ["capture", "search", "approve"];
const INVITE_SECONDS: u64 = 300;
const TIMEOUT: Duration = Duration::from_secs(30);
/// A phone sends its request as soon as it connects.
const HEAD_TIME: Duration = Duration::from_secs(30);
/// Long enough for a 64 MB clip over slow Wi-Fi.
const BODY_TIME: Duration = Duration::from_secs(600);
const CONNECTIONS: usize = 32;
const ORIGIN: &str = "Phone app";
const INVALID: &str = "Invalid request. Check the item and try again.";
const UNAVAILABLE: &str = "Pip could not complete that action.";

/// Where the receiver keeps its private key. Pip Desk uses Credential Manager or Keychain.
pub trait KeyStore: Send + Sync {
    fn load(&self) -> Result<Option<String>, String>;
    fn save(&self, secret: &str) -> Result<(), String>;
}

/// Keeps the key for the life of this process, for tests and the command-line receiver.
#[derive(Default)]
pub struct MemoryKeys(Mutex<Option<String>>);

impl KeyStore for MemoryKeys {
    fn load(&self) -> Result<Option<String>, String> {
        Ok(self.0.lock().map_err(|_| UNAVAILABLE)?.clone())
    }

    fn save(&self, secret: &str) -> Result<(), String> {
        *self.0.lock().map_err(|_| UNAVAILABLE)? = Some(secret.to_owned());
        Ok(())
    }
}

pub struct Options {
    /// The phone library folder in the Desk profile.
    pub profile: PathBuf,
    pub host: IpAddr,
    pub port: u16,
    /// The laptop name that phones show once paired.
    pub name: String,
    pub keys: Arc<dyn KeyStore>,
    /// Runs on a request thread after each capture is saved.
    pub saved: Arc<dyn Fn(Saved) + Send + Sync>,
    /// The Desk's coding-session index, where Claude Code permission requests wait for a phone.
    pub approvals: Option<Index>,
}

/// A pairing link for one phone. Its code works once, within five minutes.
#[derive(Clone, Debug, Serialize)]
pub struct Invite {
    pub link: String,
    pub expires: i64,
}

struct Shared {
    inbox: Arc<PhoneInbox>,
    devices: Devices,
    saved: Arc<dyn Fn(Saved) + Send + Sync>,
    approvals: Option<Index>,
    tls: Arc<ServerConfig>,
    active: AtomicUsize,
}

pub struct Receiver {
    shared: Arc<Shared>,
    url: String,
    address: SocketAddr,
    fingerprint: String,
    name: String,
    stopping: Arc<AtomicBool>,
    listener: Option<JoinHandle<()>>,
}

impl Receiver {
    /// Starts receiving. It stops when dropped.
    pub fn start(options: Options) -> Result<Self, String> {
        let inbox = Arc::new(PhoneInbox::open(&options.profile).map_err(|e| e.to_string())?);
        let devices = Devices::open(inbox.clone()).map_err(|e| e.to_string())?;
        let identity = identity::load(&*options.keys, &options.name, options.host)?;
        if identity.created {
            devices.forget_all().map_err(|e| e.to_string())?;
            // The Python receiver kept its own certificate and password-protected key here.
            for name in ["endpoint-identity.json", "endpoint-certificate.pem"] {
                let _ = fs::remove_file(options.profile.join(name));
            }
        }
        let listener = TcpListener::bind((options.host, options.port)).map_err(|_| {
            format!(
                "Pip couldn't receive on {}:{}. Another app may be using that port.",
                options.host, options.port
            )
        })?;
        let address = listener.local_addr().map_err(|e| e.to_string())?;
        let shared = Arc::new(Shared {
            inbox,
            devices,
            saved: options.saved,
            approvals: options.approvals,
            tls: identity.tls,
            active: AtomicUsize::new(0),
        });
        let stopping = Arc::new(AtomicBool::new(false));
        let thread = {
            let (shared, stopping) = (shared.clone(), stopping.clone());
            thread::Builder::new()
                .name("Pip phone receiver".into())
                .spawn(move || serve(listener, shared, stopping))
                .map_err(|e| e.to_string())?
        };
        Ok(Self {
            shared,
            url: format!("https://{address}"),
            address,
            fingerprint: identity.fingerprint,
            name: options.name,
            stopping,
            listener: Some(thread),
        })
    }

    pub fn url(&self) -> &str {
        &self.url
    }

    pub fn port(&self) -> u16 {
        self.address.port()
    }

    /// Lowercase hex SHA-256 of the certificate, as the pairing link names it.
    pub fn fingerprint(&self) -> &str {
        &self.fingerprint
    }

    pub fn invite(&self, name: &str) -> Result<Invite, String> {
        // Pairing enforces the limit too. This avoids showing a code that can't work.
        if self.phones()?.len() >= devices::PHONE_LIMIT {
            return Err(devices::LIMIT.into());
        }
        let code = self
            .shared
            .devices
            .invite(name, INVITE_SECONDS as f64)
            .map_err(|e| e.to_string())?;
        let query = [
            ("u", self.url.as_str()),
            ("c", &code),
            ("f", &self.fingerprint),
            ("n", &self.name),
        ]
        .map(|(key, value)| format!("{key}={}", quote_plus(value)))
        .join("&");
        Ok(Invite {
            link: format!("pip://pair?{query}"),
            expires: now() + INVITE_SECONDS as i64,
        })
    }

    pub fn phones(&self) -> Result<Vec<Phone>, String> {
        self.shared.devices.phones().map_err(|e| e.to_string())
    }

    pub fn revoke(&self, id: &str) -> Result<bool, String> {
        self.shared.devices.revoke(id).map_err(|e| e.to_string())
    }
}

impl Drop for Receiver {
    fn drop(&mut self) {
        self.stopping.store(true, Ordering::SeqCst);
        let mut wake = self.address;
        if wake.ip().is_unspecified() {
            wake.set_ip(Ipv4Addr::LOCALHOST.into());
        }
        // Accepting this connection lets the listener see that it should stop.
        let _ = TcpStream::connect_timeout(&wake, Duration::from_secs(2));
        if let Some(thread) = self.listener.take() {
            // A firewall could refuse that connection. Never hold the Desk waiting for it.
            let deadline = Instant::now() + Duration::from_secs(3);
            while !thread.is_finished() && Instant::now() < deadline {
                thread::sleep(Duration::from_millis(10));
            }
            if thread.is_finished() {
                let _ = thread.join();
            }
        }
    }
}

fn now() -> i64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map_or(0, |d| d.as_secs() as i64)
}

/// Python's urllib.parse.quote_plus, which the phone apps already decode.
fn quote_plus(value: &str) -> String {
    let mut quoted = String::with_capacity(value.len());
    for byte in value.bytes() {
        match byte {
            b'A'..=b'Z' | b'a'..=b'z' | b'0'..=b'9' | b'_' | b'.' | b'-' | b'~' => {
                quoted.push(byte as char)
            }
            b' ' => quoted.push('+'),
            _ => quoted.push_str(&format!("%{byte:02X}")),
        }
    }
    quoted
}

/// This laptop's address on its private network. Connecting a UDP socket sends nothing.
pub fn lan_address() -> Option<IpAddr> {
    let probe = UdpSocket::bind((Ipv4Addr::UNSPECIFIED, 0)).ok()?;
    probe.connect((Ipv4Addr::new(192, 0, 2, 1), 9)).ok()?;
    match probe.local_addr().ok()?.ip() {
        IpAddr::V4(address) if address.is_private() => Some(IpAddr::V4(address)),
        _ => None,
    }
}

/// The name that paired phones show for this laptop.
pub fn laptop_name() -> String {
    #[cfg(windows)]
    if let Ok(name) = std::env::var("COMPUTERNAME") {
        if !name.trim().is_empty() {
            return name.trim().to_owned();
        }
    }
    #[cfg(target_os = "macos")]
    if let Ok(output) = std::process::Command::new("/usr/sbin/scutil")
        .args(["--get", "ComputerName"])
        .output()
    {
        let name = String::from_utf8_lossy(&output.stdout).trim().to_owned();
        if output.status.success() && !name.is_empty() {
            return name;
        }
    }
    #[cfg(all(unix, not(target_os = "macos")))]
    if let Ok(name) = fs::read_to_string("/etc/hostname") {
        if !name.trim().is_empty() {
            return name.trim().to_owned();
        }
    }
    "Pip laptop".into()
}

/// ring builds with the compilers the Desk already needs. rustls deprecates its provider only
/// because it lacks post-quantum key exchange, which the pinned local link doesn't depend on.
#[allow(deprecated)]
fn provider() -> rustls::crypto::CryptoProvider {
    rustls::crypto::ring::default_provider()
}

mod random {
    use super::{Engine, LibraryError, URL_SAFE_NO_PAD};

    fn bytes<const N: usize>() -> Result<[u8; N], LibraryError> {
        let mut bytes = [0; N];
        super::provider()
            .secure_random
            .fill(&mut bytes)
            .map_err(|_| LibraryError::Input("This computer couldn't create a pairing secret."))?;
        Ok(bytes)
    }

    /// Python's secrets.token_urlsafe.
    pub fn token<const N: usize>() -> Result<String, LibraryError> {
        Ok(URL_SAFE_NO_PAD.encode(bytes::<N>()?))
    }

    pub fn hex<const N: usize>() -> Result<String, LibraryError> {
        Ok(bytes::<N>()?.iter().map(|b| format!("{b:02x}")).collect())
    }
}

fn serve(listener: TcpListener, shared: Arc<Shared>, stopping: Arc<AtomicBool>) {
    for socket in listener.incoming() {
        if stopping.load(Ordering::SeqCst) {
            break;
        }
        let Ok(socket) = socket else {
            thread::sleep(Duration::from_millis(50));
            continue;
        };
        if shared.active.fetch_add(1, Ordering::SeqCst) >= CONNECTIONS {
            shared.active.fetch_sub(1, Ordering::SeqCst);
            continue;
        }
        let worker = shared.clone();
        let spawned = thread::Builder::new()
            .name("Pip phone request".into())
            .spawn(move || {
                // Negotiate TLS on this connection's thread so a silent client can't hold the listener.
                handle(&worker, socket);
                worker.active.fetch_sub(1, Ordering::SeqCst);
            });
        if spawned.is_err() {
            shared.active.fetch_sub(1, Ordering::SeqCst);
        }
    }
}

/// The socket with an overall deadline. The per-read timeout alone would let a client that
/// trickles bytes, even during the TLS handshake, hold a connection for hours.
struct Timed {
    socket: TcpStream,
    deadline: Instant,
}

impl Read for Timed {
    fn read(&mut self, buf: &mut [u8]) -> io::Result<usize> {
        let left = self.deadline.saturating_duration_since(Instant::now());
        if left.is_zero() {
            return Err(io::ErrorKind::TimedOut.into());
        }
        self.socket.set_read_timeout(Some(left.min(TIMEOUT)))?;
        self.socket.read(buf)
    }
}

impl Write for Timed {
    fn write(&mut self, buf: &[u8]) -> io::Result<usize> {
        self.socket.write(buf)
    }

    fn flush(&mut self) -> io::Result<()> {
        self.socket.flush()
    }
}

fn handle(shared: &Shared, socket: TcpStream) {
    let _ = socket.set_write_timeout(Some(TIMEOUT));
    let _ = socket.set_nodelay(true);
    let Ok(connection) = ServerConnection::new(shared.tls.clone()) else {
        return;
    };
    let socket = Timed {
        socket,
        deadline: Instant::now() + HEAD_TIME,
    };
    let mut stream = StreamOwned::new(connection, socket);
    let Some((status, body)) = answer(shared, &mut stream) else {
        return;
    };
    if http::respond(&mut stream, status, body.to_string().as_bytes()).is_ok() {
        stream.conn.send_close_notify();
        let _ = stream.flush();
    }
}

fn reply(status: u16, message: &str) -> (u16, Value) {
    (status, json!({ "error": message }))
}

fn answer(
    shared: &Shared,
    stream: &mut StreamOwned<ServerConnection, Timed>,
) -> Option<(u16, Value)> {
    let mut request = match http::read_head(stream) {
        Ok(request) => request,
        Err(Failure::Invalid) => return Some(reply(400, INVALID)),
        Err(Failure::Closed) => return None,
    };
    stream.sock.deadline = Instant::now() + BODY_TIME;
    let route = request
        .path
        .split('?')
        .next()
        .unwrap_or_default()
        .to_owned();
    let maximum: u64 = match route.as_str() {
        "/v1/voice" => 2 * 1024 * 1024,
        "/v1/image" => 16 * 1024 * 1024,
        "/v1/capture" => 64 * 1024 * 1024,
        _ => 64000,
    };
    let chunked = request.header("Transfer-Encoding").is_some();
    // A missing length means an empty body, as in the Python receiver.
    let length = match request.header("Content-Length") {
        None => Some(0),
        Some(value) => value.parse::<u64>().ok(),
    };
    let mut refuse = |request: &mut Request, status: u16, message: &str| {
        if let Some(length) = length.filter(|n| !chunked && *n <= maximum) {
            request.discard_body(stream, length);
        }
        Some(reply(status, message))
    };

    if request.method != "POST" {
        return refuse(&mut request, 404, "Unknown page.");
    }
    if let Some(origin) = request.header("Origin") {
        if origin != format!("https://{}", request.header("Host").unwrap_or_default()) {
            return refuse(&mut request, 403, "Cross-origin requests are disabled.");
        }
    }
    let authorization = request.header("Authorization").unwrap_or_default();
    let token = authorization
        .strip_prefix("Bearer ")
        .unwrap_or(authorization)
        .to_owned();
    let peer = if route == "/v1/pair" {
        None
    } else {
        match shared.devices.authenticate(&token) {
            Ok(Some(peer)) => Some(peer),
            Ok(None) => return refuse(&mut request, 401, "Please pair this device."),
            Err(_) => return refuse(&mut request, 503, UNAVAILABLE),
        }
    };
    let feature = match route.as_str() {
        "/v1/capture" | "/v1/save" | "/v1/image" => "capture",
        "/v1/search" => "search",
        "/v1/approvals" | "/v1/approve" => "approve",
        _ => "",
    };
    if !matches!(route.as_str(), "/v1/pair" | "/v1/unpair") && !FEATURES.contains(&feature) {
        return refuse(&mut request, 404, "This laptop doesn't offer that yet.");
    }
    if chunked {
        return Some(reply(411, "Send the item with its length."));
    }
    let Some(length) = length else {
        return Some(reply(400, INVALID));
    };
    if length > maximum {
        return Some(reply(413, "Item is too large."));
    }
    let raw = match request.read_body(stream, length as usize) {
        Ok(raw) => raw,
        Err(Failure::Invalid) => return Some(reply(400, INVALID)),
        Err(Failure::Closed) => return None,
    };
    Some(match (route.as_str(), peer) {
        ("/v1/pair", _) => pair(shared, &raw),
        (_, None) => reply(401, "Please pair this device."),
        ("/v1/unpair", Some(peer)) => match shared.devices.revoke(&peer.id) {
            Ok(_) => (200, json!({ "unpaired": true })),
            Err(_) => reply(503, UNAVAILABLE),
        },
        (_, Some(peer)) if peer.role != "phone" => {
            reply(403, "This action requires a paired phone.")
        }
        ("/v1/search", Some(_)) => search(shared, &raw),
        ("/v1/approvals", Some(_)) => approvals(shared),
        ("/v1/approve", Some(_)) => approve(shared, &raw),
        (route, Some(peer)) => capture(shared, &request, route, &peer, &raw),
    })
}

fn object(raw: &[u8]) -> Option<Map<String, Value>> {
    let value = if raw.is_empty() {
        json!({})
    } else {
        serde_json::from_slice(raw).ok()?
    };
    match value {
        Value::Object(map) => Some(map),
        _ => None,
    }
}

fn pair(shared: &Shared, raw: &[u8]) -> (u16, Value) {
    let Some(data) = object(raw) else {
        return reply(400, INVALID);
    };
    let code = match data.get("code") {
        None => "",
        Some(Value::String(code)) => code,
        Some(_) => return reply(400, INVALID),
    };
    match shared.devices.pair(code) {
        Ok(Paired::Phone(identity)) => (201, json!(identity)),
        Ok(Paired::Expired) => reply(401, "Code expired or already used."),
        Ok(Paired::Full) => reply(409, devices::LIMIT),
        Err(_) => reply(503, UNAVAILABLE),
    }
}

fn search(shared: &Shared, raw: &[u8]) -> (u16, Value) {
    let Some(words) = object(raw).and_then(|data| data.get("query")?.as_str().map(str::to_owned))
    else {
        return reply(400, INVALID);
    };
    if words.trim().is_empty() {
        return reply(400, INVALID);
    }
    match shared.inbox.search(&words, 4) {
        Ok(items) => {
            let found: Vec<_> = items
                .iter()
                .map(|item| shared.inbox.describe(item, 400))
                .collect();
            let result = if found.is_empty() {
                "No matching saves.".to_owned()
            } else {
                found.join("\n\n")
            };
            (200, json!({ "result": result }))
        }
        Err(_) => reply(503, UNAVAILABLE),
    }
}

/// Claude Code permission requests a phone can answer. Asking also tells the hook a phone is watching.
fn approvals(shared: &Shared) -> (u16, Value) {
    let now = now();
    let waiting = match &shared.approvals {
        Some(index) => index.waiting(now),
        None => Ok(None),
    };
    match waiting {
        Ok(found) => (
            200,
            json!({ "enabled": found.is_some(), "now": now, "approvals": found.unwrap_or_default() }),
        ),
        Err(_) => reply(503, UNAVAILABLE),
    }
}

fn approve(shared: &Shared, raw: &[u8]) -> (u16, Value) {
    let data = object(raw).unwrap_or_default();
    let (Some(id), Some(allow)) = (
        data.get("id").and_then(Value::as_str),
        data.get("allow").and_then(Value::as_bool),
    ) else {
        return reply(400, INVALID);
    };
    let answered = match &shared.approvals {
        Some(index) => index.answer(id, allow, now()),
        None => Ok(false),
    };
    match answered {
        Ok(true) => (200, json!({ "answered": true })),
        Ok(false) => reply(410, "This request was already answered or has expired."),
        Err(_) => reply(503, UNAVAILABLE),
    }
}

/// The note a phone attached, base64-encoded so any text fits in a header.
fn note(request: &Request) -> Option<String> {
    let encoded = request.header("X-Pip-Note").unwrap_or_default();
    String::from_utf8(STANDARD.decode(encoded).ok()?).ok()
}

fn capture(
    shared: &Shared,
    request: &Request,
    route: &str,
    peer: &Peer,
    raw: &[u8],
) -> (u16, Value) {
    if request
        .header("X-Pip-Device")
        .is_some_and(|expected| expected != peer.id)
    {
        return reply(409, "Pairing changed. Reopen My Pip before saving.");
    }
    match route {
        "/v1/capture" => {
            let kind = request.header("Content-Type").unwrap_or_default();
            let kind = kind
                .split(';')
                .next()
                .unwrap_or_default()
                .trim()
                .to_ascii_lowercase();
            let (extension, limit) = match kind.as_str() {
                "text/plain" | "text/uri-list" => (".txt", 262144),
                "image/png" => (".png", 16 * 1024 * 1024),
                "image/jpeg" => (".jpg", 16 * 1024 * 1024),
                "video/mp4" => (".mp4", 64 * 1024 * 1024),
                "video/quicktime" => (".mov", 64 * 1024 * 1024),
                _ => {
                    return reply(
                        415,
                        "Share a link, a PNG or JPEG picture, or an MP4 or MOV video.",
                    )
                }
            };
            if raw.len() > limit {
                return reply(413, "Item is too large.");
            }
            match note(request) {
                Some(note) if note.chars().count() <= 8192 => save(shared, raw, extension, &note),
                _ => reply(400, INVALID),
            }
        }
        "/v1/image" => {
            let extension = if raw.starts_with(b"\x89PNG\r\n\x1a\n") {
                ".png"
            } else if raw.starts_with(b"\xff\xd8\xff") {
                ".jpg"
            } else {
                return reply(400, INVALID);
            };
            match note(request) {
                Some(note) => save(shared, raw, extension, &note),
                None => reply(400, INVALID),
            }
        }
        _ => {
            let Some(data) = object(raw) else {
                return reply(400, INVALID);
            };
            let text = data.get("text").and_then(Value::as_str).unwrap_or_default();
            let reason = match data.get("reason") {
                None => "",
                Some(Value::String(reason)) => reason,
                Some(_) => return reply(400, INVALID),
            };
            if text.trim().is_empty() {
                return reply(400, INVALID);
            }
            save(shared, text.as_bytes(), ".txt", reason)
        }
    }
}

fn save(shared: &Shared, raw: &[u8], extension: &str, note: &str) -> (u16, Value) {
    let capture = if extension == ".txt" {
        // Shared text is UTF-8. A leading byte-order mark isn't part of it.
        let Ok(text) = std::str::from_utf8(raw) else {
            return reply(400, INVALID);
        };
        Capture::Text(text.strip_prefix('\u{feff}').unwrap_or(text))
    } else {
        Capture::Media {
            bytes: raw,
            extension,
        }
    };
    match shared.inbox.save(capture, note, ORIGIN) {
        Ok(saved) => {
            (shared.saved)(saved);
            (201, json!({ "saved": true }))
        }
        Err(LibraryError::Input(_) | LibraryError::Migration(_)) => reply(400, INVALID),
        Err(_) => reply(503, UNAVAILABLE),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_client_that_trickles_bytes_is_cut_off_at_the_deadline() {
        let listener = TcpListener::bind((Ipv4Addr::LOCALHOST, 0)).unwrap();
        let address = listener.local_addr().unwrap();
        let sender = thread::spawn(move || {
            let mut phone = TcpStream::connect(address).unwrap();
            // One byte every 20 ms keeps every single read inside its timeout.
            for _ in 0..50 {
                if phone.write_all(b"P").is_err() {
                    break;
                }
                thread::sleep(Duration::from_millis(20));
            }
        });
        let (socket, _) = listener.accept().unwrap();
        let started = Instant::now();
        let mut timed = Timed {
            socket,
            deadline: started + Duration::from_millis(200),
        };
        let mut byte = [0; 1];
        while timed.read(&mut byte).is_ok_and(|n| n > 0) {}
        let held = started.elapsed();
        assert!(held < Duration::from_millis(800), "held for {held:?}");
        drop(timed);
        sender.join().unwrap();
    }
}
