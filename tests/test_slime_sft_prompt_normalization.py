from teacher.exporter.sft_jsonl import (
    SLIME_RESPONSE_RULES,
    SLIME_USER_TOOLCALL_SUFFIX,
    normalize_messages_for_slime,
)


def test_normalize_messages_for_slime_injects_rules_and_suffix() -> None:
    messages = [
        {
            "role": "system",
            "content": (
                "You are a web automation agent that interacts with real websites to complete tasks.\n\n"
                "You have access to a browser and can navigate to any website to gather information.\n"
                "Use the provided tools to interact with the browser.\n\n"
                "## Tasks to Complete\n\n1. Demo task\n   Answer tag: answer1\n\n## Tips\n\n- First analyze the task\n"
            ),
        },
        {
            "role": "user",
            "content": "## Current Page State\n\n**Step 1/30**\n\nWhat is your next action? Use one of the available tools.",
        },
    ]

    normalized = normalize_messages_for_slime(messages)
    assert "## Response Rules" in normalized[0]["content"]
    assert SLIME_RESPONSE_RULES.strip() in normalized[0]["content"]
    assert "Only visit allowed domains" in normalized[0]["content"]
    assert normalized[1]["content"].endswith(SLIME_USER_TOOLCALL_SUFFIX)


def test_normalize_messages_for_slime_is_idempotent() -> None:
    messages = [
        {
            "role": "system",
            "content": "## Response Rules\n\n- demo\n\n## Tasks to Complete\n\n1. Demo\n\n## Tips\n\n- Only visit allowed domains\n",
        },
        {
            "role": "user",
            "content": (
                "What is your next action? Use one of the available tools.\n"
                + SLIME_USER_TOOLCALL_SUFFIX
            ),
        },
    ]

    normalized = normalize_messages_for_slime(messages)
    assert normalized == messages
