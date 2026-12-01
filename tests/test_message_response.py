import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from app.tg.batch_ops import (
    send_message_with_arithmetic_reply,
    solve_arithmetic_challenge,
)
from app.tg.client_pool import ClientPool


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        ("请计算：15 + 8 = ?", 23),
        ("请计算：15 - 18 = ?", -3),
        ("请计算：15＋8＝？", 23),
        ("请计算：15－8 = ?", 7),
    ],
)
def test_arithmetic_challenge_supports_integer_addition_and_subtraction(
    text: str,
    answer: int,
) -> None:
    assert solve_arithmetic_challenge(text) == answer


@pytest.mark.parametrize(
    "text",
    [
        "15 + 8 = ?",
        "请计算：15 * 8 = ?",
        "请计算：一加一等于几？",
    ],
)
def test_arithmetic_challenge_rejects_unrelated_or_unsupported_text(text: str) -> None:
    with pytest.raises(ValueError):
        solve_arithmetic_challenge(text)


class FakeConversation:
    def __init__(self, responses: list[SimpleNamespace | Exception]) -> None:
        self.responses = list(responses)
        self.sent: list[str] = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, traceback):
        return False

    async def send_message(self, text: str) -> SimpleNamespace:
        self.sent.append(text)
        return SimpleNamespace(id=100 + len(self.sent))

    async def get_response(self, message: SimpleNamespace) -> SimpleNamespace:
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def response(text: str, message_id: int) -> SimpleNamespace:
    return SimpleNamespace(raw_text=text, id=message_id)


def test_response_enabled_send_answers_once_and_requires_success_marker(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    conversation = FakeConversation(
        [
            response("请计算：19 - 7 = ?", 201),
            response("✅ 签到成功\n积分明细不重要", 202),
        ]
    )
    client = SimpleNamespace(conversation=Mock(return_value=conversation))
    pool = SimpleNamespace(
        get_client=AsyncMock(return_value=client),
        message_conversation_lock=Mock(return_value=asyncio.Lock()),
    )
    monkeypatch.setattr(
        "app.tg.batch_ops.resolve_target_entity",
        AsyncMock(return_value=SimpleNamespace()),
    )

    result = asyncio.run(
        send_message_with_arithmetic_reply(pool, 7, "@checkin_bot", "/checkin")
    )

    assert conversation.sent == ["/checkin", "12"]
    assert result["answer"] == "12"
    assert result["confirmation_message_id"] == 202


@pytest.mark.parametrize(
    ("responses", "error"),
    [
        ([TimeoutError()], "超时"),
        (
            [
                response("请计算：2 + 3 = ?", 201),
                response("答案错误", 202),
            ],
            "未收到签到成功确认",
        ),
    ],
)
def test_response_enabled_send_reports_timeout_or_missing_success(
    monkeypatch: pytest.MonkeyPatch,
    responses: list[SimpleNamespace | Exception],
    error: str,
) -> None:
    conversation = FakeConversation(responses)
    client = SimpleNamespace(conversation=Mock(return_value=conversation))
    pool = SimpleNamespace(
        get_client=AsyncMock(return_value=client),
        message_conversation_lock=Mock(return_value=asyncio.Lock()),
    )
    monkeypatch.setattr(
        "app.tg.batch_ops.resolve_target_entity",
        AsyncMock(return_value=SimpleNamespace()),
    )

    with pytest.raises(ValueError, match=error):
        asyncio.run(
            send_message_with_arithmetic_reply(pool, 7, "@checkin_bot", "/checkin")
        )

    assert conversation.sent.count("/checkin") == 1
    assert len(conversation.sent) <= 2


def test_conversation_lock_is_shared_only_for_same_account_and_target() -> None:
    pool = ClientPool(SimpleNamespace(), SimpleNamespace())

    first = pool.message_conversation_lock(7, "@Checkin_Bot")
    same = pool.message_conversation_lock(7, " @checkin_bot ")
    other_account = pool.message_conversation_lock(8, "@checkin_bot")

    assert first is same
    assert first is not other_account
