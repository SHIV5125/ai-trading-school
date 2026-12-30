"""Asks a language model running on this PC (through Ollama) for a trading decision. Free and private."""
import os
from typing import Literal

import httpx
from pydantic import BaseModel, Field, create_model

from app.config import settings
from app.engine.rules import Rules

OLLAMA = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")  # another address only when several run side by side (research/graphics_card.py)
CONTEXT, ANSWER = 4096, 400  # tokens it can hold in total, and at most in its answer; small, to fit this PC
THOUGHTS = 3000  # tokens for thinking before the answer, when a trader may do that


class Choice(BaseModel):
    action: Literal["buy", "sell", "wait"]
    percent: int = Field(ge=0, le=round(Rules().max_position * 100))  # share of the account to buy with


# The reason comes first, so the model thinks before it chooses.
Reply = create_model("Reply", reason=(str, ...), **{symbol: (Choice, ...) for symbol in settings.symbols})


async def chat(model: str, messages: list[dict], form: dict, context: int = CONTEXT, think: bool = False, answer_length: int = ANSWER) -> str:
    """The model can only fill in a form. It has no tools and cannot do anything else. What it thinks before that is thrown away."""
    length = answer_length + THOUGHTS * think
    async with httpx.AsyncClient(timeout=httpx.Timeout(1200 if think else 600, connect=5)) as client:
        reply = await client.post(f"{OLLAMA}/api/chat", json={
            "model": model, "stream": False, "think": think, "format": form, "messages": messages,
            # No randomness, so two analysts differ only because of what they were shown.
            "options": {"temperature": 0, "seed": 1, "num_ctx": context, "num_predict": length},
            "keep_alive": "2m",  # then give the memory back
        })
    reply.raise_for_status()
    answer = reply.json()
    if answer.get("prompt_eval_count", 0) + length > context:
        raise ValueError(f"the question is too long for the model: {answer['prompt_eval_count']} tokens")
    return answer["message"]["content"]


async def ask(model: str, instructions: str, situation: str) -> BaseModel:
    text = await chat(model, [{"role": "system", "content": instructions}, {"role": "user", "content": situation}], Reply.model_json_schema())
    return Reply.model_validate_json(text)
