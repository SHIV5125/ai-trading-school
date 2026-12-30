"""Asks a larger model that cannot answer without thinking first (gpt-oss:20b), in the same way as `chat` in app/analyst/model.py asks the others.

Ollama often ignores a form for this model, so it gets the form as text and the caller checks the answer as strictly as always. Used at school only.
When such a trader passes there, this belongs into app/analyst/model.py."""
import json

from app.analyst import model as small

THINKS_FIRST = {"gpt-oss:20b": 4000}  # tokens for its thoughts, on top of the room for the answer


async def chat(model: str, messages: list[dict], form: dict, context: int = small.CONTEXT, answer_length: int = small.ANSWER) -> str:
    if model not in THINKS_FIRST:
        return await small.chat(model, messages, form, context, answer_length)
    *before, last = messages
    asked = [*before, {**last, "content": f"{last['content']}\n\nAnswer only with one JSON object that fits this schema:\n{json.dumps(form)}"}]
    said = (await small.send(model, asked, context, answer_length + THINKS_FIRST[model], think="medium"))["content"]
    return said[said.find("{") : said.rfind("}") + 1]
