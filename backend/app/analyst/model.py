"""Asks a language model running on this PC (through Ollama) for a trading decision. Free and private."""
import os
from typing import Literal

import httpx
from pydantic import BaseModel, Field, create_model

from app.config import settings
from app.engine.rules import Rules

OLLAMA = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")  # another address only when several run side by side (research/graphics_card.py)
CONTEXT, ANSWER = 4096, 400  # tokens it can hold in total, and at most in its answer; small, to fit this PC
THOUGHTS = 2000  # tokens for thinking before the form, when a trader may do that: about 4 minutes on GitHub's computers
TIME_IS_UP = "Your time to think is over. Decide now and fill in the form."


class Choice(BaseModel):
    action: Literal["buy", "sell", "wait"]
    percent: int = Field(ge=0, le=round(Rules().max_position * 100))  # share of the account to buy with


# The reason comes first, so the model thinks before it chooses.
Reply = create_model("Reply", reason=(str, ...), **{symbol: (Choice, ...) for symbol in settings.symbols})


async def send(model: str, messages: list[dict], context: int, length: int, think: bool = False, **more) -> dict:
    async with httpx.AsyncClient(timeout=httpx.Timeout(1200 if think else 600, connect=5)) as client:
        reply = await client.post(f"{OLLAMA}/api/chat", json={
            "model": model, "stream": False, "think": think, **more, "messages": messages,
            # No randomness, so two analysts differ only because of what they were shown.
            "options": {"temperature": 0, "seed": 1, "num_ctx": context, "num_predict": length},
            "keep_alive": "2m",  # then give the memory back
        })
    reply.raise_for_status()
    answer = reply.json()
    if answer.get("prompt_eval_count", 0) + length > context:
        raise ValueError(f"the question is too long for the model: {answer['prompt_eval_count']} tokens")
    return answer["message"]


async def chat(model: str, messages: list[dict], form: dict, context: int = CONTEXT, answer_length: int = ANSWER) -> str:
    """The model can only fill in a form. It has no tools and cannot do anything else."""
    return (await send(model, messages, context, answer_length, format=form))["content"]


async def think_over(model: str, messages: list[dict], context: int) -> list[dict]:
    """The talk with the model's thoughts at the end, ready for the form. A step of its own: when thoughts and form shared one limit,
    the thoughts used up everything and not one of 16 forms was ever written (30 December 2026)."""
    said = await send(model, messages, context, THOUGHTS, think=True)
    thoughts = "\n".join(t.strip() for t in (said.get("thinking"), said.get("content")) if t and t.strip())
    if not thoughts:
        raise ValueError("the model did not think")
    return [*messages, {"role": "assistant", "content": thoughts}, {"role": "user", "content": TIME_IS_UP}]


async def ask(model: str, instructions: str, situation: str) -> BaseModel:
    text = await chat(model, [{"role": "system", "content": instructions}, {"role": "user", "content": situation}], Reply.model_json_schema())
    return Reply.model_validate_json(text)
