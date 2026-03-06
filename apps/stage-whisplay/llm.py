"""
LLM module for AIRI Whisplay.
Uses OpenAI-compatible API (Ollama, OpenAI, etc.) for chat completions.
"""

import json
from typing import Optional

import httpx

from config import LLMConfig


class LLMChat:
    """OpenAI-compatible chat completion client"""

    def __init__(self, config: LLMConfig):
        self.config = config
        self._history: list[dict] = []
        self._client: Optional[httpx.Client] = None

    def init(self):
        """Initialize the HTTP client"""
        # NOTICE: Timeout must be generous (180s) because the first Ollama
        # request cold-loads the model into RAM, which takes 60-90s on RPi5.
        self._client = httpx.Client(
            base_url=self.config.base_url,
            headers={
                "Authorization": f"Bearer {self.config.api_key}",
                "Content-Type": "application/json",
            },
            timeout=180.0,
        )
        self._history = []
        print(f"[LLM] Initialized with base_url={self.config.base_url}, "
              f"model={self.config.model}")

    def chat(self, user_message: str) -> Optional[str]:
        """
        Send a message and get a response.

        Args:
            user_message: The user's message text

        Returns:
            Assistant's response text, or None on error
        """
        if self._client is None:
            print("[LLM] Client not initialized! Call init() first.")
            return None

        # Build messages with system prompt and history
        messages = [
            {"role": "system", "content": self.config.system_prompt},
        ]
        messages.extend(self._history)
        messages.append({"role": "user", "content": user_message})

        try:
            response = self._client.post(
                "/chat/completions",
                json={
                    "model": self.config.model,
                    "messages": messages,
                    "max_tokens": self.config.max_tokens,
                    "temperature": self.config.temperature,
                },
            )
            response.raise_for_status()
            data = response.json()

            message = data["choices"][0]["message"]
            assistant_message = (message.get("content") or "").strip()

            # NOTICE: qwen3 uses "thinking" mode by default, putting its
            # chain-of-thought in a "reasoning" field. If content is empty
            # (all tokens spent on reasoning), fall back to reasoning text.
            if not assistant_message and message.get("reasoning"):
                reasoning = message["reasoning"].strip()
                # Extract the last meaningful sentence from reasoning
                lines = [l.strip() for l in reasoning.split("\n") if l.strip()]
                assistant_message = lines[-1] if lines else reasoning[:200]

            # Update history
            self._history.append({"role": "user", "content": user_message})
            self._history.append({"role": "assistant", "content": assistant_message})

            # Trim history if too long
            max_pairs = 10
            if len(self._history) > max_pairs * 2:
                self._history = self._history[-(max_pairs * 2):]

            print(f"[LLM] Response: {assistant_message[:100]}...")
            return assistant_message

        except httpx.HTTPStatusError as e:
            print(f"[LLM] HTTP error {e.response.status_code}: {e.response.text[:200]}")
            return None
        except httpx.ConnectError:
            print(f"[LLM] Cannot connect to {self.config.base_url}. "
                  "Is Ollama running? Try: ollama serve")
            return None
        except Exception as e:
            print(f"[LLM] Error: {e}")
            return None

    def clear_history(self):
        """Clear conversation history"""
        self._history = []
        print("[LLM] Conversation history cleared")

    def close(self):
        """Close the HTTP client"""
        if self._client:
            self._client.close()
            self._client = None
