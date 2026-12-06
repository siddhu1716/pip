use serde_json::Value;
use tauri::ipc::Channel;

const INVALID: &str = "The model returned an invalid reply.";
const INTERRUPTED: &str = "The model reply was interrupted.";
const LIMIT: &str = "The reply exceeded Pip’s response limit.";

#[derive(Default)]
struct Events {
    line: Vec<u8>,
    data: String,
    answer: String,
    chars: usize,
    received: usize,
    done: bool,
}

impl Events {
    fn feed(
        &mut self,
        bytes: &[u8],
        emit: &mut impl FnMut(&str) -> Result<(), String>,
    ) -> Result<(), String> {
        self.received += bytes.len();
        if self.received > 65536 {
            return Err(LIMIT.into());
        }
        for &byte in bytes {
            if byte != b'\n' {
                self.line.push(byte);
                continue;
            }
            let line = std::str::from_utf8(&self.line)
                .map_err(|_| INVALID)?
                .trim_end_matches('\r');
            if line.is_empty() {
                self.event(emit)?;
                if self.done {
                    break;
                }
            } else if let Some(data) = line.strip_prefix("data:") {
                if !self.data.is_empty() {
                    self.data.push('\n');
                }
                self.data.push_str(data.strip_prefix(' ').unwrap_or(data));
            }
            self.line.clear();
        }
        Ok(())
    }

    fn event(&mut self, emit: &mut impl FnMut(&str) -> Result<(), String>) -> Result<(), String> {
        let data = std::mem::take(&mut self.data);
        if data.is_empty() {
            return Ok(());
        }
        if data.trim() == "[DONE]" {
            self.done = true;
            return Ok(());
        }
        let frame: Value = serde_json::from_str(&data).map_err(|_| INVALID)?;
        if frame.get("error").is_some() || !frame["choices"].is_array() {
            return Err(INTERRUPTED.into());
        }
        if let Some(text) = frame["choices"][0]["delta"]["content"].as_str() {
            self.chars += text.chars().count();
            if self.chars > 4000 {
                return Err(LIMIT.into());
            }
            self.answer.push_str(text);
            if !text.is_empty() {
                emit(text)?;
            }
        }
        Ok(())
    }

    fn finish(self) -> Result<String, String> {
        if !self.done {
            return Err(INTERRUPTED.into());
        }
        let answer = self.answer.trim();
        if answer.is_empty() {
            return Err("The model returned no usable answer.".into());
        }
        Ok(answer.to_owned())
    }
}

pub async fn read_answer(
    mut response: reqwest::Response,
    on_delta: Option<Channel<String>>,
) -> Result<String, String> {
    let is_stream = response
        .headers()
        .get(reqwest::header::CONTENT_TYPE)
        .and_then(|v| v.to_str().ok())
        .is_some_and(|v| {
            v.split(';')
                .next()
                .unwrap_or("")
                .trim()
                .eq_ignore_ascii_case("text/event-stream")
        });
    if let Some(channel) = on_delta.filter(|_| is_stream) {
        let mut events = Events::default();
        while !events.done {
            let Some(chunk) = response.chunk().await.map_err(|_| INTERRUPTED)? else {
                break;
            };
            events.feed(&chunk, &mut |delta| {
                channel
                    .send(delta.to_owned())
                    .map_err(|_| INTERRUPTED.to_owned())
            })?;
        }
        return events.finish();
    }
    let json = crate::assistant_setup::bounded_json(response).await?;
    json["choices"][0]["message"]["content"]
        .as_str()
        .map(str::trim)
        .filter(|s| !s.is_empty() && s.chars().count() <= 4000)
        .map(str::to_owned)
        .ok_or_else(|| "The model returned no usable answer.".into())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{
        io::{BufRead, BufReader, Write},
        net::TcpListener,
        sync::mpsc,
        time::Duration,
    };

    #[test]
    fn first_channel_message_arrives_while_provider_is_waiting_to_finish() {
        let listener = TcpListener::bind(("127.0.0.1", 0)).unwrap();
        let address = listener.local_addr().unwrap();
        let (seen, acknowledgment) = mpsc::channel();
        let provider = std::thread::spawn(move || {
            let (mut socket, _) = listener.accept().unwrap();
            let mut lines = BufReader::new(socket.try_clone().unwrap()).lines();
            while !lines.next().unwrap().unwrap().is_empty() {}
            socket.write_all(b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream; charset=utf-8\r\nConnection: close\r\n\r\ndata: {\"choices\":[{\"delta\":{\"content\":\"First. \"}}]}\n\n").unwrap();
            assert_eq!(
                acknowledgment.recv_timeout(Duration::from_secs(5)).unwrap(),
                "First. "
            );
            socket.write_all(b"data: {\"choices\":[{\"delta\":{\"content\":\"Last.\"}}]}\n\ndata: [DONE]\n\n").unwrap();
        });
        let channel = Channel::new(move |body| {
            let text: String = body.deserialize()?;
            let _ = seen.send(text);
            Ok(())
        });
        let answer = tauri::async_runtime::block_on(async {
            let response = reqwest::Client::builder()
                .no_proxy()
                .timeout(Duration::from_secs(10))
                .build()
                .unwrap()
                .get(format!("http://{address}/"))
                .send()
                .await
                .unwrap();
            read_answer(response, Some(channel)).await.unwrap()
        });
        provider.join().unwrap();
        assert_eq!(answer, "First. Last.");
    }

    #[test]
    fn fragmented_utf8_keepalives_and_private_fields() {
        let wire = ": ping\r\n\r\ndata: {\"choices\":[{\"delta\":{\"reasoning_content\":\"private\"}}]}\r\n\r\ndata: {\"choices\":[{\"delta\":{\"content\":\"sí。😊\"}}]}\n\ndata: [DONE]\n\n";
        let mut events = Events::default();
        let mut visible = Vec::new();
        for b in wire.as_bytes() {
            events
                .feed(&[*b], &mut |s| {
                    visible.push(s.to_owned());
                    Ok(())
                })
                .unwrap();
        }
        assert_eq!(visible, ["sí。😊"]);
        assert_eq!(events.finish().unwrap(), "sí。😊");
    }

    #[test]
    fn disconnect_error_and_size_limit_do_not_finish_a_reply() {
        let mut events = Events::default();
        events
            .feed(
                b"data: {\"choices\":[{\"delta\":{\"content\":\"Partial.\"}}]}\n\n",
                &mut |_| Ok(()),
            )
            .unwrap();
        assert!(events.finish().is_err());
        for frame in [b"data: {\"error\":{}}\n\n".to_vec(), vec![0; 65537]] {
            assert!(Events::default().feed(&frame, &mut |_| Ok(())).is_err());
        }
    }
}
