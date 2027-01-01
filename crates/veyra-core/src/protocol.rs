use serde::{Deserialize, Serialize};
use std::io::{self, Read, Write};
use url::Url;

pub const VERSION: u8 = 1;
pub const FRAME_MAX: usize = 16_384;
pub const CHUNK_MAX: usize = 262_144;
pub const URL_MAX: usize = 4096;

#[derive(Debug, Serialize, Deserialize)]
#[serde(tag = "type", rename_all = "SCREAMING_SNAKE_CASE", deny_unknown_fields)]
pub enum Request {
    Hello { version: u8 },
    PairRequest { code: String, label: String },
    AuthResponse { device: String, token: String },
    MediaOffer { id: String, media: Media },
    FileChunk { offset: u64, length: usize },
    TransferComplete {},
    Cancel { id: String },
    Ping {},
    OpenStatus { id: String },
}

#[derive(Debug, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Media {
    Url {
        url: String,
    },
    File {
        name: String,
        size: u64,
        sha256: String,
    },
}

#[derive(Debug, Serialize, Deserialize)]
#[serde(tag = "type", rename_all = "SCREAMING_SNAKE_CASE", deny_unknown_fields)]
pub enum Response {
    Hello {
        version: u8,
    },
    Capabilities {
        chunk_max: usize,
        file_max: u64,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        open_status: bool,
    },
    PairResponse {
        device: String,
        token: String,
    },
    MediaAccept {
        offset: u64,
    },
    TransferProgress {
        offset: u64,
    },
    TransferComplete {},
    Cancel {},
    Pong {},
    OpenResult {
        status: OpenResult,
    },
    Error {
        code: String,
    },
}

#[derive(Clone, Copy, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum OpenResult {
    Pending,
    Accepted,
    Skipped,
    Failed,
    Unknown,
}

pub fn read_frame<T: serde::de::DeserializeOwned>(input: &mut impl Read) -> io::Result<T> {
    let mut header = [0; 4];
    input.read_exact(&mut header)?;
    let length = u32::from_be_bytes(header) as usize;
    if !(1..=FRAME_MAX).contains(&length) {
        return Err(io::Error::new(io::ErrorKind::InvalidData, "frame length"));
    }
    let mut bytes = vec![0; length];
    input.read_exact(&mut bytes)?;
    serde_json::from_slice(&bytes)
        .map_err(|_| io::Error::new(io::ErrorKind::InvalidData, "frame JSON"))
}

pub fn write_frame(output: &mut impl Write, value: &impl Serialize) -> io::Result<()> {
    let bytes = serde_json::to_vec(value)?;
    if bytes.len() > FRAME_MAX {
        return Err(io::Error::new(io::ErrorKind::InvalidData, "frame length"));
    }
    output.write_all(&(bytes.len() as u32).to_be_bytes())?;
    output.write_all(&bytes)?;
    output.flush()
}

pub fn is_hex(value: &str, len: usize) -> bool {
    value.len() == len
        && value
            .bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
}

pub fn safe_url(value: &str) -> Option<String> {
    if value.len() > URL_MAX || value.chars().any(|c| c.is_control() || c == '\\') {
        return None;
    }
    let url = Url::parse(value).ok()?;
    if !matches!(url.scheme(), "http" | "https")
        || url.host_str().is_none()
        || !url.username().is_empty()
        || url.password().is_some()
    {
        return None;
    }
    Some(url.into())
}

pub fn safe_name(name: &str) -> bool {
    !name.is_empty()
        && name.len() <= 140
        && !name.starts_with('.')
        && !name.ends_with(['.', ' '])
        && !name.contains(['/', '\\', ':', '<', '>', '"', '|', '?', '*'])
        && !name.chars().any(|c| {
            c.is_control() || matches!(c, '\u{202a}'..='\u{202e}' | '\u{2066}'..='\u{2069}')
        })
}
