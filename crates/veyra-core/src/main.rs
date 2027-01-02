use serde_json::{Value, json};
use std::{
    cell::Cell,
    collections::VecDeque,
    io::{self, BufRead, Read, Write},
    net::{IpAddr, SocketAddr, TcpListener, TcpStream},
    path::{Path, PathBuf},
    rc::Rc,
    sync::{
        Arc, Condvar, Mutex,
        atomic::{AtomicBool, Ordering},
    },
    thread,
    time::{Duration, Instant},
};
use veyra_core::{protocol::OpenResult, receiver::Receiver, security};

const MAX_CONNECTIONS: usize = 8;
const IO_TIMEOUT: Duration = Duration::from_secs(15);
const FRAME_TIMEOUT: Duration = Duration::from_secs(40);

fn emit(event: Value) {
    let mut stdout = io::stdout().lock();
    let _ = writeln!(stdout, "{event}").and_then(|()| stdout.flush());
}

fn main() {
    if let Err(error) = run() {
        eprintln!("Veyra: {error}");
        std::process::exit(1);
    }
}

fn run() -> io::Result<()> {
    let mut args = std::env::args_os().skip(1);
    let usage =
        || io::Error::other("Usage: veyra daemon STATE_DIR RECEIVE_DIR BIND_ADDRESS MAX_FILE_MIB");
    let state = PathBuf::from(args.next().ok_or_else(usage)?);
    let inbox = PathBuf::from(args.next().ok_or_else(usage)?);
    let bind: SocketAddr = args
        .next()
        .and_then(|a| a.into_string().ok())
        .and_then(|a| a.parse().ok())
        .ok_or_else(usage)?;
    let limit: u64 = args
        .next()
        .and_then(|a| a.into_string().ok())
        .and_then(|a| a.parse().ok())
        .ok_or_else(usage)?;
    if args.next().is_some()
        || !inbox.is_absolute()
        || !state.is_absolute()
        || !(1..=16384).contains(&limit)
    {
        return Err(usage());
    }
    security::private_dir(&state)?;
    let _state_lock = lock(&state.join("receiver.lock"))?;
    let (tls, fingerprint) = security::identity(&state)?;
    if !inbox.exists() {
        security::private_dir(&inbox)?;
    }
    let inbox = inbox.canonicalize()?;
    let staging = inbox.join(".veyra-partials");
    security::private_dir(&staging)?;
    let _inbox_lock = lock(&staging.join("receiver.lock"))?;
    let receiver = Arc::new(Receiver::new(
        &state,
        inbox,
        fingerprint.clone(),
        limit * 1024 * 1024,
    )?);
    let listener = match TcpListener::bind(bind) {
        Ok(listener) => listener,
        Err(error)
            if cfg!(windows)
                && bind.is_ipv6()
                && bind.ip().is_unspecified()
                && matches!(error.raw_os_error(), Some(10047 | 10049)) =>
        {
            TcpListener::bind(("0.0.0.0", bind.port()))?
        }
        Err(error) => return Err(error),
    };
    let address = listener.local_addr()?;
    let mut listeners = Vec::with_capacity(2);
    listeners.push(listener);
    if cfg!(windows) && address.is_ipv6() && address.ip().is_unspecified() {
        listeners.push(TcpListener::bind(("0.0.0.0", address.port()))?);
    }
    for listener in &listeners {
        listener.set_nonblocking(true)?;
    }
    let running = Arc::new(AtomicBool::new(true));
    let active = Arc::new(Mutex::new(Vec::<IpAddr>::new()));
    let openings = Arc::new(Openings::default());
    let control_openings = openings.clone();
    let control_running = running.clone();
    let control_receiver = receiver.clone();
    emit(json!({"type": "ready", "address": address.to_string(), "fingerprint": fingerprint}));
    thread::spawn(move || {
        for line in io::stdin().lock().lines().map_while(Result::ok) {
            if let Ok(command) = serde_json::from_str::<Value>(&line) {
                let result = match command["type"].as_str() {
                    Some("invite") => control_receiver
                        .invite()
                        .map(|code| json!({"type": "invite", "code": code})),
                    Some("peers") => control_receiver
                        .peers()
                        .map(|peers| json!({"type": "peers", "peers": peers})),
                    Some("revoke") => control_receiver
                        .revoke(command["device"].as_str().unwrap_or_default())
                        .map(|()| json!({"type": "peers_changed"})),
                    Some("open_result") => {
                        if let (Some(id), Ok(status)) = (
                            command["id"].as_str(),
                            serde_json::from_value::<OpenResult>(command["status"].clone()),
                        ) {
                            control_openings.update(id, status);
                        }
                        continue;
                    }
                    Some("stop") => break,
                    _ => continue,
                };
                emit(result.unwrap_or_else(|_| json!({"type": "control_error"})));
            }
        }
        control_running.store(false, Ordering::Relaxed);
    });

    while running.load(Ordering::Relaxed) {
        let mut idle = true;
        for listener in &listeners {
            match listener.accept() {
                Ok((socket, address)) => {
                    idle = false;
                    let ip = address.ip();
                    let mut peers = active.lock().unwrap();
                    if peers.len() >= MAX_CONNECTIONS
                        || peers.iter().filter(|&&existing| existing == ip).count() >= 2
                    {
                        continue;
                    }
                    peers.push(ip);
                    drop(peers);
                    let active = active.clone();
                    let receiver = receiver.clone();
                    let tls = tls.clone();
                    let openings = openings.clone();
                    thread::spawn(move || {
                        let _slot = Slot { active, ip };
                        let _ = serve(socket, tls, &receiver, &openings);
                    });
                }
                Err(error) if error.kind() == io::ErrorKind::WouldBlock => {}
                Err(error) => return Err(error),
            }
        }
        if idle {
            thread::sleep(Duration::from_millis(25));
        }
    }
    Ok(())
}

fn lock(path: &Path) -> io::Result<std::fs::File> {
    let file = veyra_core::private_file()
        .read(true)
        .write(true)
        .create(true)
        .truncate(false)
        .open(path)?;
    file.try_lock()
        .map_err(|error| io::Error::other(format!("receiver state is locked: {error}")))?;
    Ok(file)
}

struct Slot {
    active: Arc<Mutex<Vec<IpAddr>>>,
    ip: IpAddr,
}

impl Drop for Slot {
    fn drop(&mut self) {
        let mut peers = self.active.lock().unwrap();
        if let Some(index) = peers.iter().position(|ip| *ip == self.ip) {
            peers.swap_remove(index);
        }
    }
}

#[derive(Default)]
struct Openings {
    statuses: Mutex<VecDeque<(String, OpenResult)>>,
    changed: Condvar,
}

impl Openings {
    fn register(&self, id: &str) {
        let mut entries = self.statuses.lock().unwrap();
        if entries.len() >= 1024 {
            entries.pop_front();
        }
        entries.push_back((id.to_owned(), OpenResult::Pending));
    }

    fn update(&self, id: &str, status: OpenResult) {
        let mut entries = self.statuses.lock().unwrap();
        if let Some((_, previous)) = entries.iter_mut().find(|(key, _)| key == id)
            && *previous == OpenResult::Pending
        {
            *previous = status;
            self.changed.notify_all();
        }
    }

    fn query(&self, id: &str) -> OpenResult {
        let status = |entries: &VecDeque<(String, OpenResult)>| {
            entries
                .iter()
                .find(|(key, _)| key == id)
                .map_or(OpenResult::Unknown, |(_, status)| *status)
        };
        let entries = self.statuses.lock().unwrap();
        let (entries, _) = self
            .changed
            .wait_timeout_while(entries, Duration::from_secs(2), |entries| {
                status(entries) == OpenResult::Pending
            })
            .unwrap();
        status(&entries)
    }
}

fn serve(
    socket: TcpStream,
    tls: Arc<rustls::ServerConfig>,
    receiver: &Receiver,
    openings: &Openings,
) -> io::Result<()> {
    // Winsock inherits nonblocking mode from the listener. TLS uses timed blocking I/O.
    socket.set_nonblocking(false)?;
    socket.set_nodelay(true)?;
    let deadline = Rc::new(Cell::new(Instant::now() + IO_TIMEOUT));
    let end = Instant::now() + Duration::from_secs(7200);
    let mut net = TimedSocket {
        socket,
        deadline: deadline.clone(),
    };
    let mut connection = rustls::ServerConnection::new(tls).map_err(io::Error::other)?;
    while connection.is_handshaking() {
        connection.complete_io(&mut net)?;
    }
    let mut stream = Frames {
        tls: rustls::StreamOwned::new(connection, net),
        deadline,
        end,
    };
    stream.advance();
    let progress_at = Cell::new(None::<Instant>);
    let result = receiver.session_with_open_status(
        &mut stream,
        |event| {
            if matches!(event["type"].as_str(), Some("url" | "file"))
                && let Some(id) = event["id"].as_str()
            {
                openings.register(id);
            }
            let now = Instant::now();
            if event["type"] != "progress"
                || progress_at
                    .get()
                    .is_none_or(|last| now - last >= Duration::from_millis(100))
                || event["offset"] == event["size"]
            {
                emit(event);
                progress_at.set(Some(now));
            }
        },
        Some(&|id| openings.query(id)),
    );
    stream.tls.conn.send_close_notify();
    let _ = stream.tls.flush();
    result
}

struct TimedSocket {
    socket: TcpStream,
    deadline: Rc<Cell<Instant>>,
}

impl TimedSocket {
    fn remaining(&self) -> io::Result<Duration> {
        let remaining = self
            .deadline
            .get()
            .saturating_duration_since(Instant::now());
        if remaining.is_zero() {
            return Err(io::Error::new(io::ErrorKind::TimedOut, "protocol deadline"));
        }
        Ok(remaining.min(IO_TIMEOUT))
    }
}

impl Read for TimedSocket {
    fn read(&mut self, buffer: &mut [u8]) -> io::Result<usize> {
        self.socket.set_read_timeout(Some(self.remaining()?))?;
        self.socket.read(buffer)
    }
}

impl Write for TimedSocket {
    fn write(&mut self, buffer: &[u8]) -> io::Result<usize> {
        self.socket.set_write_timeout(Some(self.remaining()?))?;
        self.socket.write(buffer)
    }

    fn flush(&mut self) -> io::Result<()> {
        self.socket.flush()
    }
}

struct Frames {
    tls: rustls::StreamOwned<rustls::ServerConnection, TimedSocket>,
    deadline: Rc<Cell<Instant>>,
    end: Instant,
}

impl Frames {
    fn advance(&self) {
        self.deadline
            .set((Instant::now() + FRAME_TIMEOUT).min(self.end));
    }
}

impl Read for Frames {
    fn read(&mut self, buffer: &mut [u8]) -> io::Result<usize> {
        self.tls.sock.remaining()?;
        self.tls.read(buffer)
    }
}

impl Write for Frames {
    fn write(&mut self, buffer: &[u8]) -> io::Result<usize> {
        self.tls.sock.remaining()?;
        self.tls.write(buffer)
    }

    fn flush(&mut self) -> io::Result<()> {
        self.tls.flush()?;
        self.advance();
        Ok(())
    }
}
