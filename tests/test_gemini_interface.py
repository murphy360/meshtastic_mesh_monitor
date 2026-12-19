from gemini_interface import DEFAULT_MODEL, GeminiInterface


class FakeChat:
    def __init__(self, config):
        self.config = config

    def send_message(self, message):
        return type("Response", (), {"text": f"re: {message}"})()


class FakeChats:
    def __init__(self):
        self.created = []

    def create(self, model, config):
        chat = FakeChat(config)
        self.created.append(chat)
        return chat


class FakeClient:
    def __init__(self):
        self.chats = FakeChats()


def enabled(env=None):
    gemini = GeminiInterface(env=env or {})
    gemini.gemini_client = FakeClient()
    return gemini


def test_without_api_key_ai_is_off_and_returns_none():
    gemini = GeminiInterface(env={})
    assert not gemini.enabled
    assert gemini.reply_to_dm("hello", 5, "Some Node", "SOME") is None


def test_model_is_configurable():
    assert GeminiInterface(env={}).model == DEFAULT_MODEL
    assert GeminiInterface(env={"GEMINI_MODEL": "gemini-x"}).model == "gemini-x"


def test_prompt_uses_the_node_name_not_a_hard_coded_one():
    gemini = enabled()
    gemini.set_identity("Twinsburg Babel Fish", "BABL", "!32390e57", "Twinsburg, OH", "help, ping")
    prompt = gemini.system_prompt("Don't Panic Home Base", "DPHB")
    assert "You are Twinsburg Babel Fish (BABL, node !32390e57)" in prompt
    assert "with Don't Panic Home Base (DPHB)" in prompt
    assert "Twinsburg, OH" in prompt
    assert "DPMM" not in prompt


def test_rename_starts_conversations_over():
    gemini = enabled()
    gemini.set_identity("Old Name", "OLD", "!1", "Town")
    gemini.reply_to_dm("hi", 5, "Some Node", "SOME")
    assert 5 in gemini.private_chats
    gemini.set_identity("New Name", "NEW")
    assert not gemini.private_chats
    gemini.reply_to_dm("hi", 5, "Some Node", "SOME")
    assert "You are New Name (NEW" in gemini.gemini_client.chats.created[-1].config.system_instruction


def test_unknown_location_keeps_the_last_known_one():
    gemini = enabled()
    gemini.set_identity(location="Twinsburg, OH")
    gemini.set_identity(location="Unknown")
    assert gemini.location == "Twinsburg, OH"


def test_private_chats_are_bounded():
    gemini = enabled({"GEMINI_MAX_PRIVATE_CHATS": "2"})
    for node in (1, 2, 3):
        assert gemini.reply_to_dm("hi", node, "N", "N") == "re: hi"
    assert list(gemini.private_chats) == [2, 3]


def test_chat_starts_over_after_max_turns():
    gemini = enabled({"GEMINI_MAX_CHAT_TURNS": "2"})
    for _ in range(3):
        gemini.reply_to_dm("hi", 1, "N", "N")
    assert len(gemini.gemini_client.chats.created) == 2


def test_errors_return_none():
    gemini = enabled()
    gemini.reply_to_dm("hi", 1, "N", "N")

    def boom(message):
        raise RuntimeError("model retired")

    gemini.private_chats[1].chat.send_message = boom
    assert gemini.reply_to_dm("hi", 1, "N", "N") is None
