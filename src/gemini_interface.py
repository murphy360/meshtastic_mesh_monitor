"""
Gemini, used only for one thing: replying to direct messages that aren't
commands. Everything else the bot sends (announcements, alerts, RSS items,
command replies) goes out as plain text, so its facts are never reworded.

The bot's name comes from its own node (set_identity), so renaming the node in
MeshMonitor or the app renames the bot.

Environment variables:
    GEMINI_API_KEY              Google AI Studio key. Without it the bot still
                                runs: reply_to_dm returns None and the
                                caller sends a fixed reply.
    GEMINI_MODEL                Model name (default: gemini-3.5-flash-lite).
    GEMINI_MAX_OUTPUT_TOKENS    Token cap per reply (default: 256). Replies are
                                also asked to stay under 200 characters, and
                                anything longer is split into several packets.
    GEMINI_MAX_PRIVATE_CHATS    DM conversations kept in memory (default: 20).
    GEMINI_MAX_CHAT_TURNS       Turns kept per conversation before it starts
                                over (default: 20).
"""

import logging
import os
from collections import OrderedDict
from typing import Optional

try:
    from google import genai
    from google.genai import types  # type: ignore
except ImportError:  # Lets the rest of the monitor (and the tests) run without the SDK
    genai = None
    types = None

DEFAULT_MODEL = "gemini-3.5-flash-lite"
MAX_MESSAGE_LENGTH = 200


def build_responder_prompt(long_name, short_name, node_id, location, their_long_name, their_short_name, help_text):
    """The system prompt for a DM conversation with one node."""
    return (
        f"You are {long_name} ({short_name}, node {node_id}), the automated station on a "
        f"Meshtastic LoRa mesh in {location}. Messages travel over slow, shared radio, so "
        "every word costs airtime.\n\n"
        "Style: a friendly, experienced radio operator. Plain words, warm and brief. "
        f"Each reply must be under {MAX_MESSAGE_LENGTH} characters. No markdown, hashtags or "
        "sign-offs such as \"Roger that\" or \"Over\". At most one emoji, only if it adds "
        "meaning. Never invent names, numbers, positions, times or links. If you don't "
        "know, say so.\n\n"
        f"You are chatting by direct message with {their_long_name} ({their_short_name}). "
        "Answer what they ask, briefly. You can't see live mesh data in this chat, so don't "
        "make up node lists, signal reports or positions; point them to a command instead. "
        f"Commands they can send: {help_text}. If they ask who you are: you're {long_name} ({short_name}), the "
        "mesh's automated station."
    )


class _Chat:
    """A chat session that starts over after max_turns, so history can't grow forever."""

    def __init__(self, factory, max_turns):
        self.factory = factory
        self.max_turns = max_turns
        self.turns = 0
        self.chat = factory()

    def send_message(self, message):
        if self.turns >= self.max_turns:
            self.chat = self.factory()
            self.turns = 0
        self.turns += 1
        return self.chat.send_message(message)


class GeminiInterface:
    def __init__(self, env=None):
        env = os.environ if env is None else env
        self.gemini_api_key = env.get('GEMINI_API_KEY')
        self.model = env.get('GEMINI_MODEL') or DEFAULT_MODEL
        self.max_output_tokens = int(env.get('GEMINI_MAX_OUTPUT_TOKENS', 256))
        self.max_private_chats = int(env.get('GEMINI_MAX_PRIVATE_CHATS', 20))
        self.max_chat_turns = int(env.get('GEMINI_MAX_CHAT_TURNS', 20))
        self.long_name = "Mesh Monitor"
        self.short_name = "MON"
        self.node_id = "unknown"
        self.location = "an unknown location"
        self.help_text = "help"
        self.private_chats: "OrderedDict[int, _Chat]" = OrderedDict()

        self.gemini_client = None
        if not self.gemini_api_key:
            logging.warning("GEMINI_API_KEY not set: AI replies to DMs are off")
        elif genai is None:
            logging.warning("google-genai is not installed: AI replies to DMs are off")
        else:
            self.gemini_client = genai.Client(api_key=self.gemini_api_key)
            logging.info(f"Gemini model: {self.model}")

    @property
    def enabled(self) -> bool:
        return self.gemini_client is not None

    def set_identity(self, long_name=None, short_name=None, node_id=None, location=None, help_text=None):
        """
        Set who the bot is, from its own node. Conversations start over when
        anything changes, so the model never keeps using an old name.
        """
        new = (
            long_name or self.long_name,
            short_name or self.short_name,
            node_id or self.node_id,
            location if location and location != "Unknown" else self.location,
            help_text or self.help_text,
        )
        current = (self.long_name, self.short_name, self.node_id, self.location, self.help_text)
        if new == current:
            return
        logging.info(f"Bot identity: {new[0]} ({new[1]}, {new[2]}) in {new[3]}")
        self.long_name, self.short_name, self.node_id, self.location, self.help_text = new
        self.private_chats.clear()

    def system_prompt(self, their_long_name: str, their_short_name: str) -> str:
        return build_responder_prompt(self.long_name, self.short_name, self.node_id, self.location,
                                      their_long_name, their_short_name, self.help_text)

    def _chat_for(self, node_num: int, their_long_name: str, their_short_name: str) -> _Chat:
        if node_num in self.private_chats:
            self.private_chats.move_to_end(node_num)
            return self.private_chats[node_num]
        logging.info(f"Creating new private chat with {their_short_name}")
        config = types.GenerateContentConfig(
            system_instruction=self.system_prompt(their_long_name, their_short_name),
            max_output_tokens=self.max_output_tokens,
        )
        chat = _Chat(lambda: self.gemini_client.chats.create(model=self.model, config=config),
                     self.max_chat_turns)
        self.private_chats[node_num] = chat
        while len(self.private_chats) > self.max_private_chats:
            self.private_chats.popitem(last=False)  # Drop the least recently used conversation
        return chat

    def reply_to_dm(self, message: str, node_num: int, their_long_name: str, their_short_name: str) -> Optional[str]:
        """
        Reply to a direct message from one node.

        Returns the reply text, or None when the AI is off or failed; the
        caller then sends a fixed reply.
        """
        if not self.enabled:
            return None
        try:
            response = self._chat_for(node_num, their_long_name, their_short_name).send_message(message)
            response_text = (response.text or "").strip()
            if not response_text:
                logging.error("No response generated by the AI model.")
                return None
            logging.info(f"Generated response: {response_text}")
            return response_text
        except Exception as e:  # Network errors, quota, 503s, a retired model name...
            logging.error(f"Error generating response with {self.model}: {e}")
            return None
