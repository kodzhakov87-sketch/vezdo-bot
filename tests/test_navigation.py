from types import SimpleNamespace
from unittest.mock import AsyncMock

from app.handlers import common
from app.keyboards import category_keyboard, flow_cancel_keyboard


def _callbacks(keyboard) -> set[str]:
    return {
        button.callback_data
        for row in keyboard.inline_keyboard
        for button in row
        if button.callback_data
    }


def test_client_text_steps_always_offer_main_menu() -> None:
    for language in ("ru", "me", "en"):
        assert _callbacks(flow_cancel_keyboard(language)) == {"flow:cancel"}
        assert "flow:cancel" in _callbacks(
            category_keyboard({"minor_repair": "Repair"}, language)
        )


async def test_start_clears_an_active_flow(monkeypatch) -> None:
    state = SimpleNamespace(clear=AsyncMock())
    message = SimpleNamespace(
        from_user=SimpleNamespace(id=481512687),
        answer=AsyncMock(),
    )
    ensure_user = AsyncMock()
    monkeypatch.setattr(common, "ensure_user", ensure_user)

    session = object()
    await common.start(message, state, session)

    state.clear.assert_awaited_once()
    ensure_user.assert_awaited_once_with(session, message.from_user)
    message.answer.assert_awaited_once()
