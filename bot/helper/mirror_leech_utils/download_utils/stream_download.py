from os.path import basename as ospath_basename
from secrets import token_urlsafe
from urllib.parse import unquote, urlparse

from .... import (
    LOGGER,
    non_queued_dl,
    queue_dict_lock,
    task_dict,
    task_dict_lock,
)
from ...ext_utils.links_utils import is_rclone_path
from ...ext_utils.task_manager import check_running_tasks, start_from_queued
from ...mirror_leech_utils.rclone_utils.transfer import RcloneTransferHelper
from ...mirror_leech_utils.status_utils.queue_status import QueueStatus
from ...mirror_leech_utils.status_utils.rclone_status import RcloneStatus
from ...telegram_helper.message_utils import send_status_message


def stream_eligible(listener, name):
    return (
        listener.link.startswith(("http://", "https://"))
        and not listener.is_leech
        and not listener.is_buzzheavier
        and not listener.is_gofile
        and is_rclone_path(listener.up_dest)
        and not listener.compress
        and not listener.extract
        and not listener.join
        and not listener.sample_video
        and not listener.screen_shots
        and not listener.ffmpeg_cmds
        and not listener.convert_audio
        and not listener.convert_video
        and not listener.name_sub
        and not listener.folder_name
        and bool(name)
        and not name.strip().lower().endswith(tuple(listener.excluded_extensions))
        and (
            not listener.included_extensions
            or name.strip().lower().endswith(tuple(listener.included_extensions))
        )
    )


async def add_stream_download(listener, headers):
    name = listener.name or unquote(
        ospath_basename(urlparse(listener.link).path)
    ).strip()
    if not stream_eligible(listener, name):
        return False
    listener.name = name

    gid = token_urlsafe(10)
    add_to_queue, event = await check_running_tasks(listener)
    if add_to_queue:
        LOGGER.info(f"Added to Queue/Download: {name}")
        async with task_dict_lock:
            task_dict[listener.mid] = QueueStatus(listener, gid, "dl")
        await listener.on_download_start()
        if listener.multi <= 1 and not listener.is_rss:
            await send_status_message(listener.message)
        await event.wait()
        if listener.is_cancelled:
            return True

    RCTransfer = RcloneTransferHelper(listener)
    async with task_dict_lock:
        task_dict[listener.mid] = RcloneStatus(listener, RCTransfer, gid, "dl")
    if add_to_queue:
        LOGGER.info(f"Start Queued Download from Stream: {name}")
    else:
        LOGGER.info(f"Stream Download: {name}")
        await listener.on_download_start()
        if listener.multi <= 1 and not listener.is_rss:
            await send_status_message(listener.message)

    await RCTransfer.stream(listener.link, headers)

    # release the download slot normally freed at the dl -> up transition
    async with queue_dict_lock:
        if listener.mid in non_queued_dl:
            non_queued_dl.remove(listener.mid)
    await start_from_queued()
    return True
