use aws_lc_rs::{
    digest,
    rand::{SecureRandom, SystemRandom},
};
use rustls::pki_types::CertificateDer;
#[cfg(unix)]
use rustls::pki_types::PrivateKeyDer;
#[cfg(unix)]
use std::fs;
use std::{io, path::Path, sync::Arc};

pub fn hex(bytes: &[u8]) -> String {
    const ALPHABET: &[u8] = b"0123456789abcdef";
    let mut result = String::with_capacity(bytes.len() * 2);
    for byte in bytes {
        result.push(ALPHABET[(byte >> 4) as usize] as char);
        result.push(ALPHABET[(byte & 15) as usize] as char);
    }
    result
}

pub fn random_hex<const N: usize>() -> io::Result<String> {
    let mut bytes = [0; N];
    SystemRandom::new()
        .fill(&mut bytes)
        .map_err(|_| io::Error::other("OS randomness unavailable"))?;
    Ok(hex(&bytes))
}

pub fn sha256(bytes: &[u8]) -> String {
    hex(digest::digest(&digest::SHA256, bytes).as_ref())
}

#[cfg(unix)]
pub fn private_dir(path: &Path) -> io::Result<()> {
    use std::os::unix::fs::{DirBuilderExt, MetadataExt, PermissionsExt};
    fs::DirBuilder::new()
        .mode(0o700)
        .recursive(true)
        .create(path)?;
    let metadata = fs::symlink_metadata(path)?;
    if !metadata.is_dir()
        || metadata.permissions().mode() & 0o077 != 0
        || metadata.uid() != fs::metadata("/proc/self")?.uid()
    {
        return Err(io::Error::new(
            io::ErrorKind::PermissionDenied,
            "state directory must be owned by you and private (0700)",
        ));
    }
    Ok(())
}

#[cfg(unix)]
fn load_identity(state: &Path) -> io::Result<(Vec<u8>, PrivateKeyDer<'static>)> {
    use std::{
        os::unix::fs::PermissionsExt,
        process::{Command, Stdio},
    };
    let identity = state.join("identity");
    if !identity.exists() {
        let temp = state.join(format!("identity-{}", random_hex::<16>()?));
        private_dir(&temp)?;
        let generated = (|| {
            let status = Command::new("/usr/bin/openssl")
                .current_dir(&temp)
                .args([
                    "req",
                    "-x509",
                    "-newkey",
                    "ec",
                    "-pkeyopt",
                    "ec_paramgen_curve:prime256v1",
                    "-noenc",
                    "-outform",
                    "DER",
                    "-keyout",
                    "key.pem",
                    "-out",
                    "cert.der",
                    "-days",
                    "3650",
                    "-subj",
                    "/CN=Veyra",
                    "-addext",
                    "basicConstraints=critical,CA:FALSE",
                    "-addext",
                    "extendedKeyUsage=serverAuth",
                    "-addext",
                    "keyUsage=critical,digitalSignature",
                ])
                .stdin(Stdio::null())
                .stdout(Stdio::null())
                .stderr(Stdio::null())
                .status()?;
            if !status.success() {
                return Err(io::Error::other("OpenSSL certificate generation failed"));
            }
            fs::set_permissions(temp.join("key.pem"), fs::Permissions::from_mode(0o600))?;
            match fs::rename(&temp, &identity) {
                Ok(()) => Ok(()),
                Err(_) if identity.is_dir() => Ok(()),
                Err(error) => Err(error),
            }
        })();
        if temp.exists() {
            fs::remove_dir_all(&temp)?;
        }
        generated?;
    }
    private_dir(&identity)?;
    let key_path = identity.join("key.pem");
    let metadata = fs::symlink_metadata(&key_path)?;
    if !metadata.is_file() || metadata.permissions().mode() & 0o077 != 0 {
        return Err(io::Error::new(
            io::ErrorKind::PermissionDenied,
            "identity key must be private (0600)",
        ));
    }
    let cert = fs::read(identity.join("cert.der"))?;
    use rustls::pki_types::pem::PemObject;
    let key = PrivateKeyDer::from_pem_file(key_path).map_err(io::Error::other)?;
    Ok((cert, key))
}

#[cfg(windows)]
use crate::windows::load_identity;
#[cfg(windows)]
pub use crate::windows::private_dir;

pub fn identity(state: &Path) -> io::Result<(Arc<rustls::ServerConfig>, String)> {
    let (cert, key) = load_identity(state)?;
    let fingerprint = sha256(&cert);
    let config = rustls::ServerConfig::builder_with_provider(Arc::new(
        rustls::crypto::aws_lc_rs::default_provider(),
    ))
    .with_protocol_versions(&[&rustls::version::TLS13])
    .map_err(io::Error::other)?
    .with_no_client_auth()
    .with_single_cert(vec![CertificateDer::from(cert)], key)
    .map_err(io::Error::other)?;
    Ok((Arc::new(config), fingerprint))
}
