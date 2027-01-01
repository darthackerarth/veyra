use ring::{
    digest,
    rand::{SecureRandom, SystemRandom},
};
use rustls::pki_types::{CertificateDer, PrivateKeyDer};
use std::{
    fs, io,
    os::unix::fs::{DirBuilderExt, MetadataExt, PermissionsExt},
    path::Path,
    process::{Command, Stdio},
    sync::Arc,
};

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

pub fn private_dir(path: &Path) -> io::Result<()> {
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

pub fn identity(state: &Path) -> io::Result<(Arc<rustls::ServerConfig>, String)> {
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
    let fingerprint = sha256(&cert);
    use rustls::pki_types::pem::PemObject;
    let key = PrivateKeyDer::from_pem_file(key_path).map_err(io::Error::other)?;
    let config = rustls::ServerConfig::builder_with_provider(Arc::new(
        rustls::crypto::ring::default_provider(),
    ))
    .with_protocol_versions(&[&rustls::version::TLS13])
    .map_err(io::Error::other)?
    .with_no_client_auth()
    .with_single_cert(vec![CertificateDer::from(cert)], key)
    .map_err(io::Error::other)?;
    Ok((Arc::new(config), fingerprint))
}
