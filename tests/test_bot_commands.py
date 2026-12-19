import pytest

from bot_commands import BotConfig, CommandParser, Cooldown, decide, parse_node_id

ADMIN = 0xA1B2C3D4
USER = 1234


@pytest.fixture
def parser():
    return CommandParser()


@pytest.fixture
def config():
    return BotConfig.from_env({"BOT_ADMIN_NODES": "!a1b2c3d4", "BOT_COOLDOWN_SECONDS": "30"})


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


@pytest.mark.parametrize("text,name,args", [
    ("ping", "ping", ""),
    ("  PING  ", "ping", ""),
    ("!ping", "ping", ""),
    ("/sitrep", "sitrep", ""),
    ("get forecast", "forecast", ""),
    ("getforecast", "forecast", ""),
    ("trace node ABC1", "tracenode", "ABC1"),
    ("tracenode   abc1", "tracenode", "abc1"),
    ("remove node of interest xyz", "removenoi", "xyz"),
    ("remove node xyz", "removenode", "xyz"),
    ("set aircraft My Long Name", "setaircraft", "My Long Name"),
])
def test_commands_parse_at_start(parser, text, name, args):
    parsed = parser.parse(text)
    assert parsed is not None
    assert parsed.command.name == name
    assert parsed.args == args


@pytest.mark.parametrize("text", [
    "can you trace node abc?",
    "pinging everyone",
    "anyone have a forecast",
    "hello",
    "",
])
def test_chatter_is_not_a_command(parser, text):
    assert parser.parse(text) is None


def test_disabled_commands_are_ignored():
    parser = CommandParser(disabled=["ping"])
    assert parser.parse("ping") is None
    assert "ping" not in parser.help_text(is_admin=True)


def test_help_hides_admin_commands_from_users(parser):
    assert "tracenode" not in parser.help_text(is_admin=False)
    assert "tracenode" in parser.help_text(is_admin=True)


@pytest.mark.parametrize("value,expected", [
    ("!a1b2c3d4", 0xA1B2C3D4),
    ("a1b2c3d4", 0xA1B2C3D4),
    ("2712847316", 2712847316),
    ("", None),
    ("bogus", None),
])
def test_parse_node_id(value, expected):
    assert parse_node_id(value) == expected


def test_config_from_env():
    config = BotConfig.from_env({"BOT_ADMIN_NODES": "!a1b2c3d4, 1234 ,junk", "BOT_DISABLED_COMMANDS": "Ping, sitrep"})
    assert config.admin_nodes == {0xA1B2C3D4, 1234}
    assert config.disabled_commands == {"ping", "sitrep"}
    assert config.cooldown_seconds == 30


def test_cooldown():
    clock = FakeClock()
    cooldown = Cooldown(30, clock)
    assert cooldown.allow(USER)
    assert not cooldown.allow(USER)
    assert cooldown.allow(USER + 1)
    clock.now += 31
    assert cooldown.allow(USER)


def run(parser, config, text, from_node=USER, channel=0, direct=False, cooldown=None):
    return decide(parser, config, cooldown or Cooldown(30, FakeClock()), text, from_node, channel, direct)


def test_public_user_can_ping(parser, config):
    assert run(parser, config, "ping").action == "command"


def test_admin_command_from_public_user_is_silently_ignored(parser, config):
    assert run(parser, config, "remove node abc").action == "ignore"


def test_admin_command_by_dm_from_user_is_denied(parser, config):
    assert run(parser, config, "remove node abc", direct=True).action == "denied"


def test_admin_node_can_run_admin_commands_anywhere(parser, config):
    assert run(parser, config, "remove node abc", from_node=ADMIN).action == "command"
    assert run(parser, config, "remove node abc", from_node=ADMIN, direct=True).action == "command"


def test_admin_channel_can_run_admin_commands(parser, config):
    assert run(parser, config, "tracenode abc", channel=1).action == "command"


def test_channel_chatter_is_ignored_and_dm_chat_gets_a_reply(parser, config):
    assert run(parser, config, "hello all").action == "ignore"
    assert run(parser, config, "hello bot", direct=True).action == "chat"


def test_users_are_throttled_but_admins_are_not(parser, config):
    cooldown = Cooldown(30, FakeClock())
    assert run(parser, config, "ping", cooldown=cooldown).action == "command"
    assert run(parser, config, "ping", cooldown=cooldown).action == "throttled"
    assert run(parser, config, "hi", direct=True, cooldown=cooldown).action == "throttled"
    for _ in range(3):
        assert run(parser, config, "ping", from_node=ADMIN, cooldown=cooldown).action == "command"
