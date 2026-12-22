# Security

Packdelta reads builds without extracting or executing their contents. It is intended for inspecting your own or trusted builds.

Scanning rejects attempts to escape the root directory, conflicting paths, and links inside archives. Regular file processing is bounded by the entry count, individual file size, and total data size. In the 1.0 branch, ZIP and TAR files are opened through a verified file descriptor; TAR is read through EOF within the decoded-byte limit to verify the end of the compressed stream. On systems that support descriptors, directory traversal uses operations relative to open directories without following links; on other systems, directory type and identity are checked before and after traversal. Do not modify files or directories during scanning: state checks are not complete protection against all concurrent changes. Format parsers still process metadata; Packdelta is not a secure sandbox for arbitrary malicious files.

Suspicious path checks are based on filenames, not secret detection in file contents. A successful check does not guarantee safety, authenticity, a digital signature, or absence of credentials. Reports contain filenames, sizes, and hashes. Review them before sharing.

Security fixes are released for the latest version. Report suspected vulnerabilities using GitHub's private reporting form if enabled for the repository. Do not attach real credentials or user files. If private reporting is unavailable, open a brief issue requesting a private contact channel without disclosing vulnerability details.
