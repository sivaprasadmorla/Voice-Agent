import asyncio
from contextlib import asynccontextmanager
from dataclasses import replace

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.concurrency import run_in_threadpool

from .api.admin import admin_routes
from .api.bookings import automation_routes, booking_routes
from .api.voice import voice_routes
from .config import ROOT, Settings
from .services.errors import VoiceDeskError
from .services.speech_to_text import SpeechToText
from .services.voice_pipeline import VoicePipeline


def create_app(pipeline: VoicePipeline | None = None) -> FastAPI:
    phone_configured = False
    phone_voice_configured = False
    phone_languages = ("en",)
    phone_language_selection = "keypad"
    alternate = None
    detector = None
    quick_detector = None
    if pipeline is None:
        settings = Settings.from_env()
        phone_configured = settings.phone_configured
        phone_voice_configured = settings.phone_voice_configured
        phone_languages = settings.phone_languages
        phone_language_selection = settings.phone_language_selection
        pipeline = VoicePipeline.from_settings(settings)
        alternate = pipeline.with_language(settings, "te" if settings.language == "en" else "en")
        detector = SpeechToText(replace(settings, language="en", whisper_model="small"))
        tiny = SpeechToText(replace(settings, language="en", whisper_model="tiny"))
        if tiny.files_present:
            quick_detector = tiny
    automation = pipeline.automation

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if pipeline.receptionist.business.public_information_only and pipeline.receptionist.knowledge is not None:
            await run_in_threadpool(pipeline.receptionist.knowledge.warm)
        if quick_detector is not None and alternate is not None:
            for speech in (quick_detector, pipeline.stt, alternate.stt):
                await run_in_threadpool(speech.preload)
        stop = asyncio.Event()
        worker = None
        if automation is not None and automation.configured:
            worker = asyncio.create_task(automation.run(stop))
        try:
            yield
        finally:
            if worker is not None:
                stop.set()
                await worker

    app = FastAPI(
        title="VoiceDesk AI", version="0.4.0", description="Local voice receptionist.",
        lifespan=lifespan,
    )
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])

    @app.exception_handler(VoiceDeskError)
    async def voice_error(_request: Request, exc: VoiceDeskError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status, content={"error": {"code": exc.code, "message": str(exc)}}
        )

    app.include_router(voice_routes(
        pipeline, phone_configured=phone_configured, phone_voice_configured=phone_voice_configured,
        phone_languages=phone_languages, alternate=alternate,
        detector=detector, quick_detector=quick_detector, phone_language_selection=phone_language_selection,
    ))
    if pipeline.bookings is not None:
        app.include_router(booking_routes(lambda: pipeline.bookings))
    if automation is not None:
        app.include_router(automation_routes(automation))
    if pipeline.activity is not None and pipeline.knowledge_dir is not None:
        app.include_router(admin_routes(pipeline))
    ui = ROOT / "frontend" / "dist"
    if (ui / "index.html").is_file():
        app.mount("/app", StaticFiles(directory=ui, html=True), name="web")

        @app.get("/", include_in_schema=False)
        def open_app():
            return RedirectResponse("/app/")
    return app


app = create_app()
