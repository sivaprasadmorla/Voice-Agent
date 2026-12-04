from datetime import datetime
from base64 import b64encode
from pathlib import Path
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET

from fastapi.testclient import TestClient
import httpx
import pytest
from twilio.request_validator import RequestValidator

from backend.app.config import Settings
from backend.app import phone as phone_module
from backend.app.main import create_app as dashboard_app
from backend.app.phone import create_app
from backend.app.services.audio import make_wave
from backend.app.services.errors import SpeechUnavailable
from backend.app.services.voice_pipeline import VoicePipeline
from backend.app.schemas.knowledge import CallAnswers

ORIGIN = "https://phone.example.com"
TOKEN = "synthetic-test-token"
INCOMING = "/twilio/calls/incoming"


def callback(client, path, sid, speech=None, digits=None):
    payload = {"CallSid": sid}
    if speech is not None:
        payload["SpeechResult"] = speech
    if digits is not None:
        payload["Digits"] = digits
    signature = RequestValidator(TOKEN).compute_signature(ORIGIN + path, payload)
    result = client.post(path, data=payload, headers={"X-Twilio-Signature": signature}).raise_for_status()
    return ET.fromstring(result.content)


def gather_path(response, locale="en-US"):
    gather = response.find("Gather")
    assert gather.attrib["input"] == "speech"
    assert gather.attrib["language"] == locale
    return urlsplit(gather.attrib["action"]).path


def test_signed_call_books_once_and_appears_in_the_dashboard(tmp_path):
    settings = Settings(database_path=tmp_path / "phone.sqlite3", phone_public_url=ORIGIN, twilio_auth_token=TOKEN, phone_languages=("en",))
    phone = VoicePipeline.from_settings(settings)
    phone.bookings.clock = lambda: datetime(2027, 1, 4, 2)
    dashboard = VoicePipeline.from_settings(settings)
    sid = "CA" + "a" * 32
    with TestClient(create_app(settings, phone)) as client, TestClient(dashboard_app(dashboard), base_url="http://localhost") as staff:
        assert client.post(INCOMING, data={"CallSid": sid}).status_code == 403
        assert client.post(INCOMING, data={"CallSid": sid}, headers={"X-Twilio-Signature": "invalid"}).status_code == 403
        assert client.get("/admin/overview").status_code == 404

        response = callback(client, INCOMING, sid)
        assert "Thank you for calling BrightSmile Dental Clinic" in response.findtext("Say")
        assert response.find("Say").attrib["language"] == "en-US"
        assert gather_path(callback(client, INCOMING, sid)) == gather_path(response)
        row, = staff.get("/admin/conversations").raise_for_status().json()
        assert row["last_mode"] == "phone" and row["turn_count"] == 1

        for speech, expected in [
            ("Are you open Sunday?", "closed on Sunday"),
            ("I'd like to book dental cleaning", "What date"),
            ("Tuesday", "9:00 AM"),
            ("nine a.m.", "What name"),
            ("My name is Synthetic Caller", "Say 'confirm booking'"),
            ("Confirm booking.", "is confirmed"),
        ]:
            path = gather_path(response)
            response = callback(client, path, sid, speech)
            assert expected in response.findtext("Say")
        retry = callback(client, path, sid, "Confirm booking.")
        assert ET.tostring(retry) == ET.tostring(response)
        assert staff.get("/admin/overview").json()["metrics"]["confirmed_appointments"] == 1
        row, = staff.get("/admin/conversations").raise_for_status().json()
        assert row["turn_count"] == 7
        assert callback(client, gather_path(response), sid, "Goodbye.").find("Hangup") is not None


def test_calls_keep_separate_state_and_end_after_two_silent_turns(tmp_path):
    settings = Settings(database_path=tmp_path / "phone.sqlite3", phone_public_url=ORIGIN, twilio_auth_token=TOKEN, phone_languages=("en",))
    first, second = "CA" + "1" * 32, "CA" + "2" * 32
    with TestClient(create_app(settings)) as client:
        response = callback(client, INCOMING, first)
        response = callback(client, gather_path(response), first)
        assert "didn't hear" in response.findtext("Say")
        assert callback(client, gather_path(response), first).find("Hangup") is not None

        response = callback(client, INCOMING, second)
        response = callback(client, gather_path(response), second, "Dental cleaning")
        assert "1,500 rupees" in response.findtext("Say")
        response = callback(client, gather_path(response), second, "How long?")
        assert "45 minutes" in response.findtext("Say")


def test_clone_plays_on_the_same_call_and_falls_back_if_generation_fails(tmp_path, monkeypatch):
    sample = tmp_path / "reference.wav"
    settings = Settings(
        database_path=tmp_path / "cloned-phone.sqlite3", phone_public_url=ORIGIN,
        twilio_auth_token=TOKEN, phone_voice_sample=sample, phone_languages=("en",),
    )
    rendered = []
    clip = make_wave(b"\x00\x11" * 800, 8000)

    class TestClone:
        def __init__(self, config):
            assert config.phone_voice_sample == sample

        def synthesize(self, text):
            rendered.append(text)
            if "didn't hear" in text:
                raise SpeechUnavailable("test error")
            return clip

    monkeypatch.setattr(phone_module, "LocalVoiceClone", TestClone)
    sid = "CA" + "3" * 32
    with TestClient(create_app(settings)) as client:
        answer = callback(client, INCOMING, sid)
        assert answer.find("Say") is None
        url = answer.findtext("Play")
        assert url.startswith(ORIGIN + "/twilio/calls/media/")
        media = client.get(urlsplit(url).path).raise_for_status()
        assert media.headers["content-type"] == "audio/wav" and media.content == clip
        assert "no-store" in media.headers["cache-control"]
        assert client.get("/twilio/calls/media/invalid.wav").status_code == 404

        step = gather_path(answer)
        turn = callback(client, step, sid, "Are you open Sunday?")
        assert turn.findtext("Play") != url and turn.find("Say") is None
        assert callback(client, step, sid, "Are you open Sunday?").findtext("Play") == turn.findtext("Play")
        assert len(rendered) == 2 and "closed on Sunday" in rendered[1]
        fallback = callback(client, gather_path(turn), sid)
        assert fallback.find("Play") is None and "didn't hear" in fallback.findtext("Say")
        closing = callback(client, gather_path(fallback), sid, "Goodbye.")
        assert closing.find("Hangup") is not None and closing.find("Play") is not None


def test_callers_pick_a_language_and_keep_it_for_all_turns(tmp_path):
    settings = Settings(database_path=tmp_path / "bilingual.sqlite3", phone_public_url=ORIGIN, twilio_auth_token=TOKEN,
                        phone_language_selection="keypad")
    telugu_sid, english_sid = "CA" + "4" * 32, "CA" + "5" * 32
    with TestClient(create_app(settings)) as client:
        menu = callback(client, INCOMING, telugu_sid).find("Gather")
        assert menu.attrib["input"] == "dtmf"
        assert [line.attrib["language"] for line in menu.findall("Say")] == ["en-US", "te-IN"]
        selection = urlsplit(menu.attrib["action"]).path
        hello = callback(client, selection, telugu_sid, digits="2")
        assert "నమస్కారం!" in hello.findtext("Say")
        assert hello.find("Say").attrib["voice"] == settings.phone_telugu_voice
        assert hello.find("Gather").attrib["speechModel"] == "googlev2_short"
        step = gather_path(hello, "te-IN")
        assert ET.tostring(callback(client, selection, telugu_sid, digits="2")) == ET.tostring(hello)
        reply = callback(client, step, telugu_sid, "పళ్లు శుభ్రం చేయడానికి ఎంత అవుతుంది?")
        assert "వెయ్యి ఐదు వందల రూపాయలు" in reply.findtext("Say")
        step = gather_path(reply, "te-IN")
        reply = callback(client, step, telugu_sid, "ఆదివారం ఓపెన్ ఉంటుందా?")
        assert "ఆదివారం క్లినిక్ మూసి ఉంటుంది" in reply.findtext("Say")
        assert "ఉదయం తొమ్మిది నుంచి సాయంత్రం ఆరు వరకు" in reply.findtext("Say")
        farewell = callback(client, gather_path(reply, "te-IN"), telugu_sid, "సరే బై.")
        assert farewell.find("Hangup") is not None and farewell.find("Say").attrib["language"] == "te-IN"

        callback(client, INCOMING, english_sid)
        greeting = callback(client, selection, english_sid)
        assert "Thank you for calling" in greeting.findtext("Say")
        assert gather_path(greeting)


def test_signed_call_retrieves_current_public_answers_in_the_selected_language(tmp_path):
    settings = Settings(database_path=tmp_path / "rag.sqlite3", phone_public_url=ORIGIN, twilio_auth_token=TOKEN,
                        phone_language_selection="keypad")
    staff = VoicePipeline.from_settings(settings)
    index = staff.receptionist.knowledge
    if not index.model.ready:
        pytest.skip("The optional local embedding model is not installed.")
    pytest.importorskip("onnxruntime")
    payload = CallAnswers.model_validate_json(Path("sample_data/call-answers.json").read_text(encoding="utf-8"))
    index.replace(payload)
    sid = "CA" + "6" * 32
    with TestClient(create_app(settings)) as phone, TestClient(dashboard_app(staff), base_url="http://localhost") as dashboard:
        menu = callback(phone, INCOMING, sid).find("Gather")
        hello = callback(phone, urlsplit(menu.attrib["action"]).path, sid, digits="2")
        prompt = "మొదట రావాలంటే పాత పళ్ళ రిపోర్టులు కావాలా?"
        reply = callback(phone, gather_path(hello, "te-IN"), sid, prompt)
        assert reply.findtext("Say") == payload.answers[3].answer
        row, = dashboard.get("/admin/conversations").raise_for_status().json()
        detail = dashboard.get("/admin/conversations/" + row["id"]).raise_for_status().json()
        assert detail["turns"][1]["source"] == "knowledge"

        fallback = callback(phone, gather_path(reply, "te-IN"), sid, "విజయవాడలో వర్షం పడుతుందా?")
        assert "ఇంకోసారి చెప్పగలరా?" in fallback.findtext("Say")
        urgent = callback(phone, gather_path(fallback, "te-IN"), sid, "ఊపిరి ఆడటం లేదు")
        assert "అత్యవసర సేవలను" in urgent.findtext("Say")

        dashboard.put("/admin/knowledge/answers", json={"answers": []}).raise_for_status()
        reply = callback(phone, gather_path(urgent, "te-IN"), sid, prompt)
        assert "ఇంకోసారి చెప్పగలరా?" in reply.findtext("Say")


def test_optional_telugu_provider_plays_wav_and_falls_back_when_unavailable(tmp_path, monkeypatch):
    settings = Settings(
        database_path=tmp_path / "native.sqlite3", phone_public_url=ORIGIN,
        twilio_auth_token=TOKEN, phone_languages=("te",), sarvam_api_key="test-key",
    )
    audio = make_wave(b"\x00\x11" * 800, 16000)
    requests = []

    def convert(url, *, headers, json, timeout):
        assert headers["api-subscription-key"] == "test-key"
        requests.append(json)
        if len(requests) == 1:
            return httpx.Response(200, json={"audios": [b64encode(audio).decode()]}, request=httpx.Request("POST", url))
        return httpx.Response(503, request=httpx.Request("POST", url))

    monkeypatch.setattr("backend.app.services.sarvam_speech.httpx.post", convert)
    sid = "CA" + "7" * 32
    with TestClient(create_app(settings)) as client:
        greeting = callback(client, INCOMING, sid)
        assert requests[0]["language_code"] == "te-IN"
        assert requests[0]["speaker"] == settings.sarvam_telugu_speaker
        assert "నమస్కారం!" in requests[0]["text"]
        assert client.get(urlsplit(greeting.findtext("Play")).path).content == audio
        reply = callback(client, gather_path(greeting, "te-IN"), sid, "ఆదివారం ఓపెన్ ఉంటుందా?")
        assert "ఆదివారం క్లినిక్ మూసి ఉంటుంది" in reply.findtext("Say")


def test_automatic_phone_replies_follow_the_caller_and_share_booking_state(tmp_path):
    settings = Settings(database_path=tmp_path / "automatic.sqlite3", phone_public_url=ORIGIN, twilio_auth_token=TOKEN)
    pipeline = VoicePipeline.from_settings(settings)
    pipeline.bookings.clock = lambda: datetime(2027, 1, 4, 2)
    sid = "CA" + "8" * 32
    with TestClient(create_app(settings, pipeline)) as client:
        response = callback(client, INCOMING, sid)
        assert [say.attrib["language"] for say in response.findall("Say")] == ["en-US", "te-IN"]
        assert response.find("Gather").attrib["speechModel"] == "deepgram_nova-3"
        for text, locale, expected in [
            ("I'd like to book dental cleaning", "en-US", "What date"),
            ("మంగళవారం", "te-IN", "ఖాళీ ఉందండీ"),
            ("nine a.m.", "en-US", "What name"),
            ("నా పేరు లావణ్య", "te-IN", "నిర్ధారించండి"),
            ("Okay.", "te-IN", "నిర్ధారించండి"),
            ("Confirm booking.", "en-US", "is confirmed"),
        ]:
            response = callback(client, gather_path(response, "multi"), sid, text)
            assert expected in response.findtext("Say")
            assert response.find("Say").attrib["language"] == locale
        appointment, = pipeline.bookings.list_appointments(day=None, status=None, limit=10, offset=0)
        assert appointment.customer_name == "లావణ్య"


def test_tenglish_answers_both_languages_through_google_achernar(tmp_path, monkeypatch):
    settings = Settings(
        database_path=tmp_path / "tenglish.sqlite3", phone_public_url=ORIGIN,
        twilio_auth_token=TOKEN, reply_style="tenglish", google_tts_project="example-test-project",
    )
    audio = make_wave(b"\x00\x11" * 800, 16000)
    requests = []

    def synthesize(url, *, headers, json, timeout):
        requests.append(json)
        return httpx.Response(200, json={"audioContent": b64encode(audio).decode()}, request=httpx.Request("POST", url))

    monkeypatch.setattr("backend.app.services.google_speech.GoogleTeluguSpeech._headers", lambda _self: {})
    monkeypatch.setattr("backend.app.services.google_speech.httpx.post", synthesize)
    sid = "CA" + "9" * 32
    with TestClient(create_app(settings)) as client:
        response = callback(client, INCOMING, sid)
        assert "చెప్పండి, మీకు ఏం సహాయం కావాలి?" in requests[-1]["input"]["text"]
        for question in ("Is the clinic open on Sunday?", "ఆదివారం క్లినిక్ ఓపెన్ ఉంటుందా?"):
            response = callback(client, gather_path(response, "multi"), sid, question)
            assert "ఆదివారం క్లినిక్ మూసి ఉంటుంది." in requests[-1]["input"]["text"]
            assert "ఉదయం తొమ్మిది నుంచి సాయంత్రం ఆరు వరకు తెరిచి ఉంటుంది" in requests[-1]["input"]["text"]
            assert requests[-1]["voice"] == {"name": "te-IN-Chirp3-HD-Achernar", "languageCode": "te-IN"}
            assert client.get(urlsplit(response.findtext("Play")).path).content == audio
