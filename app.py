"""AirSense: live forest fires and fire weather for Northeast India."""
import logging
import os
from pathlib import Path

os.environ.setdefault("GRADIO_ANALYTICS_ENABLED", "False")      # before gradio is imported

from fastapi import HTTPException, Query
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from gradio import Server
from starlette.concurrency import run_in_threadpool

from airsense import live
from airsense.geo import states_of
from airsense.weather import MODEL

# The Space runs on ZeroGPU hardware, which wants one @spaces.GPU function at
# startup. Everything here runs on the CPU, so this one is never called.
try:
    import spaces

    @spaces.GPU
    def _zerogpu_marker():
        return None
except ImportError:
    pass

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
WEB = Path(__file__).parent / "web"
app = Server(title="AirSense")
app.add_middleware(GZipMiddleware, minimum_size=2000)


@app.get("/api/live")
def get_live():
    return {"fires": live.FIRES.view(), "outlook": live.OUTLOOK.view()}


@app.get("/api/place")
async def get_place(lat: float = Query(ge=21, le=30), lon: float = Query(ge=87, le=98)):
    state = states_of([lat], [lon])[0]
    if state is None:
        raise HTTPException(404, "Outside the eight Northeast states")
    try:
        found = await run_in_threadpool(live.place, lat, lon)
    except Exception as e:
        logging.getLogger("airsense").warning("place lookup failed: %s", type(e).__name__)
        raise HTTPException(503, "The weather service did not answer. Try again in a minute.")
    return {"lat": lat, "lon": lon, "state": state, "today": live.today().isoformat(), **found}


@app.get("/api/model")
def get_model():
    return MODEL.card


@app.get("/")
def home():
    return FileResponse(WEB / "index.html", headers={"Cache-Control": "no-cache"})


app.mount("/web", StaticFiles(directory=WEB), name="web")

if __name__ == "__main__":
    live.start()
    app.launch(server_name=os.environ.get("GRADIO_SERVER_NAME", "0.0.0.0" if os.environ.get("SPACE_ID") else "127.0.0.1"),
               server_port=int(os.environ.get("PORT", 7860)))
