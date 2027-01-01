use serde_json::{Value, json};
use std::{
    cell::Cell,
    fs::OpenOptions,
    io::{self, BufRead, Read, Write},
    net::{IpAddr, SocketAddr, TcpListener, TcpStream},
    os::unix::fs::OpenOptionsExt,
    path::{Path, PathBuf},
    rc::Rc,
    sync::{
        Arc, Mutex,
        atomic::{AtomicBool, Ordering},
    },
    thread,
    time::{Duration, Instant},
};
use veyra_core::{receiver::Receiver, security};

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
    let listener = TcpListener::bind(bind)?;
    listener.set_nonblocking(true)?;
    let running = Arc::new(AtomicBool::new(true));
    let active = Arc::new(Mutex::new(Vec::<IpAddr>::new()));
    let control_running = running.clone();
    let control_receiver = receiver.clone();
    emit(
        json!({"type": "ready", "address": listener.local_addr()?.to_string(), "fingerprint": fingerprint}),
    );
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
                    Some("stop") => break,
                    _ => continue,
                };
                emit(result.unwrap_or_else(|_| json!({"type": "control_error"})));
            }
        }
        control_running.store(false, Ordering::Relaxed);
    });

    while running.load(Ordering::Relaxed) {
        match listener.accept() {
            Ok((socket, address)) => {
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
                thread::spawn(move || {
                    let _slot = Slot { active, ip };
                    let _ = serve(socket, tls, &receiver);
                });
            }
            Err(error) if error.kind() == io::ErrorKind::WouldBlock => {
                thread::sleep(Duration::from_millis(25))
            }
            Err(error) => return Err(error),
        }
    }
    Ok(())
}

fn lock(path: &Path) -> io::Result<std::fs::File> {
    let file = OpenOptions::new()
        .read(true)
        .write(true)
        .create(true)
        .truncate(false)
        .mode(0o600)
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

fn serve(socket: TcpStream, tls: Arc<rustls::ServerConfig>, receiver: &Receiver) -> io::Result<()> {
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
    let result = receiver.session(&mut stream, |event| {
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
    });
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
