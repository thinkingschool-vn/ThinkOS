//! An MCP server on a socket that answers from a script and keeps what it was asked.

use std::{
    collections::HashMap,
    net::SocketAddr,
    sync::{
        Arc, Mutex,
        atomic::{AtomicUsize, Ordering},
    },
    time::Duration,
};

use serde_json::{Value, json};
use tokio::{
    io::{AsyncBufReadExt, AsyncReadExt, AsyncWriteExt, BufReader},
    net::{TcpListener, TcpSocket, TcpStream},
    task::JoinSet,
    time::sleep,
};

#[derive(Debug, Clone)]
pub struct Request {
    pub headers: HashMap<String, String>,
    pub body: Value,
}

impl Request {
    pub fn method(&self) -> &str {
        self.body["method"].as_str().unwrap()
    }
}

pub enum Act {
    /// Status line, extra headers and body; the length is added.
    Answer(u16, &'static str, String),
    /// Sent as it is, and the connection stays open.
    Stream(String),
    /// Parts with a pause before each, then as [`Act::Stream`].
    Drip(Duration, Vec<String>),
    Hang,
    Close,
}

type Script = Arc<dyn Fn(&Request, usize) -> Act + Send + Sync>;

pub struct Server {
    pub url: String,
    address: SocketAddr,
    seen: Arc<Mutex<Vec<Request>>>,
    left: Arc<AtomicUsize>,
    // Dropped with the server, and every connection with it.
    _tasks: JoinSet<()>,
}

impl Server {
    /// `script` gets each request and its place in the order of all of them, from 0.
    pub async fn start(script: impl Fn(&Request, usize) -> Act + Send + Sync + 'static) -> Self {
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let address = listener.local_addr().unwrap();
        let url = format!("http://{address}/mcp?key=hunter2");
        let seen = Arc::new(Mutex::new(Vec::new()));
        let mut tasks = JoinSet::new();
        let (script, kept): (Script, _) = (Arc::new(script), seen.clone());
        let left = Arc::new(AtomicUsize::new(0));
        let counter = left.clone();
        tasks.spawn(async move {
            let mut connections = JoinSet::new();
            while let Ok((stream, _)) = listener.accept().await {
                connections.spawn(talk(stream, script.clone(), kept.clone(), counter.clone()));
            }
        });
        Self {
            url,
            address,
            seen,
            left,
            _tasks: tasks,
        }
    }

    /// Ends the server and keeps its port: bound but not listening, so that no other test gets it.
    pub async fn leave(self) -> TcpSocket {
        let address = self.address;
        drop(self);
        loop {
            let socket = TcpSocket::new_v4().unwrap();
            // Connections that just ended hold the port for a minute otherwise.
            #[cfg(unix)]
            socket.set_reuseaddr(true).unwrap();
            if socket.bind(address).is_ok() {
                return socket;
            }
            sleep(Duration::from_millis(5)).await;
        }
    }

    /// Callers that hung up without the answer to their request.
    pub fn left(&self) -> usize {
        self.left.load(Ordering::Relaxed)
    }

    pub fn seen(&self) -> Vec<Request> {
        self.seen.lock().unwrap().clone()
    }

    pub fn methods(&self) -> Vec<String> {
        self.seen()
            .iter()
            .map(|request| request.method().to_owned())
            .collect()
    }
}

async fn talk(
    stream: TcpStream,
    script: Script,
    seen: Arc<Mutex<Vec<Request>>>,
    left: Arc<AtomicUsize>,
) {
    let mut stream = BufReader::new(stream);
    while let Some(request) = read(&mut stream).await {
        let place = {
            let mut seen = seen.lock().unwrap();
            seen.push(request.clone());
            seen.len() - 1
        };
        let raw = match script(&request, place) {
            Act::Answer(status, headers, body) => {
                format!(
                    "HTTP/1.1 {status} X\r\n{headers}Content-Length: {}\r\n\r\n{body}",
                    body.len()
                )
            }
            Act::Stream(raw) => raw,
            Act::Drip(pause, parts) => {
                for part in parts {
                    sleep(pause).await;
                    stream.write_all(part.as_bytes()).await.unwrap();
                }
                String::new()
            }
            Act::Hang => {
                if stream.read_u8().await.is_err() {
                    left.fetch_add(1, Ordering::Relaxed);
                }
                return;
            }
            Act::Close => return,
        };
        stream.write_all(raw.as_bytes()).await.unwrap();
    }
}

async fn read(stream: &mut BufReader<TcpStream>) -> Option<Request> {
    let mut headers = HashMap::new();
    loop {
        let mut line = String::new();
        if stream.read_line(&mut line).await.ok()? == 0 {
            return None;
        }
        if line.trim().is_empty() {
            break;
        }
        if let Some((name, value)) = line.split_once(": ") {
            headers.insert(name.to_lowercase(), value.trim().to_owned());
        }
    }
    let mut body = vec![0; headers.get("content-length")?.parse().ok()?];
    stream.read_exact(&mut body).await.ok()?;
    Some(Request {
        headers,
        body: serde_json::from_slice(&body).unwrap(),
    })
}

pub fn answer(headers: &'static str, request: &Request, result: Value) -> Act {
    let body = json!({"jsonrpc": "2.0", "id": request.body["id"], "result": result});
    Act::Answer(200, headers, body.to_string())
}

/// A server that does what it should: session `s1`, `tools/list` and `tools/call`.
pub fn good(request: &Request) -> Act {
    match request.method() {
        "initialize" => answer(
            "Mcp-Session-Id: s1\r\nContent-Type: application/json\r\n",
            request,
            json!({"ok": 1}),
        ),
        "notifications/initialized" => Act::Answer(202, "", String::new()),
        "tools/list" => answer("", request, json!({"tools": []})),
        _ => answer("", request, request.body["params"]["arguments"].clone()),
    }
}
