"""The HTTP and WebSocket surface. It holds no rules: it calls AccessController and the database."""

import asyncio
import secrets
import time
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from pathlib import Path

import database
from access import AccessController
from contract import (
    AccessEventOut,
    CardIn,
    CardOut,
    CardPatch,
    DoorOut,
    EmergencyIn,
    HealthOut,
    ScanIn,
    UnlockIn,
)
from door_control import DoorControl
from fastapi import (
    APIRouter,
    Depends,
    FastAPI,
    Header,
    HTTPException,
    Query,
    Request,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi import Path as PathParam
from fastapi.responses import FileResponse, JSONResponse
from rfid_reader import FakeReader
from sqlalchemy.engine import Engine

HEARTBEAT_SECONDS = 5.0


class EventHub:
    """Fans server events out to every connected WebSocket."""

    def __init__(self) -> None:
        self._queues: set[asyncio.Queue[dict]] = set()

    def publish(self, message: dict) -> None:
        for queue in self._queues:
            queue.put_nowait(message)

    def subscribe(self) -> asyncio.Queue[dict]:
        queue: asyncio.Queue[dict] = asyncio.Queue()
        self._queues.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[dict]) -> None:
        self._queues.discard(queue)


@dataclass
class Services:
    hardware: str
    engine: Engine
    controller: AccessController
    doors: DoorControl
    hub: EventHub
    fake_readers: dict[int, FakeReader]  # empty with real hardware


def create_app(
    api_key: str,
    hardware: str,
    lifespan: Callable[[FastAPI], AbstractAsyncContextManager[None]],
) -> FastAPI:
    app = FastAPI(title="Smart Hotel Key Card", lifespan=lifespan)

    def services(request: Request) -> Services:
        return request.app.state.services

    def check_key(x_api_key: str = Header(default="")) -> None:
        if not secrets.compare_digest(x_api_key, api_key):
            raise HTTPException(status_code=401, detail="bad or missing X-API-Key")

    @app.exception_handler(database.InvalidCard)
    async def invalid_card(request: Request, exc: database.InvalidCard) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=422)

    @app.exception_handler(database.CardNotFound)
    async def card_not_found(request: Request, exc: database.CardNotFound) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=404)

    api = APIRouter(prefix="/api/v1", dependencies=[Depends(check_key)])

    @api.get("/health")
    async def health(sv: Services = Depends(services)) -> HealthOut:
        return HealthOut(status="ok", hardware=sv.hardware, emergency=sv.controller.emergency)  # type: ignore[arg-type]

    @api.get("/doors")
    async def doors(sv: Services = Depends(services)) -> list[DoorOut]:
        with database.session(sv.engine) as s:
            rows = database.list_doors(s)
        return [DoorOut(id=d.id, name=d.name, unlocked=sv.doors.is_unlocked(d.id)) for d in rows]

    @api.post("/doors/{door_id}/unlock")
    async def unlock(
        body: UnlockIn, door_id: int = PathParam(ge=1, le=2), sv: Services = Depends(services)
    ) -> None:
        sv.controller.manual_unlock(door_id, body.seconds, actor="app")

    @api.get("/cards")
    async def cards(sv: Services = Depends(services)) -> list[CardOut]:
        with database.session(sv.engine) as s:
            return [CardOut.model_validate(c) for c in database.list_cards(s)]

    @api.post("/cards", status_code=201)
    async def add_card(body: CardIn, sv: Services = Depends(services)) -> CardOut:
        with database.session(sv.engine) as s:
            card = database.add_card(s, body.uid, body.label, body.role, body.door_id)
        return CardOut.model_validate(card)

    @api.patch("/cards/{uid}")
    async def patch_card(uid: str, body: CardPatch, sv: Services = Depends(services)) -> CardOut:
        with database.session(sv.engine) as s:
            card = database.update_card(s, uid.upper(), body.model_dump(exclude_unset=True))
        return CardOut.model_validate(card)

    @api.get("/events")
    async def events(
        before: int | None = None,
        limit: int = Query(default=50, ge=1, le=500),
        sv: Services = Depends(services),
    ) -> list[AccessEventOut]:
        with database.session(sv.engine) as s:
            return [AccessEventOut.from_row(e) for e in database.list_events(s, before, limit)]

    @api.get("/events/{event_id}/snapshot")
    async def snapshot(event_id: int, sv: Services = Depends(services)) -> FileResponse:
        with database.session(sv.engine) as s:
            event = database.get_event(s, event_id)
        if event is None or event.snapshot_path is None or not Path(event.snapshot_path).exists():
            raise HTTPException(status_code=404, detail="no snapshot for this event")
        return FileResponse(event.snapshot_path, media_type="image/jpeg")

    @api.post("/emergency")
    async def emergency(body: EmergencyIn, sv: Services = Depends(services)) -> EmergencyIn:
        sv.controller.set_emergency(body.active, actor="app")
        return body

    app.include_router(api)

    if hardware == "fake":

        @app.post("/dev/scan", dependencies=[Depends(check_key)])
        async def dev_scan(body: ScanIn, sv: Services = Depends(services)) -> None:
            sv.fake_readers[body.door_id].scan(body.uid)
            await asyncio.sleep(0)  # let the loop run the scan the reader just queued

    @app.websocket("/ws")
    async def ws(websocket: WebSocket) -> None:
        if not secrets.compare_digest(websocket.headers.get("x-api-key", ""), api_key):
            await websocket.close(code=1008)
            return
        await websocket.accept()
        queue = websocket.app.state.services.hub.subscribe()
        try:
            while True:
                try:
                    message = await asyncio.wait_for(queue.get(), HEARTBEAT_SECONDS)
                except TimeoutError:
                    message = {"type": "heartbeat", "ts": time.time()}
                await websocket.send_json(message)
        except WebSocketDisconnect:
            pass
        finally:
            websocket.app.state.services.hub.unsubscribe(queue)

    return app
