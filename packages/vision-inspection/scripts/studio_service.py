"""Run the private Vision HTTP worker owned by the local CAD Studio process."""

from __future__ import annotations

import hmac
import os
import socket
import threading

import uvicorn
from fastapi import Request
from fastapi.responses import Response
from starlette.middleware.base import RequestResponseEndpoint

from manufacturing_vision_studio.api import create_app


def main() -> None:
    token = os.environ["MVS_STUDIO_BRIDGE_TOKEN"].encode("ascii")
    app = create_app()

    @app.middleware("http")
    async def require_studio_worker_token(
        request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        supplied = request.headers.get("x-studio-bridge-token", "").encode("utf-8")
        if not hmac.compare_digest(token, supplied):
            return Response(status_code=403)
        return await call_next(request)

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()

        class StudioServer(uvicorn.Server):
            async def startup(self, sockets: list[socket.socket] | None = None) -> None:
                await super().startup(sockets)
                if self.started:
                    # The parent reads exactly one readiness line from its own child's stdout.
                    print(listener.getsockname()[1], flush=True)

        server = StudioServer(uvicorn.Config(app, access_log=False, log_level="warning"))

        def watch_parent() -> None:
            # EOF also covers a killed Node process whose shutdown hooks never ran.
            os.read(0, 1)
            server.should_exit = True

        threading.Thread(target=watch_parent, daemon=True).start()
        server.run(sockets=[listener])


if __name__ == "__main__":
    main()
