from typing import TypeVar

from openai import OpenAI
from pydantic import BaseModel

from app.settings import get_nonempty_setting

Output = TypeVar("Output", bound=BaseModel)


class IncompleteResponseError(ValueError):
    pass


def create_client() -> OpenAI:
    api_key = get_nonempty_setting("OPENROUTER_API_KEY")
    if not api_key:
        raise ValueError("Set OPENROUTER_API_KEY to use the news agents")
    return OpenAI(api_key=api_key, base_url="https://openrouter.ai/api/v1")


def parse_response(
    client: OpenAI, *, instructions: str, prompt: str, output_type: type[Output]
) -> Output:
    response = client.responses.parse(
        model="openrouter/free",
        instructions=instructions,
        input=prompt,
        text_format=output_type,
        store=False,
        extra_body={"provider": {"require_parameters": True}},
    )
    parsed = response.output_parsed
    if response.status != "completed" or parsed is None:
        raise IncompleteResponseError(f"OpenRouter returned no complete response (status: {response.status})")
    return parsed
