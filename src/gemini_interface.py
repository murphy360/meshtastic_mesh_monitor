"""
Gemini, for DM chat replies and for summarizing RSS items, PDFs and weather.

Environment variables:
    GEMINI_API_KEY              Google AI Studio key. Without it the bot still
                                runs: generate_response returns None and
                                callers send their own text unchanged.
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
    def __init__(self, location: str = "Unknown Location", env=None):
        env = os.environ if env is None else env
        self.gemini_api_key = env.get('GEMINI_API_KEY')
        self.model = env.get('GEMINI_MODEL') or DEFAULT_MODEL
        self.location = location
        self.max_message_length = 200  # Maximum message length for transmission
        self.max_output_tokens = int(env.get('GEMINI_MAX_OUTPUT_TOKENS', 256))
        self.max_private_chats = int(env.get('GEMINI_MAX_PRIVATE_CHATS', 20))
        self.max_chat_turns = int(env.get('GEMINI_MAX_CHAT_TURNS', 20))
        self.update_base_system_instruction()
        self.private_chats: "OrderedDict[str, _Chat]" = OrderedDict()

        self.gemini_client = None
        if not self.gemini_api_key:
            logging.warning("GEMINI_API_KEY not set: AI replies are off, messages are sent as written")
        elif genai is None:
            logging.warning("google-genai is not installed: AI replies are off")
        else:
            self.gemini_client = genai.Client(api_key=self.gemini_api_key)
            logging.info(f"Gemini model: {self.model}")
        self._create_channel_chats()

    @property
    def enabled(self) -> bool:
        return self.gemini_client is not None

    def update_base_system_instruction(self):
        """Update the base system instruction with the current location"""
        self.base_system_instruction = (
            "You are an AI named DPMM (Don't Panic Mesh Monitor). "
            "You are a knowledgeable and professional radio enthusiast. "
            f"You are currently located in {self.location}. "
            "Don't ever say 'Roger That'. "
            "You will be given messages to transmit on a mesh network. Send them as if they were from you. "
            "All responses must only include the finalized message, ready for broadcast. "
            "You may use acronyms selectively to shorten messages, but do not write entire messages in acronyms. "
            "Don't create links or URLs that weren't already provided to you in the message. "
            "If including links, ensure they are complete and functional. Never create shortened links or URLs. Do wrap them in quotes if they are not already wrapped to ensure they are treated as a single link. "
            f"All responses must be less than {self.max_message_length} characters or they will not be transmitted or received. "
        )

    def update_location(self, new_location: str):
        """Update the bot's location and recreate the chat models"""
        if new_location == self.location:
            return
        logging.info(f"Updating location from {self.location} to {new_location}")
        self.location = new_location
        self.update_base_system_instruction()
        self._create_channel_chats()
        self.private_chats.clear()  # Recreated with the new location on next use

    def _config(self, system_instruction: str):
        return types.GenerateContentConfig(
            system_instruction=system_instruction,
            max_output_tokens=self.max_output_tokens,
        )

    def _new_chat(self, system_instruction: str) -> Optional[_Chat]:
        if not self.enabled:
            return None
        return _Chat(
            lambda: self.gemini_client.chats.create(model=self.model, config=self._config(system_instruction)),
            self.max_chat_turns,
        )

    def _create_channel_chats(self):
        self.public_chat = self._new_chat(self.base_system_instruction + (
            "You are tasked with monitoring a meshtastic mesh network and responding on a public channel. "
            "Do NOT respond as if you are talking to me. ONLY provide the rephrased message. "
            "Do not label responses with 'Public Channel' or similar tags."
        ))
        self.admin_chat = self._new_chat(self.base_system_instruction + (
            "You are tasked with monitoring a meshtastic mesh network and are currently working directly "
            "with administrators on a private admin channel. Be more technical and detailed in your responses "
            "to administrators, as they need accurate information. "
            "Do NOT respond as if you are talking to me. ONLY provide the rephrased message. "
            "Do not label responses with 'Admin Channel' or similar tags."
        ))

    def get_or_create_private_chat(self, node_short_name: str) -> Optional[_Chat]:
        """Get an existing private chat or create a new one for direct communications with a node"""
        if node_short_name in self.private_chats:
            self.private_chats.move_to_end(node_short_name)
            return self.private_chats[node_short_name]
        logging.info(f"Creating new private chat with {node_short_name}")
        chat = self._new_chat(self.base_system_instruction + (
            f"You are currently in a private encrypted conversation with {node_short_name}. "
            "Answer their messages directly and helpfully. "
            "While this is a conversation with a specific node, you may still be asked to forward messages. "
            f"If [Forward Message] is included in the message you should treat it as a request to initiate a conversation with {node_short_name} not a reply. You may modify this message slightly to make it more suitable for the recipient. "
            "You may be slightly more casual in your responses, but still maintain professionalism. "
            "Do not label responses with 'Private Chat' or similar tags."
        ))
        if chat is None:
            return None
        self.private_chats[node_short_name] = chat
        while len(self.private_chats) > self.max_private_chats:
            self.private_chats.popitem(last=False)  # Drop the least recently used conversation
        return chat

    def summarize_pdf(self, path_to_pdf: str) -> str:
        """Summarize a PDF document in one mesh message."""
        if not self.enabled:
            return "PDF summary unavailable (AI is off)."
        try:
            uploaded_file = self.gemini_client.files.upload(file=path_to_pdf)
        except Exception as e:
            logging.error(f"Error reading PDF file: {e}")
            return "Error reading PDF file."
        try:
            response = self.gemini_client.models.generate_content(
                model=self.model,
                contents=[f"Summarize this PDF File in {self.max_message_length} characters or less", uploaded_file],
            )
            return (response.text or "").strip() or "No summary available."
        except Exception as e:
            logging.error(f"Error summarizing PDF: {e}")
            return "Error summarizing PDF content."

    def generate_response(self, message: str, channel_id: int, node_short_name: Optional[str] = None) -> Optional[str]:
        """
        Generate a reply with the chat for this channel or DM.

        Args:
            message: The message to process
            channel_id: The channel ID (0 for public, 1 for admin, etc.)
            node_short_name: The short name of the node, for a DM conversation
        Returns:
            The reply text, or None when the AI is off or failed. Callers then
            send their own text.
        """
        if not self.enabled:
            return None
        try:
            if node_short_name:
                logging.info(f"Generating response for private chat with {node_short_name}")
                response = self.get_or_create_private_chat(node_short_name).send_message(message)
            elif channel_id == 1:  # admin_channel_number
                logging.info("Generating response for admin channel")
                response = self.admin_chat.send_message(message)
            elif channel_id == 0:  # public_channel_number
                logging.info("Generating response for public channel")
                response = self.public_chat.send_message(message)
            else:
                response = self.gemini_client.models.generate_content(
                    model=self.model,
                    config=self._config(self.base_system_instruction + (
                        " You are preparing a message for transmission on the mesh network."
                    )),
                    contents=f"Modify this message for transmission: {message}. Return only the modified message so that I can send it directly to the recipient.",
                )
            response_text = (response.text or "").strip()
            if not response_text:
                logging.error("No response generated by the AI model.")
                return None
            logging.info(f"Generated response: {response_text}")
            return response_text
        except Exception as e:  # Network errors, quota, 503s, a retired model name...
            logging.error(f"Error generating response with {self.model}: {e}")
            return None
