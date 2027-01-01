use rustls::{
    DigitallySignedStruct, SignatureScheme,
    client::danger::{HandshakeSignatureValid, ServerCertVerified, ServerCertVerifier},
    pki_types::{CertificateDer, ServerName, UnixTime},
};
use serde_json::Value;
use std::{
    fs,
    io::{self, Cursor, Read, Write},
    path::PathBuf,
    sync::{Arc, mpsc},
    thread,
    time::Duration,
};
use veyra_core::{
    protocol::{self, Media, Request, Response},
    receiver::Receiver,
    security,
};

struct Fixture {
    root: Arc<TestDir>,
    receiver: Arc<Receiver>,
    tls: Arc<rustls::ServerConfig>,
    fingerprint: String,
}

impl Fixture {
    fn new() -> Self {
        let root = std::env::temp_dir().join(format!(
            "veyra-test-{}",
            security::random_hex::<16>().unwrap()
        ));
        security::private_dir(&root).unwrap();
        let (tls, fingerprint) = security::identity(&root).unwrap();
        let receiver =
            Receiver::new(&root, root.join("inbox"), fingerprint.clone(), 1024 * 1024).unwrap();
        Self {
            root: Arc::new(TestDir(root)),
            receiver: Arc::new(receiver),
            tls,
            fingerprint,
        }
    }

    fn session(&self, pin: &str) -> Session {
        let (client_transport, server_transport) = pipes();
        let trace = client_transport.trace.clone();
        let config = self.tls.clone();
        let receiver = self.receiver.clone();
        let (event_tx, events) = mpsc::channel();
        let server = thread::spawn(move || {
            let mut stream = rustls::StreamOwned::new(
                rustls::ServerConnection::new(config).unwrap(),
                server_transport,
            );
            let outcome = receiver.session(&mut stream, |v| event_tx.send(v).unwrap());
            if outcome.is_ok() {
                stream.conn.send_close_notify();
                let _ = stream.flush();
            }
            outcome
        });
        let config = rustls::ClientConfig::builder_with_provider(Arc::new(
            rustls::crypto::aws_lc_rs::default_provider(),
        ))
        .with_protocol_versions(&[&rustls::version::TLS13])
        .unwrap()
        .dangerous()
        .with_custom_certificate_verifier(Arc::new(Pin(pin.to_owned())))
        .with_no_client_auth();
        let conn = rustls::ClientConnection::new(
            Arc::new(config),
            ServerName::try_from("localhost").unwrap(),
        )
        .unwrap();
        Session {
            client: rustls::StreamOwned::new(conn, client_transport),
            server,
            events,
            trace,
        }
    }

    fn pair(&self) -> Credentials {
        let invite = self.receiver.invite().unwrap();
        assert!(invite.starts_with(&format!("veyra1:{}:", self.fingerprint)));
        let code = invite.rsplit(':').next().unwrap().to_owned();
        let mut session = self.session(&self.fingerprint);
        session.hello();
        let Response::PairResponse { device, token } = session.exchange(Request::PairRequest {
            code: code.clone(),
            label: "Test phone".into(),
        }) else {
            panic!("pair failed")
        };
        assert_eq!(session.events.recv().unwrap()["type"], "peers_changed");
        assert_eq!(
            session.client.conn.protocol_version(),
            Some(rustls::ProtocolVersion::TLSv1_3)
        );
        let trace = session.trace.lock().unwrap();
        assert!(
            !trace
                .windows(code.len())
                .any(|window| window == code.as_bytes())
        );
        drop(trace);
        session.end().unwrap();
        Credentials {
            device,
            token,
            code,
        }
    }

    fn authenticated(&self, peer: &Credentials) -> Session {
        let mut session = self.session(&self.fingerprint);
        session.hello();
        assert!(matches!(
            session.auth(peer),
            Response::Capabilities {
                chunk_max: 262_144,
                file_max: 1_048_576,
                open_status: false
            }
        ));
        session
    }
}

struct TestDir(PathBuf);

impl std::ops::Deref for TestDir {
    type Target = PathBuf;
    fn deref(&self) -> &PathBuf {
        &self.0
    }
}

impl Drop for TestDir {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

struct Credentials {
    device: String,
    token: String,
    code: String,
}

struct Session {
    client: rustls::StreamOwned<rustls::ClientConnection, Pipe>,
    server: thread::JoinHandle<io::Result<()>>,
    events: mpsc::Receiver<Value>,
    trace: Arc<std::sync::Mutex<Vec<u8>>>,
}

impl Session {
    fn hello(&mut self) {
        assert!(matches!(
            self.exchange(Request::Hello { version: 1 }),
            Response::Hello { version: 1 }
        ));
    }

    fn auth(&mut self, peer: &Credentials) -> Response {
        self.exchange(Request::AuthResponse {
            device: peer.device.clone(),
            token: peer.token.clone(),
        })
    }

    fn exchange(&mut self, request: Request) -> Response {
        protocol::write_frame(&mut self.client, &request).unwrap();
        protocol::read_frame(&mut self.client).unwrap()
    }

    fn chunk(&mut self, offset: u64, bytes: &[u8]) -> Response {
        protocol::write_frame(
            &mut self.client,
            &Request::FileChunk {
                offset,
                length: bytes.len(),
            },
        )
        .unwrap();
        self.client.write_all(bytes).unwrap();
        self.client.flush().unwrap();
        protocol::read_frame(&mut self.client).unwrap()
    }

    fn end(self) -> io::Result<()> {
        drop(self.client);
        self.server.join().unwrap()
    }
}

// An in-process byte transport for actual rustls records. It requires no OS sockets.
struct Pipe {
    tx: mpsc::Sender<Vec<u8>>,
    rx: mpsc::Receiver<Vec<u8>>,
    buffered: Cursor<Vec<u8>>,
    trace: Arc<std::sync::Mutex<Vec<u8>>>,
}
fn pipes() -> (Pipe, Pipe) {
    let (a, b) = mpsc::channel();
    let (c, d) = mpsc::channel();
    let trace = Arc::new(std::sync::Mutex::new(Vec::new()));
    (
        Pipe {
            tx: a,
            rx: d,
            buffered: Cursor::default(),
            trace: trace.clone(),
        },
        Pipe {
            tx: c,
            rx: b,
            buffered: Cursor::default(),
            trace,
        },
    )
}
impl Read for Pipe {
    fn read(&mut self, bytes: &mut [u8]) -> io::Result<usize> {
        let available = self.buffered.read(bytes)?;
        if bytes.is_empty() || available != 0 {
            return Ok(available);
        }
        match self.rx.recv_timeout(Duration::from_secs(5)) {
            Ok(data) => {
                self.buffered = Cursor::new(data);
                self.buffered.read(bytes)
            }
            Err(mpsc::RecvTimeoutError::Disconnected) => Ok(0),
            Err(error) => Err(io::Error::new(io::ErrorKind::TimedOut, error)),
        }
    }
}
impl Write for Pipe {
    fn write(&mut self, bytes: &[u8]) -> io::Result<usize> {
        self.trace.lock().unwrap().extend_from_slice(bytes);
        self.tx
            .send(bytes.to_vec())
            .map_err(|_| io::ErrorKind::BrokenPipe)?;
        Ok(bytes.len())
    }
    fn flush(&mut self) -> io::Result<()> {
        Ok(())
    }
}

#[derive(Debug)]
struct Pin(String);

impl ServerCertVerifier for Pin {
    fn verify_server_cert(
        &self,
        certificate: &CertificateDer<'_>,
        _: &[CertificateDer<'_>],
        _: &ServerName<'_>,
        _: &[u8],
        _: UnixTime,
    ) -> Result<ServerCertVerified, rustls::Error> {
        if security::sha256(certificate.as_ref()) != self.0 {
            return Err(rustls::Error::General("Veyra pin mismatch".into()));
        }
        Ok(ServerCertVerified::assertion())
    }

    fn verify_tls12_signature(
        &self,
        _: &[u8],
        _: &CertificateDer<'_>,
        _: &DigitallySignedStruct,
    ) -> Result<HandshakeSignatureValid, rustls::Error> {
        Err(rustls::Error::General("TLS 1.2 is disabled".into()))
    }

    fn verify_tls13_signature(
        &self,
        message: &[u8],
        certificate: &CertificateDer<'_>,
        signature: &DigitallySignedStruct,
    ) -> Result<HandshakeSignatureValid, rustls::Error> {
        rustls::crypto::verify_tls13_signature(
            message,
            certificate,
            signature,
            &rustls::crypto::aws_lc_rs::default_provider().signature_verification_algorithms,
        )
    }

    fn supported_verify_schemes(&self) -> Vec<SignatureScheme> {
        rustls::crypto::aws_lc_rs::default_provider()
            .signature_verification_algorithms
            .supported_schemes()
    }
}

fn code(response: Response, expected: &str) {
    assert!(
        matches!(response, Response::Error { code } if code == expected),
        "expected {expected}"
    );
}

const ID: &str = "00112233445566778899aabbccddeeff";

fn offer(name: &str, content: &[u8]) -> Request {
    Request::MediaOffer {
        id: ID.into(),
        media: Media::File {
            name: name.into(),
            size: content.len() as u64,
            sha256: security::sha256(content),
        },
    }
}

#[test]
fn pinned_tls_pair_once_wrong_pin_and_revocation() {
    let fixture = Fixture::new();
    let peer = fixture.pair();
    let mut wrong = fixture.session(&"0".repeat(64));
    assert!(protocol::write_frame(&mut wrong.client, &Request::Hello { version: 1 }).is_err());
    let _ = wrong.end();

    let mut repeat = fixture.session(&fixture.fingerprint);
    repeat.hello();
    code(
        repeat.exchange(Request::PairRequest {
            code: peer.code.clone(),
            label: "Retry".into(),
        }),
        "PAIR_DENIED",
    );
    repeat.end().unwrap();

    let mut invalid = fixture.session(&fixture.fingerprint);
    invalid.hello();
    let wrong_token = Credentials {
        device: peer.device.clone(),
        token: "f".repeat(64),
        code: String::new(),
    };
    code(invalid.auth(&wrong_token), "AUTH_DENIED");
    invalid.end().unwrap();

    let mut verified = fixture.authenticated(&peer);
    assert!(matches!(
        verified.exchange(Request::Ping {}),
        Response::Pong {}
    ));
    verified.end().unwrap();
    assert_eq!(fixture.receiver.peers().unwrap().len(), 1);
    fixture.receiver.revoke(&peer.device).unwrap();
    let mut revoked = fixture.session(&fixture.fingerprint);
    revoked.hello();
    code(revoked.auth(&peer), "AUTH_DENIED");
    revoked.end().unwrap();
}

#[test]
fn url_delivered_once_and_unsafe_schemes_rejected() {
    let fixture = Fixture::new();
    let peer = fixture.pair();
    let url = |url: &str| Request::MediaOffer {
        id: ID.into(),
        media: Media::Url { url: url.into() },
    };
    let mut first = fixture.authenticated(&peer);
    assert!(matches!(
        first.exchange(url("https://example.com/watch?t=12")),
        Response::TransferComplete {}
    ));
    assert_eq!(
        first.events.recv().unwrap()["url"],
        "https://example.com/watch?t=12"
    );
    first.end().unwrap();
    let mut replay = fixture.authenticated(&peer);
    assert!(matches!(
        replay.exchange(url("https://example.com/watch?t=12")),
        Response::TransferComplete {}
    ));
    assert!(replay.events.try_recv().is_err());
    replay.end().unwrap();
    let mut conflict = fixture.authenticated(&peer);
    code(
        conflict.exchange(url("https://example.com/other")),
        "OFFER_CONFLICT",
    );
    conflict.end().unwrap();
    for bad in [
        "file:///bin/sh",
        "javascript:alert(1)",
        "https://user:password@example.com",
    ] {
        let mut invalid = fixture.authenticated(&peer);
        code(invalid.exchange(url(bad)), "BAD_URL");
        invalid.end().unwrap();
    }
}

#[test]
fn resumable_transfer_receipt_and_integrity() {
    let fixture = Fixture::new();
    let peer = fixture.pair();
    let media = b"test bytes for a video";
    let mut first = fixture.authenticated(&peer);
    assert!(matches!(
        first.exchange(offer("video.mp4", media)),
        Response::MediaAccept { offset: 0 }
    ));
    assert!(matches!(
        first.chunk(0, &media[..7]),
        Response::TransferProgress { offset: 7 }
    ));
    assert!(first.end().is_err());

    let restarted = Fixture {
        root: fixture.root.clone(),
        tls: fixture.tls.clone(),
        fingerprint: fixture.fingerprint.clone(),
        receiver: Arc::new(
            Receiver::new(
                &fixture.root,
                fixture.root.join("inbox"),
                fixture.fingerprint.clone(),
                1024 * 1024,
            )
            .unwrap(),
        ),
    };

    let mut resume = restarted.authenticated(&peer);
    assert!(matches!(
        resume.exchange(offer("video.mp4", media)),
        Response::MediaAccept { offset: 7 }
    ));
    let mut tail = media[7..].to_vec();
    tail[0] ^= 1;
    assert!(matches!(
        resume.chunk(7, &tail),
        Response::TransferProgress { .. }
    ));
    code(resume.exchange(Request::TransferComplete {}), "INTEGRITY");
    resume.end().unwrap();
    assert_eq!(fs::read_dir(fixture.root.join("inbox")).unwrap().count(), 1);

    let mut valid = restarted.authenticated(&peer);
    assert!(matches!(
        valid.exchange(offer("video.mp4", media)),
        Response::MediaAccept { offset: 0 }
    ));
    assert!(matches!(
        valid.chunk(0, media),
        Response::TransferProgress { .. }
    ));
    assert!(matches!(
        valid.exchange(Request::TransferComplete {}),
        Response::TransferComplete {}
    ));
    let event = valid.events.iter().find(|v| v["type"] == "file").unwrap();
    assert_eq!(fs::read(event["path"].as_str().unwrap()).unwrap(), media);
    valid.end().unwrap();
    let mut duplicate = restarted.authenticated(&peer);
    assert!(matches!(
        duplicate.exchange(offer("video.mp4", media)),
        Response::TransferComplete {}
    ));
    duplicate.end().unwrap();
    assert_eq!(fs::read_dir(fixture.root.join("inbox")).unwrap().count(), 2);
}

#[test]
fn rejects_bad_version_traversal_conflicting_offer_and_chunk_then_cancels() {
    let fixture = Fixture::new();
    let peer = fixture.pair();
    let mut old = fixture.session(&fixture.fingerprint);
    code(
        old.exchange(Request::Hello { version: 2 }),
        "VERSION_OR_HELLO",
    );
    old.end().unwrap();
    let mut invalid = fixture.authenticated(&peer);
    code(
        invalid.exchange(offer("../video.mp4", b"video")),
        "BAD_FILE",
    );
    invalid.end().unwrap();
    let mut chunk = fixture.authenticated(&peer);
    assert!(matches!(
        chunk.exchange(offer("video.mp4", b"video")),
        Response::MediaAccept { .. }
    ));
    code(
        chunk.exchange(Request::FileChunk {
            offset: 3,
            length: 1,
        }),
        "BAD_CHUNK_OR_STATE",
    );
    chunk.end().unwrap();
    let mut conflict = fixture.authenticated(&peer);
    code(
        conflict.exchange(offer("new.mp4", b"video")),
        "OFFER_CONFLICT",
    );
    conflict.end().unwrap();
    let mut cancel = fixture.authenticated(&peer);
    assert!(matches!(
        cancel.exchange(Request::Cancel { id: ID.into() }),
        Response::Cancel {}
    ));
    cancel.end().unwrap();
    assert!(
        !fixture
            .root
            .join("inbox/.veyra-partials")
            .join(format!("{}-{ID}", peer.device))
            .exists()
    );
}

#[test]
fn parser_rejects_unknown_fields_and_bounds_random_inputs() {
    let malformed = [
        b"{}".as_slice(),
        br#"{"type":"PING","extra":1}"#,
        br#"{"type":"HELLO","version":999}"#,
    ];
    for data in malformed {
        let mut bytes = (data.len() as u32).to_be_bytes().to_vec();
        bytes.extend_from_slice(data);
        assert!(protocol::read_frame::<Request>(&mut Cursor::new(bytes)).is_err());
    }
    for header in [0_u32, 16_385, u32::MAX] {
        assert!(protocol::read_frame::<Request>(&mut Cursor::new(header.to_be_bytes())).is_err());
    }
    let mut value = 0x0012_3abc_u32;
    for size in 1..300_u32 {
        let mut frame = size.to_be_bytes().to_vec();
        for _ in 0..size {
            value ^= value << 13;
            value ^= value >> 17;
            value ^= value << 5;
            frame.push(value as u8);
        }
        let _ = protocol::read_frame::<Request>(&mut Cursor::new(frame));
    }
}

#[test]
fn empty_file_and_existing_destination_are_handled_without_overwrite() {
    let fixture = Fixture::new();
    let peer = fixture.pair();
    let mut empty = fixture.authenticated(&peer);
    assert!(matches!(
        empty.exchange(offer("empty.bin", b"")),
        Response::MediaAccept { offset: 0 }
    ));
    assert!(matches!(
        empty.exchange(Request::TransferComplete {}),
        Response::TransferComplete {}
    ));
    let event = empty.events.recv().unwrap();
    assert_eq!(
        fs::metadata(event["path"].as_str().unwrap()).unwrap().len(),
        0
    );
    empty.end().unwrap();

    let mut conflict = fixture.authenticated(&peer);
    let id = "a".repeat(32);
    let path = fixture
        .root
        .join("inbox")
        .join(format!("{}-{id}-exists.bin", peer.device));
    fs::write(&path, b"existing bytes").unwrap();
    assert!(matches!(
        conflict.exchange(Request::MediaOffer {
            id,
            media: Media::File {
                name: "exists.bin".into(),
                size: 0,
                sha256: security::sha256(b""),
            },
        }),
        Response::MediaAccept { offset: 0 }
    ));
    code(
        conflict.exchange(Request::TransferComplete {}),
        "DESTINATION_EXISTS",
    );
    conflict.end().unwrap();
    assert_eq!(fs::read(path).unwrap(), b"existing bytes");
}

#[test]
fn incomplete_raw_chunk_is_discarded_and_another_session_cannot_write_same_transfer() {
    let fixture = Fixture::new();
    let peer = fixture.pair();
    let mut first = fixture.authenticated(&peer);
    let media = b"abcdefgh";
    assert!(matches!(
        first.exchange(offer("partial.bin", media)),
        Response::MediaAccept { offset: 0 }
    ));
    let mut parallel = fixture.authenticated(&peer);
    code(parallel.exchange(offer("partial.bin", media)), "BUSY");
    parallel.end().unwrap();
    protocol::write_frame(
        &mut first.client,
        &Request::FileChunk {
            offset: 0,
            length: 8,
        },
    )
    .unwrap();
    first.client.write_all(&media[..3]).unwrap();
    first.client.flush().unwrap();
    assert!(first.end().is_err());

    let mut next = fixture.authenticated(&peer);
    assert!(matches!(
        next.exchange(offer("partial.bin", media)),
        Response::MediaAccept { offset: 0 }
    ));
    assert!(matches!(
        next.chunk(0, media),
        Response::TransferProgress { offset: 8 }
    ));
    assert!(matches!(
        next.exchange(Request::TransferComplete {}),
        Response::TransferComplete {}
    ));
    next.end().unwrap();
}
