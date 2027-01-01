# Working on Veyra

- Keep the Android–Linux interoperability path buildable with the locked Rust dependencies and the declared Android toolchain.
- Treat the network, DNS-SD records, media metadata, URLs and file names as untrusted. Keep cryptography in established libraries.
- Update the versioned protocol, schema and interoperability tests together when changing the wire format.
- Record test results and platform support from observed runs in the test report and compatibility matrix.
- Keep keys, credentials, build outputs and user data out of commits.
