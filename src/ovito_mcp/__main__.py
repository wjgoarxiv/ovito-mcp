"""Entry point: ``python -m ovito_mcp`` (registered as the ``ovito-mcp`` console script).

Order matters: stdout MUST be protected before OVITO's C++/Qt core is ever imported, or its
native writes to fd 1 corrupt the JSON-RPC stream.

Transport is selected by ``OVITO_MCP_TRANSPORT`` (``stdio`` default, or ``http``). The stdout guard
runs first in every case (harmless for http, mandatory for stdio).
"""

from __future__ import annotations

import os


def main() -> None:
    # 1) Redirect fd 1 -> devnull and move the JSON-RPC channel onto a private fd,
    #    BEFORE the OVITO worker thread (and thus `import ovito`) starts.
    from .stdio_guard import protect_stdout

    protect_stdout()

    # 2) Import + run the server on the requested transport.
    from .server import mcp

    transport = (os.environ.get("OVITO_MCP_TRANSPORT") or "stdio").strip().lower()
    if transport == "http":
        host = os.environ.get("OVITO_MCP_HOST") or "127.0.0.1"
        port = int(os.environ.get("OVITO_MCP_PORT") or 8000)
        mcp.run(transport="http", host=host, port=port)
    else:
        mcp.run()


if __name__ == "__main__":
    main()
