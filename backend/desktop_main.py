"""The window starts this. It prints PORT= and then serves until killed."""

import os
import socket

from backend.main import serve


def pick_port():
    raw = (os.environ.get("CAPBURN_PORT") or "").strip()
    if raw and raw != "0":
        return int(raw)
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def main():
    port = pick_port()
    # the window reads this one line, then opens
    print("PORT=%s" % port, flush=True)
    serve(port=port)


if __name__ == "__main__":
    main()
