"""Entry point for the single-file PyInstaller build."""

import os
import sys

# Prefer the host system's trusted CA certificates on Linux.
if sys.platform.startswith("linux") and not os.environ.get("SSL_CERT_FILE"):
    for cafile in (
        "/etc/ssl/certs/ca-certificates.crt",
        "/etc/pki/tls/certs/ca-bundle.crt",
        "/etc/ssl/cert.pem",
    ):
        if os.path.isfile(cafile):
            os.environ["SSL_CERT_FILE"] = cafile
            break

from ps5hwcon.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
