# Security

Packdelta reads build artifacts without extracting or executing them. It is intended for inspecting artifacts you build or otherwise trust.

The scanner rejects path traversal, conflicting paths and archive link entries. Entry, file and total byte limits bound regular payload processing. Archive format parsers still process metadata; Packdelta is not a hardened sandbox for arbitrary hostile files.

Sensitive-path checks are based on filenames, not secret contents. A passing result does not certify that a release is safe, signed, authentic or free of credentials. Reports expose names, sizes and file hashes. Review them before sharing.

Only the latest release receives security fixes. Please report suspected vulnerabilities through the repository's private vulnerability reporting feature, if enabled. Do not include actual credentials or customer files. If private reporting is not available, open a minimal issue asking for a private contact channel without disclosing the exploit.
