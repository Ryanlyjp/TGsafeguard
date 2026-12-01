import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.bot import message_handlers


@pytest.mark.parametrize("scope", ["master", "account"])
@pytest.mark.parametrize("field", ["target", "text", "offset", "time"])
def test_rule_edit_cleans_inputs_and_returns_updated_detail(
    monkeypatch: pytest.MonkeyPatch, scope: str, field: str
) -> None:
    rule = SimpleNamespace(
        id=7,
        rule_id=1,
        account_id=2,
        target_ref="@old_bot",
        message_text="/old",
        base_minute=720,
        random_offset_minutes=60,
        read_response=False,
        enabled=True,
        next_run_at=datetime(2026, 11, 24, 4, 0, tzinfo=UTC),
    )
    accounts = [SimpleNamespace(id=2, first_name="Vo46", last_name=None)]
    session = SimpleNamespace(
        get=AsyncMock(return_value=rule),
        scalars=AsyncMock(return_value=SimpleNamespace(all=lambda: accounts)),
        commit=AsyncMock(),
    )

    class SessionContext:
        async def __aenter__(self):
            return session

        async def __aexit__(self, exc_type, exc, traceback):
            return False

    async def update(rule, target, text, hour, minute, offset, session):
        rule.target_ref = target
        rule.message_text = text
        rule.base_minute = hour * 60 + minute
        rule.random_offset_minutes = offset

    updater = AsyncMock(side_effect=update)
    monkeypatch.setattr(message_handlers, "update_rule_template", updater)
    monkeypatch.setattr(message_handlers, "update_schedule", updater)
    monkeypatch.setattr(message_handlers, "_audit_rule_action", AsyncMock())
    state = SimpleNamespace(
        get_data=AsyncMock(return_value={
            "message_flow_message_ids": [101, 102],
            "edit_scope": scope,
            "edit_rule_id": 7,
            "edit_field": field,
            "edit_hour": 13,
        }),
        clear=AsyncMock(),
    )
    bot = SimpleNamespace(delete_messages=AsyncMock())
    message = SimpleNamespace(
        bot=bot,
        chat=SimpleNamespace(id=88),
        from_user=SimpleNamespace(id=99),
        message_id=103,
        text={"target": "@new_bot", "text": "/checkin", "offset": "45", "time": "7"}[field],
        answer=AsyncMock(),
    )
    handler = (
        message_handlers.receive_schedule_edit_minute
        if field == "time" else message_handlers.receive_schedule_edit
    )

    asyncio.run(handler(message, state, lambda: SessionContext()))

    updater.assert_awaited_once()
    session.commit.assert_awaited_once()
    state.clear.assert_awaited_once()
    bot.delete_messages.assert_awaited_once_with(chat_id=88, message_ids=[101, 102, 103])
    message.answer.assert_awaited_once()
    text = message.answer.await_args.args[0]
    assert {"target": "目标：@new_bot", "text": "指令：/checkin", "offset": "±45 分钟", "time": "13:07"}[field] in text
    assert "将从明天生效" in text
    panel = message.answer.await_args.kwargs["reply_markup"]
    callbacks = {button.callback_data for row in panel.inline_keyboard for button in row}
    prefix = "msgmaster" if scope == "master" else "msgrule"
    assert {f"{prefix}:{action}:7" for action in ["target", "text", "time", "offset"]} <= callbacks
    if scope == "master":
        assert "应用账号（1）：Vo46" in text
        assert "msgmaster:accounts:7" in callbacks
        assert [button.text for button in panel.inline_keyboard[-2]] == ["修改应用账号", "读取回复：关"]
    else:
        assert "账号：#2" in text


def test_invalid_rule_edit_preserves_context_for_retry() -> None:
    rule = SimpleNamespace(target_ref="@old_bot", message_text="/checkin")
    session = SimpleNamespace(get=AsyncMock(return_value=rule), commit=AsyncMock())

    class SessionContext:
        async def __aenter__(self):
            return session

        async def __aexit__(self, exc_type, exc, traceback):
            return False

    state = SimpleNamespace(
        get_data=AsyncMock(return_value={"edit_scope": "master", "edit_rule_id": 7, "edit_field": "target"}),
        clear=AsyncMock(),
        update_data=AsyncMock(),
    )
    bot = SimpleNamespace(delete_messages=AsyncMock())
    message = SimpleNamespace(
        text="invalid", message_id=103, bot=bot,
        answer=AsyncMock(return_value=SimpleNamespace(message_id=104)),
    )

    asyncio.run(message_handlers.receive_schedule_edit(message, state, lambda: SessionContext()))

    bot.delete_messages.assert_not_awaited()
    state.clear.assert_not_awaited()
    session.commit.assert_not_awaited()
    assert "@username" in message.answer.await_args.args[0]
