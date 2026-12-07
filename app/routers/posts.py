import asyncio
import math
from collections.abc import Mapping
from typing import Annotated, Any, Literal

import aiohttp
from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, ConfigDict

from app.backend.client import BackendError
from app.backend.error_text import Site
from app.backend.models import ChartDetails, Notification
from app.context import AppContext
from app.errors import SonolusError
from app.items import (
    LevelKit,
    level_kit,
    notification_description,
    notification_post,
    param_list,
    param_text,
    uwu_items,
    uwu_levels,
)
from app.names import row_id
from app.routers.common import (
    OUT_OF_RANGE,
    LevelSection,
    PostSection,
    UserSection,
    backend,
    check_page,
    parse_form,
    require_session,
    respond,
    select_option,
)
from app.sonolus_core import (
    PostItem,
    ServerForm,
    ServerItemDetails,
    ServerItemInfo,
    ServerItemList,
    ServerItemSection,
    ServerSubmitItemActionRequest,
    ServerSubmitItemActionResponse,
    UserItem,
)
from app.state import Context, RequestState, State

router = APIRouter()
item_router = APIRouter()

NOTIFICATION_PREFIX = "notification-"
NAMED_ACCOUNTS = (("owner_id", "owner"), ("collaborator_id", "collaborator"))


class PostAction(BaseModel):
    """Values submitted from a post action form.

    Attributes:
        model_config: Ignores unknown values.
        type: ``accept`` or ``decline``.
    """

    model_config = ConfigDict(extra="ignore")

    type: Literal["accept", "decline"]


def labeled_user(account_id: str, label: str) -> UserItem:
    """Build a user item from an account id and its ``username#handle`` label.

    Args:
        account_id: Account id.
        label: Account label stored in the notification.

    Returns:
        UserItem: The user item.
    """
    username, _, handle = label.rpartition("#")
    return UserItem(name=account_id, title=username or label, handle=handle, tags=[])


def notification_users(params: Mapping[str, Any]) -> list[UserItem]:
    """Build the user items of the accounts a notification names.

    Args:
        params: Notification params.

    Returns:
        list[UserItem]: The users, the owner or collaborator first, then the newest actors.
    """
    users = [
        labeled_user(param_text(params, id_key), param_text(params, label_key))
        for id_key, label_key in NAMED_ACCOUNTS
        if param_text(params, id_key) and param_text(params, label_key)
    ]
    actors = zip(param_list(params, "actor_ids"), param_list(params, "actors"), strict=False)
    users += [labeled_user(account_id, label) for account_id, label in actors]
    return users


async def notification_chart(
    context: AppContext, session: str, params: Mapping[str, Any]
) -> ChartDetails | None:
    """Read the chart a notification is about.

    Args:
        context: App context.
        session: Player session.
        params: Notification params.

    Returns:
        ChartDetails | None: The chart, None when there is none or the player can't see it.
    """
    chart_id = param_text(params, "chart_id")
    if not chart_id:
        return None
    try:
        return await context.backend.chart(session, chart_id, preview=True)
    except (BackendError, aiohttp.ClientError, TimeoutError):
        return None


async def answerable(context: AppContext, session: str, notification: Notification) -> bool:
    """Check whether a notification is an invite or offer the player can still answer.

    Args:
        context: App context.
        session: Player session.
        notification: The notification.

    Returns:
        bool: Whether to offer Accept and Decline.
    """
    params = notification.params
    try:
        if notification.template == "collaboration_invite":
            invite_id = param_text(params, "invite_id")
            invites = await context.backend.pending_invites(session)
            return any(invite.id == invite_id for invite in invites)
        if notification.template == "ownership_offer":
            chart_id = param_text(params, "chart_id")
            offers = await context.backend.pending_offers(session)
            return any(offer.chart_id == chart_id for offer in offers)
    except (BackendError, aiohttp.ClientError, TimeoutError):
        return False
    return False


async def notification_kit(context: AppContext, state: RequestState) -> LevelKit | None:
    """Collect the level resources for a notification's chart, None when they can't load.

    Args:
        context: App context.
        state: Player configuration.

    Returns:
        LevelKit | None: The resources.
    """
    try:
        return await level_kit(context, state)
    except (SonolusError, BackendError, aiohttp.ClientError, TimeoutError):
        return None


def answer_actions() -> list[ServerForm]:
    """Build the Accept and Decline actions of an invite or offer.

    Returns:
        list[ServerForm]: The actions.
    """
    return [
        ServerForm(
            type="accept", title="#ACCEPT", icon="check", requireConfirmation=True, options=[]
        ),
        ServerForm(
            type="decline", title="#REJECT", icon="xMark", requireConfirmation=True, options=[]
        ),
    ]


def newest_first(posts: list[PostItem]) -> list[PostItem]:
    """Sort posts newest first, keeping the order of equal times.

    Args:
        posts: Posts to sort.

    Returns:
        list[PostItem]: The sorted posts.
    """
    return sorted(posts, key=lambda post: post.time, reverse=True)


async def static_posts(context: AppContext) -> list[PostItem]:
    """Return the announcements newest first.

    Args:
        context: App context.

    Returns:
        list[PostItem]: The announcements.
    """
    return newest_first([post.item for post in await context.resources.static_posts()])


@router.get("/sonolus/posts/info")
async def posts_info(
    context: Context, state: State, type: Literal["announcements", "notifications"]
) -> Response:
    """Return the newest announcements or the player's unread notifications.

    Args:
        context: App context.
        state: Player configuration.
        type: Which posts to show.

    Returns:
        Response: The post info.
    """
    loc = state.loc
    banner = await context.banner.get()
    if type == "announcements":
        size = context.constants.lists.resource_section_size
        posts = await static_posts(context)
        section = PostSection(
            title="#NEWEST",
            icon="post",
            itemType="post",
            items=uwu_items(posts[:size], state),
        )
    else:
        page = await backend(
            context.backend.notifications(state.session, 0, only_unread=True),
            Site.DETAIL,
            loc,
        )
        source = context.config.server.public_url
        notifications = [notification_post(item, state, source) for item in page.items]
        if notifications:
            section = PostSection(
                title=loc.notification.UNREAD,
                icon="bell",
                description=loc.notification.NOTIFICATION_DESC_UNREAD,
                itemType="post",
                items=notifications,
            )
        else:
            section = PostSection(
                title=loc.notification.NOTIFICATION,
                icon="bell",
                description=loc.notification.NOTIFICATION_DESC,
                itemType="post",
                items=[],
            )
    return respond(
        ServerItemInfo(
            sections=[section],
            searches=[
                ServerForm(
                    type="advanced",
                    title="#ADVANCED",
                    icon="advanced",
                    requireConfirmation=False,
                    options=[
                        select_option(
                            "post_type",
                            "#TYPE",
                            "all",
                            [
                                ("all", "#ALL"),
                                ("announcements", loc.announcements),
                                ("notifications", loc.notification.NOTIFICATION),
                            ],
                        )
                    ],
                )
            ],
            banner=banner,
        )
    )


async def _notification_window(
    context: AppContext, state: RequestState, offset: int, size: int
) -> tuple[list[Notification], int]:
    """Load a window of the player's notifications and their total count.

    Args:
        context: App context.
        state: Player configuration.
        offset: Index of the first notification, newest first.
        size: Notifications wanted.

    Returns:
        tuple[list[Notification], int]: The window and the total number of notifications.
    """
    loc = state.loc
    client = context.backend
    chunk = context.constants.lists.backend_max_limit
    calls = [
        backend(
            client.notification_window(state.session, index, min(chunk, offset + size - index)),
            Site.DETAIL,
            loc,
        )
        for index in range(offset, offset + size, chunk)
    ]
    pages = await asyncio.gather(*calls)
    return [item for page in pages for item in page.items], pages[0].total


def merge_page(
    statics: list[PostItem],
    window: list[PostItem],
    window_start: int,
    total: int,
    start: int,
    end: int,
) -> list[PostItem]:
    """Pick the posts of one page from announcements merged into newest-first notifications.

    Args:
        statics: Every announcement, newest first.
        window: Notifications from window_start on, covering every one that can reach the page.
        window_start: Index of the first window notification.
        total: Total number of notifications.
        start: First merged position of the page.
        end: Merged position after the page.

    Returns:
        list[PostItem]: The page, newest first, announcements before notifications of equal time.
    """
    placed: list[tuple[int, PostItem]] = []
    for offset, post in enumerate(window):
        newer_statics = sum(1 for static in statics if static.time >= post.time)
        placed.append((window_start + offset + newer_statics, post))
    for rank, static in enumerate(statics):
        older = next(
            (
                window_start + offset
                for offset, post in enumerate(window)
                if post.time <= static.time
            ),
            None,
        )
        if older is None:
            if window_start + len(window) < total:
                continue
            older = total
        elif older == window_start and window_start > 0:
            continue
        placed.append((older + rank, static))
    placed.sort(key=lambda entry: entry[0])
    return [post for position, post in placed if start <= position < end]


@router.get("/sonolus/posts/list")
async def posts_list(
    context: Context,
    state: State,
    page: Annotated[int, Query(ge=0)] = 0,
    post_type: Literal["all", "announcements", "notifications"] | None = None,
) -> Response:
    """Return a page of announcements and notifications, newest first.

    Args:
        context: App context.
        state: Player configuration.
        page: Zero-based page.
        post_type: Which posts to list, all when absent.

    Returns:
        Response: The page of posts.
    """
    lists = context.constants.lists
    check_page(page, lists.max_page)
    per_page = lists.per_page("posts")
    start = page * per_page
    end = start + per_page
    statics: list[PostItem] = []
    if post_type in ("all", "announcements", None):
        statics = await static_posts(context)
    wants_notifications = post_type in ("all", "notifications", None)
    if wants_notifications and not state.session and post_type == "notifications":
        raise SonolusError(401)
    if wants_notifications and state.session:
        window_start = max(0, start - len(statics))
        notifications, count = await _notification_window(
            context, state, window_start, end - window_start
        )
        source = context.config.server.public_url
        window = [notification_post(item, state, source) for item in notifications]
        items = merge_page(statics, window, window_start, count, start, end)
        total = len(statics) + count
    else:
        items = statics[start:end]
        total = len(statics)
    page_count = math.ceil(total / per_page)
    if page_count == 0:
        return respond(ServerItemList[PostItem](pageCount=0, items=[]))
    if page >= page_count:
        raise SonolusError(404, OUT_OF_RANGE)
    return respond(ServerItemList[PostItem](pageCount=page_count, items=uwu_items(items, state)))


@item_router.get("/sonolus/posts/{item_name}")
async def post_details(item_name: str, context: Context, state: State) -> Response:
    """Return an announcement or one of the player's notifications.

    Notifications link their chart and the accounts they name, and invites and offers the player
    can still answer get Accept and Decline.

    Args:
        item_name: Post name, ``notification-<id>`` for notifications.
        context: App context.
        state: Player configuration.

    Returns:
        Response: The post details.
    """
    loc = state.loc
    actions: list[ServerForm] = []
    sections: list[ServerItemSection] = []
    if item_name.startswith(NOTIFICATION_PREFIX):
        if not state.session:
            raise SonolusError(401, loc.not_logged_in)
        notification_id = row_id(item_name.removeprefix(NOTIFICATION_PREFIX))
        if notification_id is None:
            raise SonolusError(422, loc.not_found)
        notification = await backend(
            context.backend.notification(state.session, notification_id),
            Site.NOTIFICATION_OPEN,
            loc,
        )
        item = notification_post(notification, state, context.config.server.public_url)
        description = notification_description(notification, state)
        chart, can_answer = await asyncio.gather(
            notification_chart(context, state.session, notification.params),
            answerable(context, state.session, notification),
        )
        if can_answer:
            actions = answer_actions()
        if chart is not None and (kit := await notification_kit(context, state)) is not None:
            sections.append(
                LevelSection(
                    title="#LEVEL",
                    icon="level",
                    itemType="level",
                    items=uwu_levels([kit.level(chart)], state),
                )
            )
        users = notification_users(notification.params)
        if users:
            sections.append(UserSection(title="#USER", icon="user", itemType="user", items=users))
    else:
        found = next(
            (
                post
                for post in await context.resources.static_posts()
                if post.item.name == item_name
            ),
            None,
        )
        if found is None:
            raise SonolusError(404, loc.not_found)
        item = found.item
        description = found.description
    return respond(
        ServerItemDetails[PostItem](
            item=item,
            description=description,
            actions=actions,
            hasCommunity=False,
            leaderboards=[],
            sections=sections,
        )
    )


@item_router.post("/sonolus/posts/{item_name}/submit")
async def post_submit(
    item_name: str, context: Context, state: State, body: ServerSubmitItemActionRequest
) -> Response:
    """Accept or decline the invite or offer a notification carries.

    Args:
        item_name: Post name, ``notification-<id>``.
        context: App context.
        state: Player configuration.
        body: Submitted form values.

    Returns:
        Response: Tells the client to refresh the post.
    """
    loc = state.loc
    session = require_session(state)
    form = parse_form(PostAction, body.values)
    notification_id = (
        row_id(item_name.removeprefix(NOTIFICATION_PREFIX))
        if item_name.startswith(NOTIFICATION_PREFIX)
        else None
    )
    if notification_id is None:
        raise SonolusError(404, loc.not_found)
    notification = await backend(
        context.backend.notification(session, notification_id), Site.NOTIFICATION_OPEN, loc
    )
    params = notification.params
    accept = form.type == "accept"
    match notification.template:
        case "collaboration_invite":
            await backend(
                context.backend.answer_invite(session, param_text(params, "invite_id"), accept),
                Site.SOCIAL,
                loc,
            )
        case "ownership_offer":
            await backend(
                context.backend.answer_offer(session, param_text(params, "chart_id"), accept),
                Site.SOCIAL,
                loc,
            )
        case _:
            raise SonolusError(404, loc.not_found)
    return respond(ServerSubmitItemActionResponse(key="", hashes=[], shouldUpdateItem=True))
