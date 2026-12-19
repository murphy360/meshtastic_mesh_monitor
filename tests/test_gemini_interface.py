from gemini_interface import DEFAULT_MODEL, GeminiInterface


class FakeChat:
    def __init__(self, log):
        self.log = log

    def send_message(self, message):
        self.log.append(message)
        return type("Response", (), {"text": f"re: {message}"})()


class FakeChats:
    def __init__(self):
        self.created = 0

    def create(self, model, config):
        self.created += 1
        return FakeChat([])


class FakeClient:
    def __init__(self):
        self.chats = FakeChats()


def make(env=None):
    gemini = GeminiInterface(env=env or {})
    return gemini


def test_without_api_key_ai_is_off_and_returns_none():
    gemini = make()
    assert not gemini.enabled
    assert gemini.generate_response("hello", 0) is None
    assert gemini.generate_response("hello", 0, "ABCD") is None


def test_model_is_configurable():
    assert make().model == DEFAULT_MODEL
    assert make({"GEMINI_MODEL": "gemini-x"}).model == "gemini-x"


def enabled(env):
    gemini = make(env)
    gemini.gemini_client = FakeClient()
    gemini._create_channel_chats()
    return gemini


def test_private_chats_are_bounded():
    gemini = enabled({"GEMINI_MAX_PRIVATE_CHATS": "2"})
    for name in ("A", "B", "C"):
        assert gemini.generate_response("hi", 0, name) == "re: hi"
    assert list(gemini.private_chats) == ["B", "C"]


def test_chat_starts_over_after_max_turns():
    gemini = enabled({"GEMINI_MAX_CHAT_TURNS": "2"})
    created = gemini.gemini_client.chats.created
    for _ in range(3):
        gemini.generate_response("hi", 0, "A")
    # One chat for A at first, and a fresh one on the third turn
    assert gemini.gemini_client.chats.created == created + 2


def test_errors_return_none():
    gemini = enabled({})

    def boom(message):
        raise RuntimeError("model retired")

    gemini.public_chat.send_message = boom
    assert gemini.generate_response("hi", 0) is None
