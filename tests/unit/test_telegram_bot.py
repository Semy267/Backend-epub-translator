import asyncio
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

from app.notifications.templates import (
    render_all_projects_progress,
    render_help_message,
    render_progress_bar,
    render_projects_list_message,
    render_single_project_progress,
    slugify_title,
)
from app.services.telegram_bot_service import TelegramBotService
from app.models.project import Project


def test_slugify_title():
    assert slugify_title("Harry Potter & The Goblet of Fire!") == "harry_potter_the_goblet_of_fire"
    assert slugify_title("Solo Leveling Vol. 1") == "solo_leveling_vol_1"
    assert slugify_title("---Test---") == "test"
    assert slugify_title("") == "project"


def test_render_progress_bar():
    assert render_progress_bar(0.0, length=10) == "░░░░░░░░░░"
    assert render_progress_bar(0.5, length=10) == "█████░░░░░"
    assert render_progress_bar(50.0, length=10) == "█████░░░░░"
    assert render_progress_bar(1.0, length=10) == "██████████"
    assert render_progress_bar(100.0, length=10) == "██████████"


def test_parse_command():
    # Help / Start
    assert TelegramBotService.parse_command("/start") == ("help", None)
    assert TelegramBotService.parse_command("/help") == ("help", None)
    assert TelegramBotService.parse_command("/start@TestBot") == ("help", None)

    # Projects
    assert TelegramBotService.parse_command("/projects") == ("projects", None)
    assert TelegramBotService.parse_command("/projects@TestBot") == ("projects", None)

    # Global Progress / Status
    assert TelegramBotService.parse_command("/progress") == ("all_progress", None)
    assert TelegramBotService.parse_command("/status") == ("all_progress", None)

    # Single project via prefix argument
    assert TelegramBotService.parse_command("/progress Harry Potter") == ("project_progress", "Harry Potter")
    assert TelegramBotService.parse_command("/status p1") == ("project_progress", "p1")

    # Single project via suffix command
    assert TelegramBotService.parse_command("/harry_potter progress") == ("project_progress", "harry_potter")
    assert TelegramBotService.parse_command("/harry_potter status") == ("project_progress", "harry_potter")
    assert TelegramBotService.parse_command("/harry_potter_progress") == ("project_progress", "harry_potter")
    assert TelegramBotService.parse_command("/p1 progress") == ("project_progress", "p1")
    assert TelegramBotService.parse_command("/p1_progress") == ("project_progress", "p1")

    # Retry commands
    assert TelegramBotService.parse_command("/retry") == ("retry_missing_arg", None)
    assert TelegramBotService.parse_command("/retry p1") == ("retry", "p1")
    assert TelegramBotService.parse_command("/p1 retry") == ("retry", "p1")
    assert TelegramBotService.parse_command("/p1_retry") == ("retry", "p1")
    assert TelegramBotService.parse_command("/overlord retry") == ("retry", "overlord")
    assert TelegramBotService.parse_command("/overlord_retry") == ("retry", "overlord")

    # Non-command fallback
    assert TelegramBotService.parse_command("halo bot") == ("unknown", "halo bot")


def test_render_help_message():
    msg = render_help_message(chat_id="123456789")
    assert "Selamat datang di AI EPUB Translator Bot!" in msg
    assert "123456789" in msg
    assert "/projects" in msg
    assert "/progress" in msg
    assert "/&lt;nama_project&gt; progress" in msg
    assert "/&lt;nama_project&gt; retry" in msg


def test_render_projects_list_message():
    projects_data = [
        {
            "id": "proj-1-uuid",
            "title": "Overlord Volume 1",
            "status": "TRANSLATING",
            "progress": 0.456,
            "total_chapters": 10,
            "completed_chapters": 4,
            "failed_chapters_count": 0,
        },
        {
            "id": "proj-2-uuid",
            "title": "Mushoku Tensei",
            "status": "COMPLETED",
            "progress": 1.0,
            "total_chapters": 15,
            "completed_chapters": 15,
            "failed_chapters_count": 0,
        },
    ]

    msg = render_projects_list_message(projects_data)
    assert "Daftar Proyek Buku" in msg
    assert "Overlord Volume 1" in msg
    assert "Mushoku Tensei" in msg
    assert "/p1_progress" in msg
    assert "/p2_progress" in msg
    assert "/p1_retry" in msg


def test_render_single_project_progress():
    p_data = {
        "id": "proj-1-uuid",
        "title": "Dune: Messiah",
        "status": "TRANSLATING",
        "source_language": "en",
        "target_language": "id",
        "progress": 0.625,
        "current_stage": "Translating Chapter 5",
        "current_chapter": "Chapter 5: The Council",
        "current_chapter_order": 5,
        "total_chapters": 8,
        "completed_chapters": 5,
        "failed_chapters_count": 0,
        "input_tokens": 15000,
        "output_tokens": 12000,
        "duration_seconds": 320,
    }

    msg = render_single_project_progress(p_data)
    assert "Dune: Messiah" in msg
    assert "62.5%" in msg
    assert "Chapter 5: The Council" in msg
    assert "5/8 chapter" in msg
    assert "15,000" in msg
    assert "5m 20s" in msg


def test_render_all_projects_progress():
    projects_data = [
        {
            "id": "proj-1",
            "title": "Book Alpha",
            "status": "TRANSLATING",
            "progress": 0.3,
            "current_chapter": "Chapter 3",
            "total_chapters": 10,
            "completed_chapters": 3,
            "failed_chapters_count": 0,
        },
        {
            "id": "proj-2",
            "title": "Book Beta",
            "status": "COMPLETED",
            "progress": 1.0,
            "current_chapter": "Selesai",
            "total_chapters": 5,
            "completed_chapters": 5,
            "failed_chapters_count": 0,
        },
    ]

    msg = render_all_projects_progress(projects_data)
    assert "Status Seluruh Proyek" in msg
    assert "Book Alpha" in msg
    assert "30.0%" in msg
    assert "1 buku" in msg


def test_resolve_project():
    async def _test():
        mock_session = AsyncMock()

        proj1 = Project(id=uuid.UUID("11111111-1111-1111-1111-111111111111"), name="Harry Potter 1")
        proj2 = Project(id=uuid.UUID("22222222-2222-2222-2222-222222222222"), name="Lord of the Rings")

        mock_scalars = MagicMock()
        mock_scalars.all.return_value = [proj1, proj2]

        mock_result = MagicMock()
        mock_result.scalars.return_value = mock_scalars
        mock_session.execute.return_value = mock_result

        # 1. By index
        res_p1 = await TelegramBotService.resolve_project(mock_session, "p1")
        assert res_p1 == proj1

        res_p2 = await TelegramBotService.resolve_project(mock_session, "2")
        assert res_p2 == proj2

        # 2. By slug
        res_slug = await TelegramBotService.resolve_project(mock_session, "harry_potter_1")
        assert res_slug == proj1

        # 3. By partial title substring
        res_sub = await TelegramBotService.resolve_project(mock_session, "rings")
        assert res_sub == proj2

        # 4. By UUID prefix
        res_uuid = await TelegramBotService.resolve_project(mock_session, "11111111")
        assert res_uuid == proj1

        # 5. Non-existent
        res_none = await TelegramBotService.resolve_project(mock_session, "non_existent_book")
        assert res_none is None

    asyncio.run(_test())


def test_handle_update_help():
    async def _test():
        update = {
            "message": {
                "chat": {"id": 12345},
                "text": "/help",
            }
        }

        with patch("app.services.telegram_bot_service.send_telegram_message", new_callable=AsyncMock) as mock_send:
            mock_send.return_value = True
            res = await TelegramBotService.handle_update(update, bot_token="fake-token")
            assert res is True
            mock_send.assert_called_once()
            call_args = mock_send.call_args[1]
            assert call_args["chat_id"] == 12345
            assert "Selamat datang di AI EPUB Translator Bot!" in call_args["text"]

    asyncio.run(_test())
