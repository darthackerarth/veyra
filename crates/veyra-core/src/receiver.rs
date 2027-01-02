use crate::{
    protocol::{self, CHUNK_MAX, Media, OpenResult, Request, Response, VERSION},
    security,
};
use aws_lc_rs::digest;
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::{
    collections::{HashSet, VecDeque},
    fs::{self, File},
    io::{self, Read, Seek, SeekFrom, Write},
    path::{Path, PathBuf},
    sync::Mutex,
    time::{Duration, Instant},
};
use subtle::ConstantTimeEq;

const INVITE_TTL: Duration = Duration::from_secs(120);
const MAX_PEERS: usize = 64;
const MAX_TRANSFERS: usize = 4096;

struct Invite {
    code: String,
    expires: Instant,
    attempts: u8,
}

#[derive(Serialize, Deserialize)]
struct Peer {
    label: String,
    verifier: String,
}

#[derive(Serialize, Deserialize, PartialEq, Eq)]
struct Offer {
    name: String,
    size: u64,
    sha256: String,
}

#[derive(Default)]
struct Shared {
    invite: Option<Invite>,
    active: HashSet<String>,
    urls: VecDeque<(String, String)>,
}

pub struct Receiver {
    trust: PathBuf,
    inbox: PathBuf,
    staging: PathBuf,
    fingerprint: String,
    file_max: u64,
    shared: Mutex<Shared>,
}

impl Receiver {
    pub fn new(
        state: &Path,
        inbox: PathBuf,
        fingerprint: String,
        file_max: u64,
    ) -> io::Result<Self> {
        let trust = state.join("trusted");
        let staging = inbox.join(".veyra-partials");
        security::private_dir(&trust)?;
        security::private_dir(&staging)?;
        Ok(Self {
            trust,
            inbox,
            staging,
            fingerprint,
            file_max,
            shared: Mutex::default(),
        })
    }

    pub fn invite(&self) -> io::Result<String> {
        let code = security::random_hex::<16>()?;
        self.shared.lock().unwrap().invite = Some(Invite {
            code: code.clone(),
            expires: Instant::now() + INVITE_TTL,
            attempts: 0,
        });
        Ok(format!("veyra1:{}:{code}", self.fingerprint))
    }

    pub fn peers(&self) -> io::Result<Vec<Value>> {
        let _lock = self.shared.lock().unwrap();
        fs::read_dir(&self.trust)?
            .map(|entry| {
                let entry = entry?;
                let id = entry.file_name().to_string_lossy().into_owned();
                let peer: Peer = load(&entry.path())?;
                Ok(json!({"device": id, "label": peer.label}))
            })
            .collect()
    }

    pub fn revoke(&self, device: &str) -> io::Result<()> {
        if !protocol::is_hex(device, 32) {
            return Err(io::Error::new(io::ErrorKind::InvalidInput, "device ID"));
        }
        let _lock = self.shared.lock().unwrap();
        fs::remove_file(self.trust.join(device))
    }

    fn pair(&self, code: &str, label: String) -> io::Result<Response> {
        let mut shared = self.shared.lock().unwrap();
        let Some(invite) = shared.invite.as_mut() else {
            return Ok(error("PAIR_DENIED"));
        };
        if Instant::now() >= invite.expires || invite.attempts >= 8 {
            return Ok(error("PAIR_DENIED"));
        }
        invite.attempts += 1;
        if !bool::from(invite.code.as_bytes().ct_eq(code.as_bytes()))
            || label.trim().is_empty()
            || label.len() > 96
            || label.chars().any(char::is_control)
        {
            return Ok(error("PAIR_DENIED"));
        }
        if fs::read_dir(&self.trust)?.count() >= MAX_PEERS {
            return Ok(error("PEER_LIMIT"));
        }
        let device = security::random_hex::<16>()?;
        let token = security::random_hex::<32>()?;
        save(
            &self.trust.join(&device),
            &Peer {
                label,
                verifier: security::sha256(token.as_bytes()),
            },
        )?;
        shared.invite = None;
        Ok(Response::PairResponse { device, token })
    }

    pub fn session(&self, io: &mut (impl Read + Write), event: impl Fn(Value)) -> io::Result<()> {
        self.session_with_open_status(io, event, None)
    }

    pub fn session_with_open_status(
        &self,
        io: &mut (impl Read + Write),
        event: impl Fn(Value),
        open_status: Option<&dyn Fn(&str) -> OpenResult>,
    ) -> io::Result<()> {
        let send = protocol::write_frame;
        if !matches!(
            protocol::read_frame(io)?,
            Request::Hello { version: VERSION }
        ) {
            return send(io, &error("VERSION_OR_HELLO"));
        }
        send(io, &Response::Hello { version: VERSION })?;
        let (device, token) = match protocol::read_frame(io)? {
            Request::PairRequest { code, label } => {
                let response = self.pair(&code, label)?;
                if matches!(response, Response::PairResponse { .. }) {
                    event(json!({"type": "peers_changed"}));
                }
                return send(io, &response);
            }
            Request::AuthResponse { device, token } => (device, token),
            _ => return send(io, &error("AUTH_REQUIRED")),
        };
        if !protocol::is_hex(&device, 32) || !protocol::is_hex(&token, 64) {
            return send(io, &error("AUTH_DENIED"));
        }
        let peer_path = self.trust.join(&device);
        let allowed = {
            let _lock = self.shared.lock().unwrap();
            load::<Peer>(&peer_path).is_ok_and(|peer| {
                bool::from(
                    peer.verifier
                        .as_bytes()
                        .ct_eq(security::sha256(token.as_bytes()).as_bytes()),
                )
            })
        };
        if !allowed {
            return send(io, &error("AUTH_DENIED"));
        }
        send(
            io,
            &Response::Capabilities {
                chunk_max: CHUNK_MAX,
                file_max: self.file_max,
                open_status: open_status.is_some(),
            },
        )?;
        let request: Request = protocol::read_frame(io)?;
        let id = match &request {
            Request::MediaOffer { id, .. } | Request::Cancel { id } => id,
            Request::Ping {} => {
                if open_status.is_some() {
                    event(json!({"type": "peer_seen", "device": device}));
                }
                return send(io, &Response::Pong {});
            }
            Request::OpenStatus { id } => {
                if !protocol::is_hex(id, 32) {
                    return send(io, &error("BAD_ID"));
                }
                let status = open_status.map_or(OpenResult::Unknown, |query| {
                    query(&format!("{device}-{id}"))
                });
                return send(io, &Response::OpenResult { status });
            }
            _ => return send(io, &error("EXPECTED_OFFER")),
        };
        if !protocol::is_hex(id, 32) {
            return send(io, &error("BAD_ID"));
        }
        let key = format!("{device}-{id}");
        let mut shared = self.shared.lock().unwrap();
        if !peer_path.is_file() {
            drop(shared);
            return send(io, &error("AUTH_DENIED"));
        }
        if shared.active.contains(&key) {
            drop(shared);
            return send(io, &error("BUSY"));
        }
        let folder = self.staging.join(&key);
        match request {
            Request::MediaOffer {
                media: Media::Url { url },
                ..
            } => {
                let Some(url) = protocol::safe_url(&url) else {
                    drop(shared);
                    return send(io, &error("BAD_URL"));
                };
                if folder.exists() {
                    drop(shared);
                    return send(io, &error("OFFER_CONFLICT"));
                }
                let checksum = security::sha256(url.as_bytes());
                let previous = shared.urls.iter().find(|(id, _)| *id == key);
                if previous.is_some_and(|(_, previous)| previous != &checksum) {
                    drop(shared);
                    return send(io, &error("OFFER_CONFLICT"));
                }
                let fresh = previous.is_none();
                if fresh {
                    if shared.urls.len() >= 1024 {
                        shared.urls.pop_front();
                    }
                    shared.urls.push_back((key.clone(), checksum));
                }
                drop(shared);
                if fresh {
                    event(json!({"type": "url", "id": key, "url": url}));
                }
                send(io, &Response::TransferComplete {})
            }
            Request::Cancel { .. } => {
                if folder.is_dir() && !folder.join("done").exists() {
                    // If publication survived a crash, finish recovery instead of deleting its state.
                    let published = load::<Offer>(&folder.join("offer")).is_ok_and(|offer| {
                        same_file(
                            &folder.join("data"),
                            &self.inbox.join(format!("{key}-{}", offer.name)),
                        )
                    });
                    if !published {
                        fs::remove_dir_all(folder)?;
                    }
                }
                drop(shared);
                send(io, &Response::Cancel {})
            }
            Request::MediaOffer {
                media: Media::File { name, size, sha256 },
                ..
            } => {
                if !protocol::safe_name(&name)
                    || size > self.file_max
                    || !protocol::is_hex(&sha256, 64)
                {
                    drop(shared);
                    return send(io, &error("BAD_FILE"));
                }
                if shared.urls.iter().any(|(id, _)| *id == key) {
                    drop(shared);
                    return send(io, &error("OFFER_CONFLICT"));
                }
                let offer = Offer { name, size, sha256 };
                if folder.exists() {
                    if load::<Offer>(&folder.join("offer"))? != offer {
                        drop(shared);
                        return send(io, &error("OFFER_CONFLICT"));
                    }
                } else {
                    if !self.can_reserve(size, &shared.active)? {
                        drop(shared);
                        return send(io, &error("STAGING_LIMIT"));
                    }
                    let initializing = folder.with_extension("initializing");
                    if initializing.exists() {
                        fs::remove_dir_all(&initializing)?;
                    }
                    fs::create_dir(&initializing)?;
                    let result = save(&initializing.join("offer"), &offer)
                        .and_then(|()| fs::rename(&initializing, &folder));
                    if let Err(err) = result {
                        fs::remove_dir_all(&initializing)?;
                        return Err(err);
                    }
                    crate::sync_directory(&self.staging)?;
                }
                shared.active.insert(key.clone());
                drop(shared);
                let _guard = ActiveTransfer(self, &key);
                self.receive_file(
                    io,
                    Incoming {
                        key: &key,
                        folder: &folder,
                        peer: &peer_path,
                        offer,
                    },
                    event,
                )
            }
            _ => unreachable!("request state already validated"),
        }
    }

    fn can_reserve(&self, size: u64, active: &HashSet<String>) -> io::Result<bool> {
        let mut count = 0;
        let mut reserved = size;
        for entry in fs::read_dir(&self.staging)? {
            let entry = entry?;
            if !entry.file_type()?.is_dir() {
                continue;
            }
            let path = entry.path();
            let id = entry.file_name();
            let Some((peer, transfer)) = id.to_str().and_then(|name| name.split_once('-')) else {
                continue;
            };
            if !protocol::is_hex(peer, 32) || !protocol::is_hex(transfer, 32) {
                continue;
            }
            let done = path.join("done");
            let completed = done.is_file();
            let marker = if completed { done } else { path.join("data") };
            let stamp = marker
                .metadata()
                .or_else(|_| entry.metadata())?
                .modified()?;
            let days = if completed { 30 } else { 7 };
            if !active.contains(id.to_str().unwrap_or_default())
                && stamp
                    .elapsed()
                    .is_ok_and(|age| age >= Duration::from_secs(days * 86_400))
            {
                fs::remove_dir_all(path)?;
                continue;
            }
            count += 1;
            if count >= MAX_TRANSFERS {
                return Ok(false);
            }
            if !completed && let Ok(offer) = load::<Offer>(&path.join("offer")) {
                reserved = reserved.saturating_add(offer.size);
            }
        }
        Ok(reserved <= self.file_max.saturating_mul(2))
    }

    fn receive_file(
        &self,
        io: &mut (impl Read + Write),
        incoming: Incoming<'_>,
        event: impl Fn(Value),
    ) -> io::Result<()> {
        let Incoming {
            key,
            folder,
            peer,
            offer,
        } = incoming;
        let send = protocol::write_frame;
        let done = folder.join("done");
        let data = folder.join("data");
        let destination = self.inbox.join(format!("{key}-{}", offer.name));
        if done.exists() {
            let _ = fs::remove_file(&data);
            return send(io, &Response::TransferComplete {});
        }
        let mut file = crate::private_file()
            .read(true)
            .write(true)
            .create(true)
            .truncate(false)
            .open(&data)?;
        let mut offset = file.seek(SeekFrom::End(0))?;
        if offset > offer.size {
            return send(io, &error("STORAGE"));
        }
        send(io, &Response::MediaAccept { offset })?;
        let mut bytes = vec![0; CHUNK_MAX];
        loop {
            let request: Request = protocol::read_frame(io)?;
            if !peer.is_file() {
                return send(io, &error("AUTH_DENIED"));
            }
            match request {
                Request::FileChunk {
                    offset: start,
                    length,
                } if start == offset
                    && (1..=CHUNK_MAX).contains(&length)
                    && length as u64 <= offer.size - offset =>
                {
                    io.read_exact(&mut bytes[..length])?;
                    if let Err(err) = file
                        .write_all(&bytes[..length])
                        .and_then(|()| file.sync_data())
                    {
                        file.set_len(offset)?;
                        return Err(err);
                    }
                    offset += length as u64;
                    send(io, &Response::TransferProgress { offset })?;
                    event(
                        json!({"type": "progress", "id": key, "offset": offset, "size": offer.size}),
                    );
                }
                Request::TransferComplete {} if offset == offer.size => break,
                _ => return send(io, &error("BAD_CHUNK_OR_STATE")),
            }
        }
        file.rewind()?;
        let mut hash = digest::Context::new(&digest::SHA256);
        loop {
            let count = file.read(&mut bytes)?;
            if count == 0 {
                break;
            }
            hash.update(&bytes[..count]);
        }
        if security::hex(hash.finish().as_ref()) != offer.sha256 {
            file.set_len(0)?;
            file.sync_data()?;
            return send(io, &error("INTEGRITY"));
        }
        drop(file);
        {
            let lock = self.shared.lock().unwrap();
            if !peer.is_file() {
                drop(lock);
                return send(io, &error("AUTH_DENIED"));
            }
            match fs::hard_link(&data, &destination) {
                Ok(()) => {}
                Err(e) if e.kind() == io::ErrorKind::AlreadyExists => {
                    if !same_file(&data, &destination) {
                        drop(lock);
                        return send(io, &error("DESTINATION_EXISTS"));
                    }
                }
                Err(e) => return Err(e),
            }
            crate::sync_directory(&self.inbox)?;
            save(&done, &true)?;
            fs::remove_file(data)?;
        }
        event(json!({"type": "file", "id": key, "path": destination, "name": offer.name}));
        send(io, &Response::TransferComplete {})
    }
}

struct Incoming<'a> {
    key: &'a str,
    folder: &'a Path,
    peer: &'a Path,
    offer: Offer,
}

struct ActiveTransfer<'a>(&'a Receiver, &'a str);

impl Drop for ActiveTransfer<'_> {
    fn drop(&mut self) {
        self.0.shared.lock().unwrap().active.remove(self.1);
    }
}

#[cfg(windows)]
use crate::windows::same_file;

#[cfg(unix)]
fn same_file(a: &Path, b: &Path) -> bool {
    use std::os::unix::fs::MetadataExt;
    match (fs::symlink_metadata(a), fs::symlink_metadata(b)) {
        (Ok(a), Ok(b)) => a.is_file() && b.is_file() && a.ino() == b.ino() && a.dev() == b.dev(),
        _ => false,
    }
}

fn error(code: &str) -> Response {
    Response::Error { code: code.into() }
}

fn load<T: serde::de::DeserializeOwned>(path: &Path) -> io::Result<T> {
    let mut bytes = Vec::new();
    File::open(path)?.take(8192).read_to_end(&mut bytes)?;
    serde_json::from_slice(&bytes).map_err(io::Error::other)
}

fn save(path: &Path, value: &impl Serialize) -> io::Result<()> {
    let folder = path
        .parent()
        .ok_or_else(|| io::Error::other("invalid state path"))?;
    let temp = folder.join(format!(".tmp-{}", security::random_hex::<16>()?));
    let mut file = crate::private_file()
        .create_new(true)
        .write(true)
        .open(&temp)?;
    let result = (|| {
        serde_json::to_writer(&mut file, value)?;
        file.sync_all()?;
        drop(file);
        fs::hard_link(&temp, path)?;
        crate::sync_directory(folder)
    })();
    fs::remove_file(temp)?;
    result
}
