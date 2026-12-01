import asyncio
from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest
from telethon import functions, types

from app.bot.handlers import authorizations_text
from app.bot.keyboards import (
    account_actions_panel,
    authorization_devices_panel,
    authorization_terminate_confirm_panel,
)
from app.tg import account_ops


def authorization(
    authorization_hash: int,
    *,
    current: bool = False,
    device: str = "Test Phone",
) -> types.Authorization:
    now = datetime(2026, 11, 19, 2, 30, tzinfo=UTC)
    return types.Authorization(
        hash=authorization_hash,
        device_model=device,
        platform="Android",
        system_version="16",
        api_id=12345,
        app_name="Telegram Android",
        app_version="12.1",
        date_created=now,
        date_active=now,
        ip="203.0.113.7",
        country="Singapore",
        region="Singapore",
        current=current,
        official_app=True,
    )


def test_account_actions_open_login_devices_and_preserve_page() -> None:
    rows = account_actions_panel(17, accounts_page=3).inline_keyboard
    row = next(
        row
        for row in rows
        if any(button.callback_data == "authdev:list:17:none:3" for button in row)
    )

    assert [(button.text, button.callback_data) for button in row] == [
        ("登录设备", "authdev:list:17:none:3"),
        ("删除账号", "acct_delete:ask:17:3"),
    ]


def test_device_panel_never_offers_to_terminate_current_session() -> None:
    panel = authorization_devices_panel(
        17,
        [authorization(0, current=True, device="Server"), authorization(99)],
        3,
    )
    callbacks = [
        button.callback_data
        for row in panel.inline_keyboard
        for button in row
    ]

    assert "authdev:ask:17:0:3" not in callbacks
    assert "authdev:ask:17:99:3" in callbacks
    assert "authdev:ask:17:all:3" in callbacks
    assert "authdev:list:17:none:3" in callbacks
    assert "acct:17:3" in callbacks


def test_device_termination_requires_two_confirmations() -> None:
    first = authorization_terminate_confirm_panel(17, 99, 3)
    final = authorization_terminate_confirm_panel(17, 99, 3, final=True)

    assert first.inline_keyboard[0][0].callback_data == "authdev:verify:17:99:3"
    assert final.inline_keyboard[0][0].callback_data == "authdev:confirm:17:99:3"
    assert first.inline_keyboard[1][0].callback_data == "authdev:list:17:none:3"


def test_device_text_marks_current_session_and_shows_login_details() -> None:
    text = authorizations_text(
        17,
        [authorization(0, current=True, device="Tokyo Server")],
    )

    assert "当前项目 Session" in text
    assert "Tokyo Server · Telegram Android 12.1" in text
    assert "IP：203.0.113.7 · Singapore / Singapore" in text
    assert "最近活动：2026-11-19 02:30 UTC" in text


def test_single_termination_refuses_current_session() -> None:
    client = AsyncMock()
    client.return_value = type(
        "Authorizations",
        (),
        {"authorizations": [authorization(0, current=True)]},
    )()

    with pytest.raises(ValueError, match="不能终止当前项目 Session"):
        asyncio.run(account_ops.terminate_authorization(client, 0))

    assert client.await_count == 1
    assert isinstance(client.await_args.args[0], functions.account.GetAuthorizationsRequest)


def test_single_termination_uses_selected_authorization_hash() -> None:
    client = AsyncMock()
    client.side_effect = [
        type("Authorizations", (), {"authorizations": [authorization(99)]})(),
        True,
    ]

    result = asyncio.run(account_ops.terminate_authorization(client, 99))

    assert result.hash == 99
    request = client.await_args_list[1].args[0]
    assert isinstance(request, functions.account.ResetAuthorizationRequest)
    assert request.hash == 99


def test_all_termination_preserves_current_session() -> None:
    client = AsyncMock()
    client.side_effect = [
        type(
            "Authorizations",
            (),
            {
                "authorizations": [
                    authorization(0, current=True),
                    authorization(99),
                    authorization(100),
                ]
            },
        )(),
        True,
    ]

    count = asyncio.run(account_ops.terminate_other_authorizations(client))

    assert count == 2
    assert isinstance(
        client.await_args_list[1].args[0],
        functions.auth.ResetAuthorizationsRequest,
    )


def test_all_termination_skips_reset_when_no_other_device_exists() -> None:
    client = AsyncMock()
    client.return_value = type(
        "Authorizations",
        (),
        {"authorizations": [authorization(0, current=True)]},
    )()

    count = asyncio.run(account_ops.terminate_other_authorizations(client))

    assert count == 0
    assert client.await_count == 1
