"""
Command parsing, permissions and flood control for the mesh bot.

This module knows nothing about the radio, so it can be unit tested on its
own. mesh-monitor.py owns the handlers that act on the mesh.

A message is a command only when it starts with one of the command's names,
for example "trace node abc" or "!tracenode abc". A message that merely
mentions a command ("can you trace node abc?") is ignored.

Environment variables:
    BOT_ADMIN_NODES         Comma separated node IDs allowed to run admin
                            commands from any channel or by DM, as "!a1b2c3d4"
                            or as a decimal node number. Anyone on the admin
                            channel can always run them.
    BOT_COOLDOWN_SECONDS    Minimum time between two replies to the same node
                            (default 30). Admins are never throttled.
    BOT_DISABLED_COMMANDS   Comma separated command names to turn off, for
                            example "ping" once MeshMonitor's autoresponder
                            answers it.
"""

import os
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, Iterable, List, Optional, Tuple


@dataclass(frozen=True)
class Command:
    name: str
    aliases: Tuple[str, ...]
    help: str
    admin_only: bool = False
    takes_node: bool = False  # Needs a node name as its argument

    def names(self):
        return (self.name,) + self.aliases


COMMANDS: Tuple[Command, ...] = (
    Command("help", (), "help: list commands"),
    Command("ping", (), "ping: pong with distance"),
    Command("sitrep", (), "sitrep: mesh status report"),
    Command("forecast", ("get forecast", "getforecast"), "forecast: weather at your node"),
    Command("setnoi", ("set node of interest",), "setnoi <node>", admin_only=True, takes_node=True),
    Command("removenoi", ("remove node of interest",), "removenoi <node>", admin_only=True, takes_node=True),
    Command("removenode", ("remove node",), "removenode <node>", admin_only=True, takes_node=True),
    Command("requesttelemetry", ("request telemetry",), "requesttelemetry <node>", admin_only=True, takes_node=True),
    Command("tracenode", ("trace node",), "tracenode <node>", admin_only=True, takes_node=True),
    Command("setaircraft", ("set aircraft",), "setaircraft <node>", admin_only=True, takes_node=True),
    Command("removeaircraft", ("remove aircraft",), "removeaircraft <node>", admin_only=True, takes_node=True),
    Command("nodestatus", ("node status",), "nodestatus <node>", admin_only=True, takes_node=True),
    Command("sendnodeinfo", ("send node info",), "sendnodeinfo", admin_only=True),
    Command("sendposition", ("send position",), "sendposition <node>", admin_only=True, takes_node=True),
)


@dataclass(frozen=True)
class ParsedCommand:
    command: Command
    args: str


def parse_node_id(value) -> Optional[int]:
    """Turn "!a1b2c3d4", "a1b2c3d4" (8 hex digits) or "2712847316" into a node number."""
    value = str(value).strip().lower()
    if not value:
        return None
    if value.startswith("!"):
        try:
            return int(value[1:], 16)
        except ValueError:
            return None
    if value.isdigit():
        return int(value)
    if len(value) == 8:
        try:
            return int(value, 16)
        except ValueError:
            return None
    return None


@dataclass
class BotConfig:
    public_channel: int = 0
    admin_channel: int = 1
    admin_nodes: frozenset = frozenset()
    cooldown_seconds: float = 30.0
    disabled_commands: frozenset = frozenset()

    @classmethod
    def from_env(cls, env=None, public_channel=0, admin_channel=1):
        env = os.environ if env is None else env
        admin_nodes = set()
        for item in env.get("BOT_ADMIN_NODES", "").split(","):
            node_num = parse_node_id(item)
            if node_num is not None:
                admin_nodes.add(node_num)
        disabled = {item.strip().lower() for item in env.get("BOT_DISABLED_COMMANDS", "").split(",") if item.strip()}
        return cls(
            public_channel=public_channel,
            admin_channel=admin_channel,
            admin_nodes=frozenset(admin_nodes),
            cooldown_seconds=float(env.get("BOT_COOLDOWN_SECONDS", 30)),
            disabled_commands=frozenset(disabled),
        )


class CommandParser:
    def __init__(self, commands: Iterable[Command] = COMMANDS, disabled: Iterable[str] = ()):
        disabled = {name.lower() for name in disabled}
        self.commands = [c for c in commands if c.name not in disabled]
        # Longest names first, so "remove node of interest" wins over "remove node"
        self._names = sorted(
            ((name, command) for command in self.commands for name in command.names()),
            key=lambda pair: len(pair[0]),
            reverse=True,
        )

    def parse(self, text: str) -> Optional[ParsedCommand]:
        stripped = text.strip()
        if stripped[:1] in ("!", "/"):
            stripped = stripped[1:].lstrip()
        words = stripped.split()
        normalized = " ".join(words).lower()
        for name, command in self._names:
            if normalized == name or normalized.startswith(name + " "):
                # Keep the argument's original case, after the command words
                args = " ".join(words[len(name.split()):])
                return ParsedCommand(command, args)
        return None

    def help_text(self, is_admin: bool) -> str:
        names = [c.name for c in self.commands if is_admin or not c.admin_only]
        text = "Commands: " + ", ".join(names)
        if not is_admin:
            text += ". Or DM me to chat."
        return text


def is_admin(config: BotConfig, from_node: int, channel: int) -> bool:
    return channel == config.admin_channel or from_node in config.admin_nodes


class Cooldown:
    """Allows one reply per node per cooldown period."""

    def __init__(self, seconds: float, clock: Callable[[], float] = time.monotonic):
        self.seconds = seconds
        self.clock = clock
        self._last: Dict[int, float] = {}

    def allow(self, node_num: int) -> bool:
        now = self.clock()
        last = self._last.get(node_num)
        if last is not None and now - last < self.seconds:
            return False
        self._last[node_num] = now
        # Forget old entries so the table stays small on a busy mesh
        if len(self._last) > 500:
            self._last = {n: t for n, t in self._last.items() if now - t < self.seconds}
        return True


@dataclass
class Decision:
    """What the bot should do with one incoming text message."""
    action: str  # "command", "denied", "chat", "throttled" or "ignore"
    command: Optional[ParsedCommand] = None


def decide(parser: CommandParser, config: BotConfig, cooldown: Cooldown,
           text: str, from_node: int, channel: int, is_direct: bool) -> Decision:
    """
    Decide how to handle a message.

    Commands work on any channel and by DM. Anything else gets an LLM chat
    reply only when it was a DM; channel chatter is ignored.
    """
    parsed = parser.parse(text)
    admin = is_admin(config, from_node, channel)
    if parsed is None:
        if not is_direct:
            return Decision("ignore")
        if not admin and not cooldown.allow(from_node):
            return Decision("throttled")
        return Decision("chat")

    if parsed.command.admin_only and not admin:
        # Only answer a denied command by DM, so the public channel isn't spammed
        if is_direct and cooldown.allow(from_node):
            return Decision("denied", parsed)
        return Decision("ignore", parsed)

    if not admin and not cooldown.allow(from_node):
        return Decision("throttled", parsed)
    return Decision("command", parsed)
