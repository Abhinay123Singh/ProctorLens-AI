"""No password simulation. Local operator access requires an isolated loopback server."""
import os
import re

def local_allowed(st):
    if os.getenv("PL_LOCAL") != "1" or st.get_option("server.address") != "127.0.0.1":
        return False
    headers = st.context.headers
    host = headers.get("Host","").lower()
    return (st.context.ip_address in (None, "127.0.0.1") and not st.context.is_embedded
            and bool(re.fullmatch(r"(localhost|127\.0\.0\.1)(:\d+)?",host))
            and headers.get("Origin","").lower() == "http://" + host
            and not any(k.lower().startswith(("x-forwarded","forwarded")) for k in headers))
