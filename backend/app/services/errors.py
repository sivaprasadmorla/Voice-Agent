class VoiceDeskError(Exception):
    code = "voicedesk_error"
    status = 400


class InvalidAudio(VoiceDeskError):
    code = "invalid_audio"
    status = 422


class AudioTooLarge(VoiceDeskError):
    code = "audio_too_large"
    status = 413


class NoSpeech(VoiceDeskError):
    code = "no_speech"
    status = 422


class SpeechUnavailable(VoiceDeskError):
    code = "speech_unavailable"
    status = 503


class DeviceUnavailable(VoiceDeskError):
    code = "device_unavailable"
    status = 503


class SessionNotFound(VoiceDeskError):
    code = "session_not_found"
    status = 404


class BookingError(VoiceDeskError):
    pass


class BookingInvalid(BookingError):
    code = "booking_invalid"
    status = 422


class BookingNotFound(BookingError):
    code = "booking_not_found"
    status = 404


class BookingConflict(BookingError):
    code = "booking_conflict"
    status = 409


class BookingExpired(BookingError):
    code = "booking_expired"
    status = 410


class DatabaseBusy(BookingError):
    code = "database_busy"
    status = 503
