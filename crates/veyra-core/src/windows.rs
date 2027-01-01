use crate::security::random_hex;
use rustls::pki_types::{PrivateKeyDer, PrivatePkcs8KeyDer};
use std::{
    fs, io,
    io::Write,
    os::windows::{
        fs::MetadataExt,
        io::{AsRawHandle, RawHandle},
        process::CommandExt,
    },
    path::Path,
    process::{Command, Stdio},
};

const REPARSE_POINT: u32 = 0x400;
const CREATE_NO_WINDOW: u32 = 0x0800_0000;

pub fn private_dir(path: &Path) -> io::Result<()> {
    fs::create_dir_all(path)?;
    let metadata = fs::symlink_metadata(path)?;
    if !metadata.is_dir() || metadata.file_attributes() & REPARSE_POINT != 0 {
        return Err(io::Error::new(
            io::ErrorKind::PermissionDenied,
            "receiver directory must be a regular directory",
        ));
    }
    Ok(())
}

// Uses the Windows 11 .NET Framework and an ephemeral CNG key. The only
// persisted private key is a DPAPI blob bound to the interactive user.
const GENERATE: &str = r#"
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Security
$parameters = [Security.Cryptography.CngKeyCreationParameters]::new()
$parameters.ExportPolicy = [Security.Cryptography.CngExportPolicies]::AllowPlaintextExport
$key = [Security.Cryptography.CngKey]::Create([Security.Cryptography.CngAlgorithm]::ECDsaP256, $null, $parameters)
$ecdsa = [Security.Cryptography.ECDsaCng]::new($key)
try {
    $subject = [Security.Cryptography.X509Certificates.X500DistinguishedName]::new('CN=Veyra')
    $request = [Security.Cryptography.X509Certificates.CertificateRequest]::new($subject, $ecdsa, [Security.Cryptography.HashAlgorithmName]::SHA256)
    $request.CertificateExtensions.Add([Security.Cryptography.X509Certificates.X509BasicConstraintsExtension]::new($false, $false, 0, $true))
    $request.CertificateExtensions.Add([Security.Cryptography.X509Certificates.X509KeyUsageExtension]::new([Security.Cryptography.X509Certificates.X509KeyUsageFlags]::DigitalSignature, $true))
    $now = [DateTimeOffset]::UtcNow
    $cert = $request.CreateSelfSigned($now.AddDays(-1), $now.AddYears(10))
    try {
        $raw = $key.Export([Security.Cryptography.CngKeyBlobFormat]::Pkcs8PrivateBlob)
        try {
            $protected = [Security.Cryptography.ProtectedData]::Protect($raw, $null, [Security.Cryptography.DataProtectionScope]::CurrentUser)
            $writer = [IO.BinaryWriter]::new([Console]::OpenStandardOutput())
            $writer.Write([int]$cert.RawData.Length)
            $writer.Write([byte[]]$cert.RawData)
            $writer.Write([byte[]]$protected)
            $writer.Flush()
        } finally { [Array]::Clear($raw, 0, $raw.Length) }
    } finally { $cert.Dispose() }
} finally { $ecdsa.Dispose(); $key.Dispose() }
"#;

const DECRYPT: &str = r#"
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Security
$buffer = [IO.MemoryStream]::new()
[Console]::OpenStandardInput().CopyTo($buffer)
$raw = [Security.Cryptography.ProtectedData]::Unprotect($buffer.ToArray(), $null, [Security.Cryptography.DataProtectionScope]::CurrentUser)
try {
    $output = [Console]::OpenStandardOutput()
    $output.Write($raw, 0, $raw.Length)
    $output.Flush()
} finally { [Array]::Clear($raw, 0, $raw.Length) }
"#;

fn powershell(script: &str, input: &[u8]) -> io::Result<Vec<u8>> {
    let root =
        std::env::var_os("SystemRoot").ok_or_else(|| io::Error::other("SystemRoot missing"))?;
    let executable = Path::new(&root).join(r"System32\WindowsPowerShell\v1.0\powershell.exe");
    let mut child = Command::new(executable)
        .args(["-NoProfile", "-NonInteractive", "-Command", script])
        .creation_flags(CREATE_NO_WINDOW)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .spawn()?;
    let write = child.stdin.take().unwrap().write_all(input);
    let output = child.wait_with_output()?;
    write?;
    if !output.status.success() || output.stdout.is_empty() {
        return Err(io::Error::other("Windows identity operation failed"));
    }
    Ok(output.stdout)
}

pub fn load_identity(state: &Path) -> io::Result<(Vec<u8>, PrivateKeyDer<'static>)> {
    let path = state.join("identity.dpapi");
    if !path.exists() {
        let bytes = powershell(GENERATE, &[])?;
        let temp = state.join(format!("identity-{}.tmp", random_hex::<16>()?));
        let result = (|| {
            let mut file = crate::private_file()
                .write(true)
                .create_new(true)
                .open(&temp)?;
            file.write_all(&bytes)?;
            file.sync_all()?;
            drop(file);
            match fs::hard_link(&temp, &path) {
                Err(error) if error.kind() == io::ErrorKind::AlreadyExists => Ok(()),
                result => result,
            }
        })();
        if temp.exists() {
            fs::remove_file(temp)?;
        }
        result?;
    }
    let meta = fs::symlink_metadata(&path)?;
    if !meta.is_file()
        || meta.file_attributes() & REPARSE_POINT != 0
        || !(5..=8192).contains(&meta.len())
    {
        return Err(io::Error::other("invalid Windows identity"));
    }
    let bytes = fs::read(&path)?;
    let (length, bytes) = bytes
        .split_at_checked(4)
        .ok_or_else(|| io::Error::other("invalid Windows identity"))?;
    let size = u32::from_le_bytes(length.try_into().unwrap()) as usize;
    let (cert, protected) = bytes
        .split_at_checked(size)
        .ok_or_else(|| io::Error::other("invalid Windows identity"))?;
    let key = powershell(DECRYPT, protected)?;
    Ok((
        cert.to_vec(),
        PrivateKeyDer::Pkcs8(PrivatePkcs8KeyDer::from(key)),
    ))
}

#[repr(C)]
#[derive(Default)]
struct FileInfo {
    attributes: u32,
    timestamps: [u32; 6],
    volume: u32,
    size: [u32; 2],
    links: u32,
    index: [u32; 2],
}

#[link(name = "kernel32")]
unsafe extern "system" {
    fn GetFileInformationByHandle(file: RawHandle, info: *mut FileInfo) -> i32;
}

fn file_id(path: &Path) -> Option<(u32, [u32; 2])> {
    let file = crate::private_file().read(true).open(path).ok()?;
    let mut info = FileInfo::default();
    // The handle and writable output remain valid during the call.
    if unsafe { GetFileInformationByHandle(file.as_raw_handle(), &mut info) } == 0
        || info.attributes & (REPARSE_POINT | 0x10) != 0
    {
        return None;
    }
    Some((info.volume, info.index))
}

pub fn same_file(a: &Path, b: &Path) -> bool {
    file_id(a).is_some_and(|id| file_id(b) == Some(id))
}
