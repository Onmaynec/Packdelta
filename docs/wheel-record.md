# Verify RECORD in Python wheels

```sh
packdelta verify-wheel package-1.0.0-py3-none-any.whl
packdelta verify-wheel package-1.0.0-py3-none-any.whl --format json
```

The command accepts a `.whl` file, finds the single root `*.dist-info` directory, and verifies RECORD entries against actual ZIP contents. It uses the [wheel specification](https://packaging.python.org/en/latest/specifications/binary-distribution-format/) and the CSV format from the [Python installed metadata specification](https://packaging.python.org/en/latest/specifications/recording-installed-packages/).

Regular files require a valid URL-safe Base64 hash without padding and a decimal size. SHA-256, SHA-384, SHA-512, SHA3-256/384/512, BLAKE2b, and BLAKE2s with their standard output lengths are supported. MD5, SHA-1, missing hashes, and other unsupported algorithms are not accepted. An additional hash is calculated only for files that specify that algorithm.

RECORD itself must be listed with an empty hash; size may be empty and is verified if supplied. Legacy RECORD.jws and RECORD.p7s may be present but must not be listed. Their signatures are not checked. METADATA and WHEEL presence, missing entries, and unexpected entries are also checked. Inconsistent data returns code 1; unreadable input, ambiguous structure, unsafe paths, duplicate entries, unsupported CSV format, or exceeded limits return code 2.

RECORD size is limited to 32 MiB and general scan limits. Row count is limited by `--max-entries`. No extraction, installation, or execution is required.

JSON contains `passed`, `record_rows`, `verified_files` (files with successfully verified hash and size, excluding RECORD and signatures), `findings`, and `finding_counts`.

Verification does not replace verifying package provenance, digital signatures, wheel filename consistency, and compatibility requirements. An attacker could modify contents and generate a new RECORD. Verify packages from a trusted source.
