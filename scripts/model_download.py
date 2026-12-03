"""Open pinned model assets using the host's trusted certificates."""
import os
import ssl
import sys
from urllib.request import urlopen


def open_asset(request, timeout=90):
    if sys.platform != "darwin":
        return urlopen(request, timeout=timeout)
    try:
        import truststore
    except ImportError:
        # Existing developer installations can still use their configured Python CA file.
        return urlopen(request, timeout=timeout)
    context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    if cafile := os.environ.get("SSL_CERT_FILE"):
        context.load_verify_locations(cafile=cafile)
    return urlopen(request, timeout=timeout, context=context)
