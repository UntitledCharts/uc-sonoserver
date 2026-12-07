import asyncio
from typing import Annotated, Literal

import aiohttp
from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, ConfigDict, Field

from app.backend.client import BackendError
from app.backend.error_text import Site, to_sonolus_error
from app.backend.models import FollowEntry, Profile, PublicAccount, TaggedAccount
from app.context import AppContext
from app.errors import SonolusError
from app.items import account_tags, level_kit, user_item, uwu_levels
from app.localization import Loc
from app.names import ACCOUNT_ID_PATTERN
from app.routers.common import (
    LevelSection,
    UserSection,
    backend,
    check_page,
    invalid_page,
    parse_form,
    require_session,
    respond,
    toggle_option,
)
from app.sonolus_core import (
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

UserList = Literal["suggested", "following", "followers", "blocked"]


class UserAction(BaseModel):
    """Values submitted from a user action form.

    Attributes:
        model_config: Ignores unknown values.
        type: Action type.
        delete: Also delete the account's content when banning.
        confirmed: The ``#CONFIRM`` toggle.
    """

    model_config = ConfigDict(extra="ignore")

    type: str
    delete: bool = False
    confirmed: bool = Field(default=False, alias="_")


def list_title(kind: UserList, loc: Loc) -> str:
    """Name one of the player's user lists.

    Args:
        kind: The list.
        loc: Player locale.

    Returns:
        str: The title.
    """
    match kind:
        case "suggested":
            return "#RECOMMENDED"
        case "following":
            return "#FOLLOWING"
        case "followers":
            return loc.social.FOLLOWERS
        case "blocked":
            return loc.social.BLOCKED


def list_section(
    kind: UserList, loc: Loc, accounts: list[TaggedAccount], size: int, more: bool
) -> UserSection:
    """Build a section of accounts, opening the whole list of the player's own ones.

    Args:
        kind: The list the accounts come from.
        loc: Player locale.
        accounts: The accounts.
        size: Most accounts shown.
        more: Link to the player's whole list.

    Returns:
        UserSection: The section.
    """
    title = list_title(kind, loc)
    return UserSection(
        title=title,
        icon="user",
        itemType="user",
        items=[user_item(account) for account in accounts[:size]],
        search=(
            ServerForm(type=kind, title=title, requireConfirmation=False, options=[])
            if more
            else None
        ),
        searchValues=f"type={kind}" if more else None,
    )


def entry_accounts(entries: list[FollowEntry]) -> list[TaggedAccount]:
    """Take the accounts out of follow or block entries.

    Args:
        entries: The entries.

    Returns:
        list[TaggedAccount]: Their accounts.
    """
    return [entry.account for entry in entries]


def social_actions(profile: Profile, loc: Loc) -> list[ServerForm]:
    """Build the follow, bell and block actions on another player's profile.

    Args:
        profile: The profile with the viewer's state.
        loc: Player locale.

    Returns:
        list[ServerForm]: The actions, none when logged out or on the player's own profile.
    """
    viewer = profile.viewer
    if viewer is None:
        return []
    if viewer.blocked:
        return [
            ServerForm(
                type="unblock",
                title=loc.social.unblock,
                icon="show",
                requireConfirmation=False,
                options=[],
            )
        ]
    name = profile.account.username
    actions: list[ServerForm] = []
    if viewer.following:
        actions.append(
            ServerForm(
                type="unfollow",
                title="#UNFOLLOW",
                icon="minus",
                requireConfirmation=False,
                options=[],
            )
        )
        actions.append(
            ServerForm(
                type="unsubscribe",
                title="#UNSUBSCRIBE",
                icon="bellSlash",
                description=loc.social.unsubscribe_desc(name),
                requireConfirmation=False,
                options=[],
            )
            if viewer.notify
            else ServerForm(
                type="subscribe",
                title="#SUBSCRIBE",
                icon="bell",
                description=loc.social.subscribe_desc(name),
                requireConfirmation=False,
                options=[],
            )
        )
    else:
        actions.append(
            ServerForm(
                type="follow",
                title="#FOLLOW",
                icon="plus",
                requireConfirmation=False,
                options=[],
            )
        )
    actions.append(
        ServerForm(
            type="block",
            title=loc.social.block,
            icon="hide",
            description=loc.social.block_desc,
            requireConfirmation=True,
            options=[],
        )
    )
    return actions


async def moderation_actions(
    context: AppContext, state: RequestState, account: PublicAccount
) -> list[ServerForm]:
    """Build the ban or unban action admins get on other players.

    Args:
        context: App context.
        state: Player configuration.
        account: The profile's account.

    Returns:
        list[ServerForm]: The actions, none for players who may not ban this account.
    """
    loc = state.loc
    if not state.session or account.is_admin:
        return []
    try:
        me = await context.backend.me(state.session)
    except (BackendError, aiohttp.ClientError, TimeoutError):
        return []
    if not me.account.is_admin or me.account.id == account.id:
        return []
    if account.banned:
        return [
            ServerForm(
                type="unban",
                title=loc.unban,
                icon="unlock",
                requireConfirmation=True,
                options=[],
            )
        ]
    return [
        ServerForm(
            type="ban",
            title=loc.ban,
            icon="lock",
            requireConfirmation=True,
            options=[
                *(
                    [
                        toggle_option(
                            "delete",
                            loc.ban_delete,
                            True,
                            description=loc.ban_delete_desc,
                        )
                    ]
                    if "account.delete" in me.account.permissions
                    else []
                ),
                toggle_option(
                    "_",
                    "#CONFIRM",
                    False,
                    description=loc.ban_confirm,
                    required=True,
                ),
            ],
        )
    ]


@router.get("/sonolus/users/info")
async def users_info(context: Context, state: State) -> Response:
    """Return the player's suggested, followed, following and blocked accounts.

    Args:
        context: App context.
        state: Player configuration.

    Returns:
        Response: The user info.
    """
    loc = state.loc
    session = require_session(state)
    client = context.backend
    me = await backend(client.me(session), Site.DETAIL, loc)
    suggested, following, followers, blocked = await asyncio.gather(
        backend(client.follow_suggestions(session), Site.DETAIL, loc),
        backend(client.following(session, me.account.id, 0), Site.DETAIL, loc),
        backend(client.followers(session, me.account.id, 0), Site.DETAIL, loc),
        backend(client.blocks(session, 0), Site.DETAIL, loc),
    )
    size = context.constants.lists.user_section_size
    lists: list[tuple[UserList, list[TaggedAccount]]] = [
        ("suggested", suggested),
        ("following", entry_accounts(following.items)),
        ("followers", entry_accounts(followers.items)),
        ("blocked", entry_accounts(blocked.items)),
    ]
    return respond(
        ServerItemInfo(
            sections=[
                list_section(kind, loc, accounts, size, more=True)
                for kind, accounts in lists
                if accounts
            ],
            banner=await context.banner.get(),
        )
    )


@router.get("/sonolus/users/list")
async def users_list(
    context: Context,
    state: State,
    type: str = "following",  # noqa: A002
    page: Annotated[int, Query(ge=0)] = 0,
) -> Response:
    """Return a page of one of the player's user lists.

    Args:
        context: App context.
        state: Player configuration.
        type: ``suggested``, ``following``, ``followers`` or ``blocked``.
        page: Zero-based page.

    Returns:
        Response: The page of users.
    """
    loc = state.loc
    session = require_session(state)
    check_page(page, context.constants.lists.max_page)
    client = context.backend
    accounts: list[TaggedAccount]
    match type:
        case "suggested":
            accounts = await backend(client.follow_suggestions(session), Site.DETAIL, loc)
            page_count = 1 if accounts else 0
        case "following" | "followers":
            me = await backend(client.me(session), Site.DETAIL, loc)
            listing = client.following if type == "following" else client.followers
            result = await backend(listing(session, me.account.id, page), Site.DETAIL, loc)
            accounts, page_count = entry_accounts(result.items), result.page_count
        case "blocked":
            result = await backend(client.blocks(session, page), Site.DETAIL, loc)
            accounts, page_count = entry_accounts(result.items), result.page_count
        case _:
            raise SonolusError(404, loc.not_found)
    if page > page_count:
        raise invalid_page(loc, page, page_count)
    return respond(
        ServerItemList[UserItem](
            pageCount=page_count, items=[user_item(account) for account in accounts]
        )
    )


@item_router.get("/sonolus/users/{user_id}")
async def user_details(user_id: str, context: Context, state: State) -> Response:
    """Return a user with their charts and follows, and the follow, block and ban actions.

    Args:
        user_id: Sonolus account id.
        context: App context.
        state: Player configuration.

    Returns:
        Response: The user details.
    """
    loc = state.loc
    if not ACCOUNT_ID_PATTERN.fullmatch(user_id):
        raise SonolusError(404)
    client = context.backend
    try:
        profile, following, followers = await asyncio.gather(
            client.profile(state.session, user_id),
            client.following(state.session, user_id, 0),
            client.followers(state.session, user_id, 0),
        )
    except BackendError as error:
        if error.status == 404:
            raise SonolusError(404) from None
        raise to_sonolus_error(error, Site.DETAIL, loc) from None
    account = profile.account
    actions = [
        *social_actions(profile, loc),
        *await moderation_actions(context, state, account),
    ]
    kit = await level_kit(context, state)
    size = context.constants.lists.user_section_size
    own = bool(state.session) and profile.viewer is None
    sections: list[ServerItemSection] = [
        LevelSection(
            title="#POPULAR",
            icon="level",
            itemType="level",
            items=uwu_levels([kit.level(chart) for chart in profile.charts], state),
        )
    ]
    if profile.collaborations:
        sections.append(
            LevelSection(
                title="#COLLABORATION",
                icon="level",
                itemType="level",
                items=uwu_levels([kit.level(chart) for chart in profile.collaborations], state),
            )
        )
    follows: list[tuple[UserList, list[FollowEntry]]] = [
        ("following", following.items),
        ("followers", followers.items),
    ]
    for kind, entries in follows:
        if entries:
            sections.append(list_section(kind, loc, entry_accounts(entries), size, more=own))
    return respond(
        ServerItemDetails[UserItem](
            item=UserItem(
                name=account.id,
                title=account.username,
                handle=str(account.handle),
                tags=account_tags(account),
            ),
            description=loc.social.follow_counts(account.followers, account.following),
            actions=actions,
            hasCommunity=False,
            leaderboards=[],
            sections=sections,
        )
    )


@item_router.post("/sonolus/users/{user_id}/submit")
async def user_submit(
    user_id: str, context: Context, state: State, body: ServerSubmitItemActionRequest
) -> Response:
    """Follow, unfollow, block, unblock, ban or unban a user, or turn their bell on or off.

    Args:
        user_id: Sonolus account id.
        context: App context.
        state: Player configuration.
        body: Submitted form values.

    Returns:
        Response: Tells the client to refresh the user.
    """
    loc = state.loc
    session = require_session(state)
    form = parse_form(UserAction, body.values)
    if not ACCOUNT_ID_PATTERN.fullmatch(user_id):
        site = Site.ACCOUNT_MODERATION if form.type in ("ban", "unban") else Site.SOCIAL
        raise to_sonolus_error(BackendError(404, "error.account.not_found"), site, loc)
    client = context.backend
    match form.type:
        case "follow":
            await backend(client.follow(session, user_id, True), Site.SOCIAL, loc)
        case "subscribe" | "unsubscribe":
            await backend(
                client.set_follow_notify(session, user_id, form.type == "subscribe"),
                Site.SOCIAL,
                loc,
            )
        case "unfollow":
            await backend(client.unfollow(session, user_id), Site.SOCIAL, loc)
        case "block":
            await backend(client.block(session, user_id), Site.SOCIAL, loc)
        case "unblock":
            await backend(client.unblock(session, user_id), Site.SOCIAL, loc)
        case "ban":
            if not form.confirmed:
                raise SonolusError(400, loc.ban_confirm)
            await backend(client.ban(session, user_id, form.delete), Site.ACCOUNT_MODERATION, loc)
        case "unban":
            await backend(client.unban(session, user_id), Site.ACCOUNT_MODERATION, loc)
        case _:
            raise SonolusError(404, loc.not_found)
    return respond(ServerSubmitItemActionResponse(key="", hashes=[], shouldUpdateItem=True))
