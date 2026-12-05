//! The part of HTTP/1.1 that the phone apps use: one POST with a Content-Length per connection.
use std::io::{self, Read, Write};

const HEAD_LIMIT: usize = 16 * 1024;

pub enum Failure {
    /// The connection closed or timed out. Nobody is waiting for a reply.
    Closed,
    Invalid,
}

pub struct Request {
    pub method: String,
    pub path: String,
    headers: Vec<(String, String)>,
    /// Body bytes that arrived with the head.
    early: Vec<u8>,
}

impl Request {
    pub fn header(&self, name: &str) -> Option<&str> {
        self.headers
            .iter()
            .find(|(key, _)| key.eq_ignore_ascii_case(name))
            .map(|(_, value)| value.as_str())
    }

    pub fn read_body(&mut self, stream: &mut impl Read, length: usize) -> Result<Vec<u8>, Failure> {
        let mut body = std::mem::take(&mut self.early);
        body.truncate(length);
        let missing = (length - body.len()) as u64;
        stream
            .take(missing)
            .read_to_end(&mut body)
            .map_err(|_| Failure::Closed)?;
        if body.len() == length {
            Ok(body)
        } else {
            Err(Failure::Invalid)
        }
    }

    /// Reads and drops a body, so a phone that is still sending receives the reply.
    pub fn discard_body(&mut self, stream: &mut impl Read, length: u64) {
        let held = (self.early.len() as u64).min(length);
        self.early.clear();
        let _ = io::copy(&mut stream.take(length - held), &mut io::sink());
    }
}

pub fn read_head(stream: &mut impl Read) -> Result<Request, Failure> {
    let mut buffer = Vec::with_capacity(4096);
    let mut chunk = [0; 4096];
    loop {
        if !buffer.is_empty() {
            let mut headers = [httparse::EMPTY_HEADER; 64];
            let mut parsed = httparse::Request::new(&mut headers);
            match parsed.parse(&buffer) {
                Ok(httparse::Status::Complete(size)) => {
                    let headers = parsed
                        .headers
                        .iter()
                        .map(|h| {
                            let value = String::from_utf8_lossy(h.value).trim().to_owned();
                            (h.name.to_owned(), value)
                        })
                        .collect();
                    return Ok(Request {
                        method: parsed.method.unwrap_or_default().to_owned(),
                        path: parsed.path.unwrap_or_default().to_owned(),
                        headers,
                        early: buffer[size..].to_vec(),
                    });
                }
                Ok(httparse::Status::Partial) => {}
                Err(_) => return Err(Failure::Invalid),
            }
        }
        if buffer.len() >= HEAD_LIMIT {
            return Err(Failure::Invalid);
        }
        let n = stream.read(&mut chunk).map_err(|_| Failure::Closed)?;
        if n == 0 {
            return Err(Failure::Closed);
        }
        buffer.extend_from_slice(&chunk[..n]);
    }
}

pub fn respond(stream: &mut impl Write, status: u16, body: &[u8]) -> io::Result<()> {
    let reason = match status {
        200 => "OK",
        201 => "Created",
        400 => "Bad Request",
        401 => "Unauthorized",
        403 => "Forbidden",
        404 => "Not Found",
        409 => "Conflict",
        411 => "Length Required",
        413 => "Payload Too Large",
        415 => "Unsupported Media Type",
        _ => "Service Unavailable",
    };
    let head = format!(
        "HTTP/1.1 {status} {reason}\r\nContent-Type: application/json\r\nContent-Length: {}\r\n\
         Cache-Control: no-store\r\nReferrer-Policy: no-referrer\r\nX-Content-Type-Options: nosniff\r\n\
         Content-Security-Policy: default-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'\r\n\
         Connection: close\r\n\r\n",
        body.len()
    );
    stream.write_all(head.as_bytes())?;
    stream.write_all(body)?;
    stream.flush()
}
