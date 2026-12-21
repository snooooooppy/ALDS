"""Route the two independent apps on the Playwright test port only."""

from pathlib import Path
from tempfile import TemporaryDirectory

from starlette.types import ASGIApp, Receive, Scope, Send

from alds.bootstrap.application import create_app as clinical
from commercial.application import create_app as commercial


def create_app() -> ASGIApp:
    temp = TemporaryDirectory(prefix="alds-commercial-test-")
    main = clinical()
    other = commercial(Path(temp.name))

    async def router(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["path"].startswith("/commercial/api/"):
            stripped = scope["path"].removeprefix("/commercial")
            await other(dict(scope, path=stripped, raw_path=stripped.encode()), receive, send)
        elif scope["type"] == "lifespan":
            with temp:
                await main(scope, receive, send)
        else:
            await main(scope, receive, send)

    return router
