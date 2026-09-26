"""Tests for the rclone copyurl streaming fast-path."""

from __future__ import annotations

import asyncio
import importlib
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock

import pytest

_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def stream_module(monkeypatch):
    """Import stream_download with stubbed collaborators, real links_utils."""
    bot_pkg = ModuleType("bot")
    bot_pkg.__path__ = []
    bot_pkg.LOGGER = SimpleNamespace(info=lambda *a, **k: None)
    bot_pkg.non_queued_dl = set()
    bot_pkg.queue_dict_lock = asyncio.Lock()
    bot_pkg.task_dict = {}
    bot_pkg.task_dict_lock = asyncio.Lock()

    helper_pkg = ModuleType("bot.helper")
    helper_pkg.__path__ = [str(_ROOT / "bot" / "helper")]
    ext_utils_pkg = ModuleType("bot.helper.ext_utils")
    ext_utils_pkg.__path__ = [str(_ROOT / "bot" / "helper" / "ext_utils")]

    task_manager = ModuleType("bot.helper.ext_utils.task_manager")

    async def check_running_tasks(listener, state="dl"):
        bot_pkg.non_queued_dl.add(listener.mid)
        return False, None

    async def start_from_queued():
        return None

    task_manager.check_running_tasks = check_running_tasks
    task_manager.start_from_queued = start_from_queued

    mlu_pkg = ModuleType("bot.helper.mirror_leech_utils")
    mlu_pkg.__path__ = [str(_ROOT / "bot" / "helper" / "mirror_leech_utils")]

    rclone_utils_pkg = ModuleType("bot.helper.mirror_leech_utils.rclone_utils")
    rclone_utils_pkg.__path__ = []
    transfer = ModuleType("bot.helper.mirror_leech_utils.rclone_utils.transfer")

    class _DummyTransfer:
        def __init__(self, listener):
            self.listener = listener

        async def stream(self, url, headers):
            raise AssertionError("stream must not run in this fixture")

    transfer.RcloneTransferHelper = _DummyTransfer

    status_utils_pkg = ModuleType("bot.helper.mirror_leech_utils.status_utils")
    status_utils_pkg.__path__ = []
    queue_status = ModuleType(
        "bot.helper.mirror_leech_utils.status_utils.queue_status"
    )

    class QueueStatus:
        def __init__(self, listener, gid, state):
            self.listener = listener

    queue_status.QueueStatus = QueueStatus
    rclone_status = ModuleType(
        "bot.helper.mirror_leech_utils.status_utils.rclone_status"
    )

    class RcloneStatus:
        def __init__(self, listener, obj, gid, status):
            self.listener = listener

    rclone_status.RcloneStatus = RcloneStatus

    download_utils_pkg = ModuleType(
        "bot.helper.mirror_leech_utils.download_utils"
    )
    download_utils_pkg.__path__ = [
        str(_ROOT / "bot" / "helper" / "mirror_leech_utils" / "download_utils")
    ]

    tg_helper_pkg = ModuleType("bot.helper.telegram_helper")
    tg_helper_pkg.__path__ = []
    message_utils = ModuleType("bot.helper.telegram_helper.message_utils")
    message_utils.send_status_message = AsyncMock()

    monkeypatch.setitem(sys.modules, "bot", bot_pkg)
    monkeypatch.setitem(sys.modules, "bot.helper", helper_pkg)
    monkeypatch.setitem(sys.modules, "bot.helper.ext_utils", ext_utils_pkg)
    monkeypatch.setitem(
        sys.modules, "bot.helper.ext_utils.task_manager", task_manager
    )
    monkeypatch.setitem(sys.modules, "bot.helper.mirror_leech_utils", mlu_pkg)
    monkeypatch.setitem(
        sys.modules, "bot.helper.mirror_leech_utils.rclone_utils", rclone_utils_pkg
    )
    monkeypatch.setitem(
        sys.modules,
        "bot.helper.mirror_leech_utils.rclone_utils.transfer",
        transfer,
    )
    monkeypatch.setitem(
        sys.modules,
        "bot.helper.mirror_leech_utils.status_utils",
        status_utils_pkg,
    )
    monkeypatch.setitem(
        sys.modules,
        "bot.helper.mirror_leech_utils.status_utils.queue_status",
        queue_status,
    )
    monkeypatch.setitem(
        sys.modules,
        "bot.helper.mirror_leech_utils.status_utils.rclone_status",
        rclone_status,
    )
    monkeypatch.setitem(
        sys.modules,
        "bot.helper.mirror_leech_utils.download_utils",
        download_utils_pkg,
    )
    monkeypatch.setitem(sys.modules, "bot.helper.telegram_helper", tg_helper_pkg)
    monkeypatch.setitem(
        sys.modules, "bot.helper.telegram_helper.message_utils", message_utils
    )
    sys.modules.pop(
        "bot.helper.mirror_leech_utils.download_utils.stream_download", None
    )
    return importlib.import_module(
        "bot.helper.mirror_leech_utils.download_utils.stream_download"
    )


def _listener(**over):
    base = dict(
        link="https://example.com/dl/My%20File.zip?token=abc",
        name="",
        mid=1234,
        multi=0,
        is_rss=False,
        is_leech=False,
        is_buzzheavier=False,
        is_gofile=False,
        up_dest="myremote:folder/sub",
        compress=False,
        extract=False,
        join=False,
        sample_video=False,
        screen_shots=False,
        ffmpeg_cmds=None,
        convert_audio="",
        convert_video="",
        name_sub="",
        folder_name="",
        excluded_extensions=["aria2", "!qB"],
        included_extensions=[],
        is_cancelled=False,
        message=SimpleNamespace(),
        on_download_start=AsyncMock(),
    )
    base.update(over)
    return SimpleNamespace(**base)


@pytest.mark.asyncio
async def test_stream_uses_derived_name_and_releases_queue_slot(
    stream_module, monkeypatch
):
    transfers = []

    class Transfer:
        def __init__(self, listener):
            self.listener = listener
            self.stream = AsyncMock()
            transfers.append(self)

    monkeypatch.setattr(
        stream_module, "RcloneTransferHelper", Transfer, raising=False
    )
    listener = _listener()

    assert await stream_module.add_stream_download(listener, []) is True
    assert listener.name == "My File.zip"
    assert len(transfers) == 1
    transfers[0].stream.assert_awaited_once_with(listener.link, [])
    # dl slot taken by check_running_tasks must be freed after streaming
    assert listener.mid not in stream_module.non_queued_dl


@pytest.mark.asyncio
async def test_stream_custom_name_and_headers_forwarded(stream_module, monkeypatch):
    transfers = []

    class Transfer:
        def __init__(self, listener):
            self.listener = listener
            self.stream = AsyncMock()
            transfers.append(self)

    monkeypatch.setattr(
        stream_module, "RcloneTransferHelper", Transfer, raising=False
    )
    headers = ["authorization: Basic eA=="]
    listener = _listener(name="custom.zip")

    assert await stream_module.add_stream_download(listener, headers) is True
    assert listener.name == "custom.zip"
    transfers[0].stream.assert_awaited_once_with(listener.link, headers)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "over",
    [
        {"is_leech": True},
        {"is_buzzheavier": True},
        {"is_gofile": True},
        {"up_dest": "0Ad3f1c9Xy2bZ0tPVA"},  # gdrive id, not an rclone path
        {"compress": True},
        {"extract": True},
        {"join": True},
        {"sample_video": True},
        {"screen_shots": True},
        {"ffmpeg_cmds": {"key": ["-i mltb -c copy mltb.mkv"]}},
        {"convert_audio": "mp3"},
        {"convert_video": "mkv"},
        {"name_sub": "script/code"},
        {"folder_name": "/folder"},
        {"link": "magnet:?xt=urn:btih:0123456789abcdef0123456789abcdef01234567"},
        {"link": "https://example.com/"},  # no name derivable, none given
        {"name": "file.zip", "excluded_extensions": ["zip"]},
        {"name": "file.zip", "included_extensions": ["mkv"]},
    ],
)
async def test_ineligible_falls_back_without_side_effects(stream_module, over):
    listener = _listener(**over)
    assert await stream_module.add_stream_download(listener, []) is False
    assert listener.name == over.get("name", "")
    assert stream_module.non_queued_dl == set()
    assert stream_module.task_dict == {}


@pytest.mark.asyncio
async def test_queued_task_waits_for_event(stream_module, monkeypatch):
    transfers = []

    class Transfer:
        def __init__(self, listener):
            self.listener = listener
            self.stream = AsyncMock()
            transfers.append(self)

    monkeypatch.setattr(
        stream_module, "RcloneTransferHelper", Transfer, raising=False
    )

    release = asyncio.Event()

    async def check_running_tasks(listener, state="dl"):
        stream_module.non_queued_dl.add(listener.mid)
        return True, release

    monkeypatch.setattr(
        stream_module, "check_running_tasks", check_running_tasks, raising=False
    )
    listener = _listener()

    task = asyncio.get_running_loop().create_task(
        stream_module.add_stream_download(listener, [])
    )
    await asyncio.sleep(0)
    assert not task.done()
    release.set()
    assert await task is True
    assert transfers[0].stream.await_count == 1
    assert listener.mid not in stream_module.non_queued_dl
