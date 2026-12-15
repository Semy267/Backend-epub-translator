import socketio
from app.core.config import settings

sio = socketio.AsyncServer(
    async_mode="asgi",
    cors_allowed_origins=settings.get_allowed_origins(),
)

socket_app = socketio.ASGIApp(
    sio,
    socketio_path="",
)


@sio.event
async def connect(sid, environ):
    pass


@sio.event
async def disconnect(sid):
    pass


@sio.event
async def join(sid, data):
    room = data.get("room") if isinstance(data, dict) else None
    if room:
        await sio.enter_room(sid, room)


@sio.event
async def leave(sid, data):
    room = data.get("room") if isinstance(data, dict) else None
    if room:
        await sio.leave_room(sid, room)
