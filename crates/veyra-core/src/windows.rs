use crate::security::random_hex;
use rustls::pki_types::{PrivateKeyDer, PrivatePkcs8KeyDer};
use std::{
    fs, io,
    io::Write,
    os::windows::{
        fs::MetadataExt,
        io::{AsRawHandle, RawHandle},
    },
    path::Path,
};

const REPARSE_POINT: u32 = 0x400;
use zeroize::Zeroize;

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

fn generate_identity() -> io::Result<Vec<u8>> {
    let now = time::OffsetDateTime::now_utc();
    let mut params =
        rcgen::CertificateParams::new(vec!["veyra.local".into()]).map_err(io::Error::other)?;
    params.not_before = now - time::Duration::days(1);
    params.not_after = now + time::Duration::days(3650);
    params
        .distinguished_name
        .push(rcgen::DnType::CommonName, "Veyra");
    params.key_usages = vec![rcgen::KeyUsagePurpose::DigitalSignature];
    params.extended_key_usages = vec![rcgen::ExtendedKeyUsagePurpose::ServerAuth];
    let key =
        rcgen::KeyPair::generate_for(&rcgen::PKCS_ECDSA_P256_SHA256).map_err(io::Error::other)?;
    let cert = params.self_signed(&key).map_err(io::Error::other)?;
    let cert = cert.der().as_ref();
    let mut raw = key.serialize_der();
    let protected = dpapi(&mut raw, true);
    raw.zeroize();
    let mut identity = (cert.len() as u32).to_le_bytes().to_vec();
    identity.extend_from_slice(cert);
    identity.extend_from_slice(&protected?);
    Ok(identity)
}

#[repr(C)]
struct DataBlob {
    count: u32,
    data: *mut u8,
}

#[link(name = "crypt32")]
unsafe extern "system" {
    fn CryptProtectData(
        input: *const DataBlob,
        description: *const u16,
        entropy: *const DataBlob,
        reserved: *mut std::ffi::c_void,
        prompt: *mut std::ffi::c_void,
        flags: u32,
        output: *mut DataBlob,
    ) -> i32;
    fn CryptUnprotectData(
        input: *const DataBlob,
        description: *mut *mut u16,
        entropy: *const DataBlob,
        reserved: *mut std::ffi::c_void,
        prompt: *mut std::ffi::c_void,
        flags: u32,
        output: *mut DataBlob,
    ) -> i32;
}

fn dpapi(bytes: &mut [u8], protect: bool) -> io::Result<Vec<u8>> {
    let input = DataBlob {
        count: bytes.len().try_into().map_err(io::Error::other)?,
        data: bytes.as_mut_ptr(),
    };
    let mut output = DataBlob {
        count: 0,
        data: std::ptr::null_mut(),
    };
    // The input is readable for count bytes and the output is writable.
    // On success DPAPI allocates the output with LocalAlloc.
    let ok = unsafe {
        const UI_FORBIDDEN: u32 = 1;
        if protect {
            CryptProtectData(
                &input,
                std::ptr::null(),
                std::ptr::null(),
                std::ptr::null_mut(),
                std::ptr::null_mut(),
                UI_FORBIDDEN,
                &mut output,
            )
        } else {
            CryptUnprotectData(
                &input,
                std::ptr::null_mut(),
                std::ptr::null(),
                std::ptr::null_mut(),
                std::ptr::null_mut(),
                UI_FORBIDDEN,
                &mut output,
            )
        }
    };
    if ok == 0 {
        return Err(io::Error::last_os_error());
    }
    if output.data.is_null() {
        return Err(io::Error::other("DPAPI returned no key"));
    }
    // The validated output belongs to this process until LocalFree.
    let key = unsafe {
        let raw = std::slice::from_raw_parts_mut(output.data, output.count as usize);
        let key = raw.to_vec();
        raw.zeroize();
        LocalFree(output.data.cast());
        key
    };
    Ok(key)
}

pub fn load_identity(state: &Path) -> io::Result<(Vec<u8>, PrivateKeyDer<'static>)> {
    let path = state.join("identity.dpapi");
    if !path.exists() {
        let bytes = generate_identity()?;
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
    let key = dpapi(&mut protected.to_vec(), false)?;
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
    fn LocalFree(memory: *mut std::ffi::c_void) -> *mut std::ffi::c_void;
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
