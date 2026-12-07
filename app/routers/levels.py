import asyncio
import decimal
from typing import Annotated, Literal

import aiohttp
from fastapi import APIRouter, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from app.backend.client import BackendError, QueryValue
from app.backend.error_text import Site
from app.backend.models import (
    Chart,
    ChartDetails,
    ChartNotificationSettings,
    ChartSpotlight,
    OfficialTag,
    ServedPromotion,
)
from app.client_ip import client_ip
from app.context import AppContext
from app.errors import SonolusError
from app.items import (
    LevelKit,
    account_label,
    known_tags,
    level_kit,
    notice_block,
    rating_text,
    uwu_levels,
)
from app.localization import Loc
from app.names import promoted_name
from app.rated import RATED, SPOTLIGHT_TIER, STAFF_PICK_TIER, parse_rated, rated_names, tiers_query
from app.routers.common import (
    multi_option,
    LevelSection,
    backend,
    check_page,
    invalid_page,
    parse_form,
    parse_values,
    reason_values,
    report_form,
    report_reasons,
    require_chart_id,
    require_session,
    respond,
    select_option,
    slider_option,
    rated_values,
    tag_names,
    tag_options,
    tag_query,
    text_area_option,
    text_option,
    toggle_option,
)
from app.settings import Constants
from app.sonolus_core import (
    LevelItem,
    ServerForm,
    ServerItemDetails,
    ServerItemInfo,
    ServerItemLeaderboard,
    ServerItemList,
    ServerOption,
    ServerSubmitItemActionRequest,
    ServerSubmitItemActionResponse,
    Tag,
)
from app.state import Context, RequestState, State

router = APIRouter()
item_router = APIRouter()

SortBy = Literal[
    "created_at",
    "published_at",
    "rating",
    "likes",
    "comments",
    "decaying_likes",
    "abc",
    "random",
]
LEADERBOARD_TYPES = (
    ("arcade_score_speed", "ARCADE_SCORE_SPEED"),
    ("accuracy_score", "ACCURACY_SCORE"),
    ("arcade_score_no_speed", "ARCADE_SCORE_NO_SPEED"),
    ("rank_match", "RANK_MATCH"),
    ("least_combo_breaks", "LEAST_COMBO_BREAKS"),
    ("least_misses", "LEAST_MISSES"),
    ("perfect", "PERFECT"),
)
VISIBILITY_ICONS = {"PUBLIC": "globe", "PRIVATE": "lock", "UNLISTED": "unlock"}
CHART_TEMPLATES = (
    "chart_comment",
    "comment_reply",
    "collaboration_accepted",
    "collaboration_permissions",
)
VIEWER_TEMPLATES = ("comment_reply",)


class LevelAction(BaseModel):
    """Values submitted from a level action form.

    Attributes:
        model_config: Ignores unknown values.
        type: Action type.
        visibility: Chosen visibility.
        constant: New rating text.
        confirm_finished: Make public confirmation.
        confirm_joke: Make public confirmation.
        confirm_official: Make public confirmation.
        confirm_jacket: Make public confirmation.
        confirm_title: Make public confirmation.
        confirm_bpm: Make public confirmation.
        confirm_tags: Make public confirmation.
        confirm_notice: Confirms the moderator notice was reviewed.
        notice: Moderator notice written with a staff visibility change.
        force: Staff make public without a preview.
        confirmed: The ``#CONFIRM`` toggle.
        reason: Chosen report reason.
        explanation: Report explanation.
    """

    model_config = ConfigDict(extra="ignore")

    type: str
    visibility: Literal["UNLISTED", "PRIVATE", "PUBLIC"] | None = None
    constant: str | None = None
    confirm_finished: bool = False
    confirm_joke: bool = False
    confirm_official: bool = False
    confirm_jacket: bool = False
    confirm_title: bool = False
    confirm_bpm: bool = False
    confirm_tags: bool = False
    confirm_notice: bool = False
    notice: str | None = None
    force: bool = False
    confirmed: bool = Field(default=False, alias="_")
    reason: str | None = None
    explanation: str | None = None


def level_description(details: ChartDetails, loc: Loc) -> str | None:
    """Append a chart's custom tags and credited collaborators to its description.

    Custom tags never show as level tags.

    Args:
        details: The chart.
        loc: Player locale.

    Returns:
        str | None: The description, None when there is nothing to show.
    """
    lines: list[str] = []
    if details.custom_tags:
        lines.append(f"{loc.custom_tags}: {', '.join(details.custom_tags)}")
    if details.credited:
        names = ", ".join(account_label(account) for account in details.credited)
        lines.append(loc.social.collaborators(names))
    parts = [details.description] if details.description else []
    if lines:
        parts.append("\n".join(lines))
    return "\n\n".join(parts) or None


def notifications_form(
    details: ChartDetails, settings: ChartNotificationSettings, loc: Loc
) -> ServerForm:
    """Build the per-chart notification toggles, filled in from the saved settings.

    Args:
        details: The chart with the viewer's permissions.
        settings: Which notifications the viewer gets about the chart.
        loc: Player locale.

    Returns:
        ServerForm: The form; only the owner and collaborators get more than replies.
    """
    viewer = details.viewer
    member = viewer.is_owner or bool(viewer.chart_permissions)
    return ServerForm(
        type="notifications",
        title="#NOTIFICATION",
        icon="bell",
        description=loc.social.chart_notifications_desc,
        requireConfirmation=False,
        options=[
            toggle_option(
                template,
                loc.social.chart_notification(template),
                settings.notifications.get(template, True),
            )
            for template in (CHART_TEMPLATES if member else VIEWER_TEMPLATES)
        ],
    )


async def served_promotion(
    context: AppContext, state: RequestState, request: Request
) -> ServedPromotion | None:
    """Ask the backend for a promotion, treating any failure as none.

    Args:
        context: App context.
        state: Player configuration.
        request: Current request, for the player's address.

    Returns:
        ServedPromotion | None: The promotion.
    """
    address = client_ip(request, context.config.server.trusted_proxies)
    try:
        served = await context.backend.serve_promotion(state.session, address)
    except (BackendError, aiohttp.ClientError, TimeoutError):
        return None
    return served.promotion


def promoted_item(
    kit: LevelKit, promotion: ServedPromotion, prefix: str, state: RequestState
) -> LevelItem:
    """Build a promoted level named so that opening it reports the click.

    Args:
        kit: Level resources.
        promotion: The promotion.
        prefix: Chart prefix.
        state: Player configuration.

    Returns:
        LevelItem: The level.
    """
    item = uwu_levels([kit.level(promotion.chart)], state)[0]
    return item.model_copy(update={"name": f"{prefix}{promotion.chart.id}-{promotion.view_code}"})


def search_options(
    state: RequestState, constants: Constants, tags: list[OfficialTag]
) -> list[ServerOption]:
    """Build the advanced level search options.

    Args:
        state: Player configuration.
        constants: Tunables.
        tags: Official tags offered to include or exclude.

    Returns:
        list[ServerOption]: The options.
    """
    loc = state.loc
    search = loc.search
    limits = constants.search
    options: list[ServerOption] = [
        text_option("keywords", "#KEYWORDS", "", search.ENTER_TEXT, limits.keywords_limit),
        multi_option(
            "rated",
            loc.rated_charts,
            rated_values(loc),
            rated_names(state.rated),
            description=state.owo(search.RATED_CHARTS_DESC),
        ),
        slider_option(
            "min_rating",
            search.MIN_RATING,
            limits.min_rating,
            limits.min_rating,
            limits.max_rating,
        ),
        slider_option(
            "max_rating",
            search.MAX_RATING,
            limits.max_rating,
            limits.min_rating,
            limits.max_rating,
        ),
        text_option(
            "title_includes",
            search.TITLE_CONTAINS,
            "",
            search.ENTER_TEXT,
            limits.title_limit,
        ),
        text_option(
            "author_includes",
            search.CHARTER_CONTAINS,
            "",
            search.ENTER_TEXT,
            limits.author_limit,
        ),
        text_option(
            "description_includes",
            search.DESCRIPTION_CONTAINS,
            "",
            search.ENTER_TEXT,
            limits.description_limit,
        ),
        text_option(
            "artists_includes",
            search.ARTISTS_CONTAINS,
            "",
            search.ENTER_TEXT,
            limits.artists_limit,
        ),
    ]
    if state.session:
        options.append(toggle_option("liked_by", search.ONLY_LEVELS_I_LIKED, False))
        options.append(toggle_option("commented_on", search.ONLY_LEVELS_I_COMMENTED_ON, False))
        options.append(toggle_option("following", search.ONLY_FOLLOWING, False))
    options += [
        slider_option("min_likes", search.MIN_LIKES, 0, 0, limits.max_count),
        slider_option("max_likes", search.MAX_LIKES, limits.max_count, 0, limits.max_count),
        slider_option("min_comments", search.MIN_COMMENTS, 0, 0, limits.max_count),
        slider_option("max_comments", search.MAX_COMMENTS, limits.max_count, 0, limits.max_count),
        *tag_options(loc, tags),
        select_option(
            "sort_by",
            search.SORT_BY,
            "published_at",
            [
                ("published_at", search.DATE_PUBLISHED),
                ("created_at", search.DATE_CREATED),
                ("random", "#RANDOM"),
                ("rating", search.RATING),
                ("likes", search.LIKES),
                ("comments", search.COMMENTS),
                ("decaying_likes", search.DECAYING_LIKES),
                ("abc", search.TITLE_A_Z),
            ],
            description=state.owo(search.SORT_BY_DESCRIPTION),
        ),
        select_option(
            "sort_order",
            search.SORT_ORDER,
            "desc",
            [("desc", search.DESCENDING), ("asc", search.ASCENDING)],
        ),
    ]
    return options


async def followed_charts(
    context: AppContext, state: RequestState, tier_filter: str | None
) -> list[Chart]:
    """Read the newest charts by accounts the player follows.

    Args:
        context: App context.
        state: Player configuration.
        tier_filter: Rated Charts filter.

    Returns:
        list[Chart]: The charts, none when logged out or the backend fails, so the page still loads.
    """
    if not state.session:
        return []
    try:
        page = await context.backend.list_charts(
            state.session,
            {"following": True, "sort_by": "published_at", "chart_tiers": tier_filter},
        )
    except (BackendError, aiohttp.ClientError, TimeoutError):
        return []
    return page.items


@router.get("/sonolus/levels/info")
async def levels_info(context: Context, state: State, request: Request) -> Response:
    """Return the level home page with promoted, staff pick, followed, newest, random and popular levels.

    Args:
        context: App context.
        state: Player configuration.
        request: Current request.

    Returns:
        Response: The level info.
    """
    loc = state.loc
    session = state.session
    client = context.backend
    tier_filter = tiers_query(state.rated)
    # one chart of the other kind for some variety: a rated one while unrated ones show
    rated_pick = 0 in state.rated
    charts, (following, promotion, tags) = await asyncio.gather(
        asyncio.gather(
            backend(client.random_charts(session, tier_filter), Site.DETAIL, loc),
            backend(
                client.list_charts(
                    session, {"sort_by": "published_at", "chart_tiers": tier_filter}
                ),
                Site.DETAIL,
                loc,
            ),
            backend(
                client.random_charts(session, tiers_query(RATED if rated_pick else frozenset({0}))),
                Site.DETAIL,
                loc,
            ),
            backend(
                client.list_charts(
                    session, {"sort_by": "decaying_likes", "chart_tiers": tier_filter}
                ),
                Site.DETAIL,
                loc,
            ),
        ),
        asyncio.gather(
            followed_charts(context, state, tier_filter),
            served_promotion(context, state, request),
            known_tags(context),
        ),
    )
    random_charts, newest, picks, popular = charts
    kit = await level_kit(context, state)
    size = context.constants.lists.level_section_size
    prefix = context.config.sonolus.chart_prefix
    sections: list[LevelSection] = []
    if promotion is not None:
        sections.append(
            LevelSection(
                title=loc.promoted,
                icon="trophy",
                itemType="level",
                items=[promoted_item(kit, promotion, prefix, state)],
            )
        )
    advanced = ServerForm(
        type="advanced",
        title=loc.search.ADVANCED_SEARCH,
        requireConfirmation=False,
        options=search_options(state, context.constants, tags),
    )
    sections.append(
        LevelSection(
            title=loc.random_rated_chart if rated_pick else loc.random_unrated_chart,
            icon="trophy",
            description=state.owo(loc.staff_pick_desc if rated_pick else loc.random_unrated_desc),
            itemType="level",
            items=uwu_levels([kit.level(picks[0])] if picks else [], state),
        )
    )
    if following:
        sections.append(
            LevelSection(
                title="#FOLLOWING",
                icon="star",
                description=state.owo(loc.social.following_desc),
                itemType="level",
                items=uwu_levels([kit.level(chart) for chart in following[:size]], state),
                search=advanced,
                searchValues="type=advanced&following=1",
            )
        )
    sections += [
        LevelSection(
            title="#NEWEST",
            icon="level",
            itemType="level",
            items=uwu_levels([kit.level(chart) for chart in newest.items[:size]], state),
        ),
        LevelSection(
            title="#RANDOM",
            icon="level",
            itemType="level",
            items=uwu_levels([kit.level(chart) for chart in random_charts[:size]], state),
        ),
        LevelSection(
            title="#POPULAR",
            icon="level",
            itemType="level",
            items=uwu_levels([kit.level(chart) for chart in popular.items[:size]], state),
        ),
    ]
    return respond(
        ServerItemInfo(
            creates=[
                ServerForm(
                    type="level",
                    title="#UPLOAD",
                    icon="level",
                    description=loc.use_website_to_upload(context.constants.website_url),
                    requireConfirmation=True,
                    options=[],
                )
            ],
            searches=[advanced],
            sections=sections,
            banner=await context.banner.get(),
        )
    )


@router.get("/sonolus/levels/list")
async def levels_list(
    context: Context,
    state: State,
    request: Request,
    type: Literal["quick", "advanced"] = "quick",
    page: Annotated[int, Query(ge=0)] = 0,
    rated: str | None = None,
    min_rating: int | None = None,
    max_rating: int | None = None,
    tags_include: str | None = None,
    tags_exclude: str | None = None,
    min_likes: int | None = None,
    max_likes: int | None = None,
    min_comments: int | None = None,
    max_comments: int | None = None,
    liked_by: bool = False,
    commented_on: bool = False,
    following: bool = False,
    title_includes: str | None = None,
    description_includes: str | None = None,
    author_includes: str | None = None,
    artists_includes: str | None = None,
    sort_by: SortBy = "published_at",
    sort_order: Literal["desc", "asc"] = "desc",
    level_status: Literal["PUBLIC"] = "PUBLIC",
    keywords: str | None = None,
) -> Response:
    """Search public levels, with a promoted level first on the first page.

    Args:
        context: App context.
        state: Player configuration.
        request: Current request.
        type: ``quick`` keyword search or ``advanced`` search.
        page: Zero-based page.
        rated: Checked Rated Charts tiers, comma-separated; the configured ones when left out.
        min_rating: Lowest rating.
        max_rating: Highest rating.
        tags_include: Comma-separated official tags levels must have.
        tags_exclude: Comma-separated official tags levels must not have.
        min_likes: Fewest likes.
        max_likes: Most likes.
        min_comments: Fewest comments.
        max_comments: Most comments.
        liked_by: Only levels the player liked, ignored without a session.
        commented_on: Only levels the player commented on, ignored without a session.
        following: Only levels by accounts the player follows, ignored without a session.
        title_includes: Title substring.
        description_includes: Description substring.
        author_includes: Author substring.
        artists_includes: Artists substring.
        sort_by: Sort key.
        sort_order: Sort direction.
        level_status: Always PUBLIC.
        keywords: Substring of any text field.

    Returns:
        Response: The page of levels.
    """
    loc = state.loc
    check_page(page, context.constants.lists.max_page)
    tiers = parse_rated(rated) if type == "advanced" else None
    tier_filter = tiers_query(state.rated if tiers is None else tiers)
    query: list[tuple[str, QueryValue]] = []
    if type == "quick":
        query += [("page", page), ("sort_by", "published_at")]
        if keywords:
            query.append(("meta_includes", keywords))
        if tier_filter is not None:
            query.append(("chart_tiers", tier_filter))
    else:
        tags = (
            await backend(context.backend.official_tags(), Site.DETAIL, loc)
            if tags_include or tags_exclude
            else []
        )
        values: dict[str, QueryValue | None] = {
            "page": 0 if sort_by == "random" else page,
            "chart_tiers": tier_filter,
            "min_rating": min_rating,
            "max_rating": max_rating,
            "status": level_status,
            "min_likes": min_likes,
            "max_likes": max_likes,
            "min_comments": min_comments,
            "max_comments": max_comments,
            "liked_by": True if liked_by and state.session else None,
            "commented_on": True if commented_on and state.session else None,
            "following": True if following and state.session else None,
            "title_includes": title_includes,
            "description_includes": description_includes,
            "author_includes": author_includes,
            "artists_includes": artists_includes,
            "sort_by": sort_by,
            "sort_order": sort_order,
            "meta_includes": keywords,
            "tag_query": tag_query(tag_names(tags_include, tags), tag_names(tags_exclude, tags)),
        }
        query += [(key, value) for key, value in values.items() if value is not None]
    search = backend(context.backend.list_charts(state.session, query), Site.DETAIL, loc)
    if page == 0:
        result, promotion = await asyncio.gather(search, served_promotion(context, state, request))
    else:
        result, promotion = await search, None
    page_count = result.page_count
    full_page = len(result.items) == context.constants.lists.backend_page_size
    if sort_by == "random" and page_count != 0 and full_page:
        page_count = page + 2
    if page > page_count:
        raise invalid_page(loc, page, page_count)
    kit = await level_kit(context, state)
    items = uwu_levels([kit.level(chart) for chart in result.items], state)
    if promotion is not None:
        promoted = promoted_item(kit, promotion, context.config.sonolus.chart_prefix, state)
        promoted = promoted.model_copy(update={"tags": [Tag(title=loc.promoted), *promoted.tags]})
        items = [promoted, *items]
    return respond(ServerItemList[LevelItem](pageCount=page_count, items=items))


@router.post("/sonolus/levels/create")
async def levels_create(context: Context, state: State) -> Response:
    """Reject in-game uploads, pointing players to the website.

    Args:
        context: App context.
        state: Player configuration.

    Returns:
        Response: Never returns; always a 400 error.
    """
    raise SonolusError(400, state.loc.use_website_to_upload(context.constants.website_url))


def spotlight_actions(
    details: ChartDetails, state: RequestState, spotlight: ChartSpotlight | None
) -> list[ServerForm]:
    """Build the Spotlight nomination and forcing actions staff may use on a level.

    Args:
        details: The chart with the viewer's permissions.
        state: Player configuration.
        spotlight: The chart's nominations, None when the viewer can't nominate.

    Returns:
        list[ServerForm]: The actions.
    """
    loc = state.loc
    viewer = details.viewer
    if details.deleted_at is not None:
        return []
    lit = details.chart_tier >= SPOTLIGHT_TIER
    actions: list[ServerForm] = []
    # nobody nominates their own chart, and only public ones can become Spotlight Charts
    if spotlight is not None and not spotlight.own and (lit or details.status == "PUBLIC"):
        count = len(spotlight.removal_nominations if lit else spotlight.nominations)
        mine = spotlight.removal_nominated if lit else spotlight.nominated
        kind = "spotlight_removal" if lit else "spotlight"
        titles = {
            "spotlight_nominate": loc.spotlight_nominate,
            "spotlight_withdraw": loc.spotlight_withdraw,
            "spotlight_removal_nominate": loc.spotlight_removal_nominate,
            "spotlight_removal_withdraw": loc.spotlight_removal_withdraw,
        }
        action = f"{kind}_{'withdraw' if mine else 'nominate'}"
        actions.append(
            ServerForm(
                type=action,
                title=titles[action](count, spotlight.needed),
                icon="minus" if mine else "award",
                requireConfirmation=True,
                options=[],
            )
        )
    if viewer.staff("chart.force_spotlight"):
        actions.append(
            ServerForm(
                type="spotlight_force_revoke" if lit else "spotlight_force",
                title=loc.spotlight_force_revoke if lit else loc.spotlight_force,
                icon="delete" if lit else "award",
                requireConfirmation=True,
                options=[],
            )
        )
    return actions


def level_actions(
    details: ChartDetails,
    state: RequestState,
    constants: Constants,
    reasons: list[str] | None = None,
    spotlight: ChartSpotlight | None = None,
    notifications: ChartNotificationSettings | None = None,
) -> list[ServerForm]:
    """Build the actions the viewer may use on a level.

    Args:
        details: The chart with the viewer's permissions.
        state: Player configuration.
        constants: Tunables.
        reasons: Chart report reasons, None to leave the report action out.
        spotlight: The chart's Spotlight nominations, None when the viewer can't nominate.
        notifications: The viewer's notification settings for the chart, None to leave the
            Notifications action out.

    Returns:
        list[ServerForm]: The actions.
    """
    loc = state.loc
    viewer = details.viewer
    actions: list[ServerForm] = []
    if state.session:
        if details.liked:
            actions.append(
                ServerForm(
                    type="unlike",
                    title=loc.unlike(details.like_count),
                    icon="heart",
                    requireConfirmation=False,
                    options=[],
                )
            )
        else:
            actions.append(
                ServerForm(
                    type="like",
                    title=loc.like(details.like_count),
                    icon="heartHollow",
                    requireConfirmation=False,
                    options=[],
                )
            )
    staff_visibility = viewer.staff("chart.visibility")
    manages = viewer.manages_visibility
    if (
        viewer.is_owner
        or manages
        or staff_visibility
        or viewer.staff("chart.delete")
        or viewer.staff("chart.restore")
    ):
        if details.deleted_at is not None:
            if viewer.staff("chart.restore"):
                actions.append(
                    ServerForm(
                        type="undelete",
                        title=loc.undelete,
                        icon="restore",
                        requireConfirmation=True,
                        options=[],
                    )
                )
        elif viewer.is_owner or viewer.staff("chart.delete"):
            actions.append(
                ServerForm(
                    type="delete",
                    title="#DELETE",
                    icon="delete",
                    requireConfirmation=True,
                    options=[],
                )
            )
        titles = {
            "PUBLIC": "#PUBLIC",
            "PRIVATE": "#PRIVATE",
            "UNLISTED": loc.search.VISIBILITY_UNLISTED,
        }
        current = details.status
        if manages or staff_visibility:
            if manages:
                statuses = ["PRIVATE", "UNLISTED"]
                default = current if current in statuses else "PRIVATE"
            else:
                statuses = ["PUBLIC", "PRIVATE", "UNLISTED"]
                default = current
            options: list[ServerOption] = [
                select_option(
                    "visibility",
                    loc.search.VISIBILITY,
                    default,
                    [(status, titles[status]) for status in statuses],
                    required=True,
                )
            ]
            if "PUBLIC" in statuses and current != "PUBLIC" and details.files.preview is None:
                options.append(toggle_option("force", loc.make_public_force, False))
            if staff_visibility and not manages:
                options.append(
                    text_area_option(
                        "notice",
                        loc.notice_option,
                        loc.notice_option_placeholder,
                        constants.moderation.notice_limit,
                        False,
                        default=details.notice or "",
                        description=loc.notice_option_desc,
                    )
                )
            actions.append(
                ServerForm(
                    type="visibility",
                    title=loc.search.VISIBILITY,
                    icon=VISIBILITY_ICONS[current],
                    requireConfirmation=True,
                    options=options,
                )
            )
        if manages and current != "PUBLIC":
            actions.append(
                ServerForm(
                    type="make_public",
                    title=loc.make_public,
                    icon="globe",
                    description=loc.make_public_confirm_desc,
                    requireConfirmation=True,
                    options=[
                        toggle_option(
                            "confirm_finished",
                            loc.make_public_confirm_finished,
                            False,
                            description=loc.make_public_confirm_desc,
                            required=True,
                        ),
                        toggle_option(
                            "confirm_joke",
                            loc.make_public_confirm_joke,
                            False,
                            description=loc.make_public_confirm_desc,
                            required=True,
                        ),
                        toggle_option(
                            "confirm_official",
                            loc.make_public_confirm_official,
                            False,
                            description=loc.make_public_confirm_desc,
                            required=True,
                        ),
                        toggle_option(
                            "confirm_jacket",
                            loc.make_public_confirm_jacket,
                            False,
                            description=loc.make_public_confirm_desc,
                            required=True,
                        ),
                        toggle_option(
                            "confirm_title",
                            loc.make_public_confirm_title,
                            False,
                            description=loc.make_public_confirm_desc,
                            required=True,
                        ),
                        toggle_option(
                            "confirm_bpm",
                            loc.make_public_confirm_bpm,
                            False,
                            description=loc.make_public_confirm_bpm_desc,
                            required=True,
                        ),
                        toggle_option(
                            "confirm_tags",
                            loc.make_public_confirm_tags,
                            False,
                            description=loc.make_public_confirm_desc,
                            required=True,
                        ),
                        *(
                            [
                                toggle_option(
                                    "confirm_notice",
                                    loc.make_public_confirm_notice,
                                    False,
                                    description=notice_block(details.notice),
                                    required=True,
                                )
                            ]
                            if details.notice
                            else []
                        ),
                    ],
                )
            )
    if viewer.staff("chart.metadata"):
        rating = rating_text(details.rating)
        actions.append(
            ServerForm(
                type="rerate",
                title=loc.rerate,
                icon="plus",
                requireConfirmation=True,
                options=[
                    text_option(
                        "constant",
                        "#RATING",
                        "",
                        rating,
                        constants.moderation.rerate_limit,
                        description=loc.rerate_desc,
                        required=True,
                        shortcuts=[rating],
                    )
                ],
            )
        )
    actions += spotlight_actions(details, state, spotlight)
    # a Spotlight Chart only leaves Spotlight through removal nominations or forcing it out
    if viewer.staff("chart.tier") and details.chart_tier < SPOTLIGHT_TIER:
        confirm = toggle_option(
            "_", "#CONFIRM", False, description=loc.staff_pick_confirm, required=True
        )
        if details.chart_tier >= 1:
            actions.append(
                ServerForm(
                    type="staff_pick_delete",
                    title=loc.staff_pick_remove,
                    icon="delete",
                    requireConfirmation=True,
                    options=[confirm],
                )
            )
        else:
            actions.append(
                ServerForm(
                    type="staff_pick_add",
                    title=loc.staff_pick_add,
                    icon="trophy",
                    requireConfirmation=True,
                    options=[confirm],
                )
            )
    if notifications is not None:
        actions.append(notifications_form(details, notifications, loc))
    if (
        state.session
        and reasons
        and details.deleted_at is None
        and not viewer.is_owner
        and not viewer.chart_permissions
    ):
        actions.append(
            report_form(
                loc,
                constants.moderation.report_limit,
                reason_values(loc, "chart", reasons),
            )
        )
    return actions


async def _click(context: AppContext, session: str | None, chart_id: str, view_code: str) -> None:
    """Report a promotion click, ignoring failures.

    Args:
        context: App context.
        session: Player session.
        chart_id: Promoted chart id.
        view_code: View code from the level name.
    """
    try:
        await context.backend.click_promotion(session, chart_id, view_code)
    except (BackendError, aiohttp.ClientError, TimeoutError):
        return


@item_router.get("/sonolus/levels/{item_name}")
async def level_details(item_name: str, context: Context, state: State) -> Response:
    """Return a level with its actions and leaderboards, counting promotion clicks.

    Args:
        item_name: Level name, optionally with a promotion view code.
        context: App context.
        state: Player configuration.

    Returns:
        Response: The level details.
    """
    loc = state.loc
    prefix = context.config.sonolus.chart_prefix
    promoted = promoted_name(item_name, prefix)
    if promoted is not None:
        details, _ = await asyncio.gather(
            backend(
                context.backend.chart(state.session, promoted.chart_id),
                Site.DETAIL,
                loc,
            ),
            _click(context, state.session, promoted.chart_id, promoted.view_code),
        )
    else:
        chart = require_chart_id(item_name, prefix, Site.DETAIL, loc)
        details = await backend(context.backend.chart(state.session, chart), Site.DETAIL, loc)
    kit = await level_kit(context, state)
    reasons = await report_reasons(context) if state.session else None
    spotlight, notifications = (
        await asyncio.gather(
            _spotlight(context, state.session, details),
            _notification_settings(context, state.session, details.id),
        )
        if state.session
        else (None, None)
    )
    item = uwu_levels([kit.level(details, context="level")], state)[0]
    leaderboards = [
        ServerItemLeaderboard(name=name, title=state.owo(getattr(loc.leaderboards, key)))
        for name, key in LEADERBOARD_TYPES
    ]
    return respond(
        ServerItemDetails[LevelItem](
            item=item,
            description=level_description(details, loc),
            actions=level_actions(
                details,
                state,
                context.constants,
                reasons.chart if reasons else None,
                spotlight,
                notifications,
            ),
            hasCommunity=True,
            leaderboards=leaderboards,
            sections=[],
        )
    )


async def _spotlight(
    context: AppContext, session: str, details: ChartDetails
) -> ChartSpotlight | None:
    """Read a chart's Spotlight nominations, None when they can't be read or nominated.

    The level still opens without them, just without the Spotlight actions.

    Args:
        context: App context.
        session: Player session.
        details: The chart with the viewer's permissions.

    Returns:
        ChartSpotlight | None: The nominations.
    """
    if not details.viewer.staff("chart.tier"):
        return None
    try:
        return await context.backend.chart_spotlight(session, details.id)
    except (BackendError, aiohttp.ClientError, TimeoutError):
        return None


async def _notification_settings(
    context: AppContext, session: str, chart_id: str
) -> ChartNotificationSettings | None:
    """Read which notifications the player gets about a chart, None when they can't be read.

    The level still opens without them, just without the Notifications action.

    Args:
        context: App context.
        session: Player session.
        chart_id: Chart id.

    Returns:
        ChartNotificationSettings | None: The settings.
    """
    try:
        return await context.backend.chart_notifications(session, chart_id)
    except (BackendError, aiohttp.ClientError, TimeoutError):
        return None


def valid_constant(value: str | None, constants: Constants) -> bool:
    """Check a rerate value: a number strictly inside the bounds with few decimals.

    Args:
        value: Submitted text.
        constants: Tunables.

    Returns:
        bool: Whether the value is accepted.
    """
    limits = constants.moderation
    if not isinstance(value, str):
        return False
    try:
        number = decimal.Decimal(value)
        if not (-limits.rerate_bound <= number <= limits.rerate_bound):
            return False
    except (decimal.InvalidOperation, ValueError):
        return False
    exponent = number.normalize().as_tuple().exponent
    return isinstance(exponent, int) and -exponent <= limits.rerate_max_decimals


async def _change_visibility(
    context: AppContext,
    state: RequestState,
    session: str,
    item_name: str,
    target: str | None,
    confirmed: bool,
    force: bool,
    notice: str | None = None,
    confirm_notice: bool = False,
) -> None:
    """Change a level's visibility.

    Args:
        context: App context.
        state: Player configuration.
        session: Player session.
        item_name: Level name.
        target: New visibility.
        confirmed: Whether every make public confirmation was given.
        force: Staff make it public without a preview.
        notice: Moderator notice from the staff form, blank to clear it, None to keep it.
        confirm_notice: Whether the owner confirmed reviewing the moderator notice.
    """
    loc = state.loc
    chart = require_chart_id(item_name, context.config.sonolus.chart_prefix, Site.VISIBILITY, loc)
    if target is None:
        raise SonolusError(422, loc.not_mod_or_owner)
    needs_confirmation = target == "PUBLIC" and not confirmed
    details = await backend(
        context.backend.chart(session, chart, preview=True),
        Site.DETAIL if needs_confirmation else Site.VISIBILITY,
        loc,
    )
    if (
        target == "PUBLIC"
        and notice is not None
        and notice.strip()
        and notice.strip() != (details.notice or "").strip()
    ):
        raise SonolusError(400, loc.notice_not_public)
    if needs_confirmation and details.viewer.manages_visibility:
        raise SonolusError(400, loc.make_public_confirm_required)
    if (
        target == "PUBLIC"
        and details.viewer.manages_visibility
        and details.notice
        and not confirm_notice
    ):
        raise SonolusError(400, loc.make_public_confirm_required)
    if target == "PUBLIC" and details.status != "PUBLIC" and details.difficulty is None:
        raise SonolusError(409, loc.make_public_difficulty_required)
    if (
        target == "PUBLIC"
        and details.status != "PUBLIC"
        and details.files.preview is None
        and not force
    ):
        raise SonolusError(409, loc.make_public_preview_required)
    sent_notice = (
        notice.strip()
        if notice is not None and target != "PUBLIC" and details.viewer.staff("chart.visibility")
        else None
    )
    await backend(
        context.backend.set_visibility(session, chart, target, force, sent_notice),
        Site.VISIBILITY,
        loc,
    )


@item_router.post("/sonolus/levels/{item_name}/submit")
async def level_submit(
    item_name: str, context: Context, state: State, body: ServerSubmitItemActionRequest
) -> Response:
    """Run a level action such as like, visibility, rerate, Spotlight, notifications or report.

    Args:
        item_name: Level name.
        context: App context.
        state: Player configuration.
        body: Submitted form values.

    Returns:
        Response: What the client should refresh.
    """
    loc = state.loc
    session = require_session(state)
    form = parse_form(LevelAction, body.values, frozenset({"notice"}))
    prefix = context.config.sonolus.chart_prefix
    client = context.backend
    match form.type:
        case "like" | "unlike":
            chart = require_chart_id(item_name, prefix, Site.LIKE, loc)
            await backend(client.set_like(session, chart, form.type == "like"), Site.LIKE, loc)
            return respond(ServerSubmitItemActionResponse(key="", hashes=[], shouldUpdateItem=True))
        case "delete":
            chart = require_chart_id(item_name, prefix, Site.CHART_DELETE, loc)
            await backend(client.delete_chart(session, chart), Site.CHART_DELETE, loc)
            return respond(ServerSubmitItemActionResponse(key="", hashes=[], shouldRemoveItem=True))
        case "undelete":
            chart = require_chart_id(item_name, prefix, Site.CHART_RESTORE, loc)
            await backend(client.restore_chart(session, chart), Site.CHART_RESTORE, loc)
            return respond(ServerSubmitItemActionResponse(key="", hashes=[], shouldUpdateItem=True))
        case "visibility" | "make_public":
            confirmed = all(
                (
                    form.confirm_finished,
                    form.confirm_joke,
                    form.confirm_official,
                    form.confirm_jacket,
                    form.confirm_title,
                    form.confirm_bpm,
                    form.confirm_tags,
                )
            )
            target = form.visibility if form.type == "visibility" else "PUBLIC"
            await _change_visibility(
                context,
                state,
                session,
                item_name,
                target,
                confirmed,
                form.force,
                form.notice,
                form.confirm_notice,
            )
            return respond(ServerSubmitItemActionResponse(key="", hashes=[], shouldUpdateItem=True))
        case "rerate":
            if not valid_constant(form.constant, context.constants):
                raise SonolusError(400, loc.invalid_constant)
            assert form.constant is not None
            chart = require_chart_id(item_name, prefix, Site.RERATE, loc)
            rating = float(
                decimal.Decimal(form.constant).quantize(
                    decimal.Decimal("0.0001"), rounding=decimal.ROUND_HALF_UP
                )
            )
            await backend(client.set_rating(session, chart, rating), Site.RERATE, loc)
            return respond(ServerSubmitItemActionResponse(key="", hashes=[], shouldUpdateItem=True))
        case "staff_pick_add" | "staff_pick_delete":
            if not form.confirmed:
                raise SonolusError(400, loc.staff_pick_confirm)
            chart = require_chart_id(item_name, prefix, Site.STAFF_PICK, loc)
            await backend(
                client.set_chart_tier(session, chart, 1 if form.type == "staff_pick_add" else 0),
                Site.STAFF_PICK,
                loc,
            )
            return respond(ServerSubmitItemActionResponse(key="", hashes=[], shouldUpdateItem=True))
        case (
            "spotlight_nominate"
            | "spotlight_withdraw"
            | "spotlight_removal_nominate"
            | "spotlight_removal_withdraw"
        ):
            chart = require_chart_id(item_name, prefix, Site.SPOTLIGHT, loc)
            await backend(
                client.set_spotlight_nomination(
                    session,
                    chart,
                    removal=form.type.startswith("spotlight_removal"),
                    nominate=form.type.endswith("_nominate"),
                ),
                Site.SPOTLIGHT,
                loc,
            )
            return respond(ServerSubmitItemActionResponse(key="", hashes=[], shouldUpdateItem=True))
        case "spotlight_force" | "spotlight_force_revoke":
            # forcing it out leaves a staff pick, like enough removal nominations do
            chart = require_chart_id(item_name, prefix, Site.SPOTLIGHT, loc)
            tier = SPOTLIGHT_TIER if form.type == "spotlight_force" else STAFF_PICK_TIER
            await backend(client.set_chart_tier(session, chart, tier), Site.SPOTLIGHT, loc)
            return respond(ServerSubmitItemActionResponse(key="", hashes=[], shouldUpdateItem=True))
        case "notifications":
            chart = require_chart_id(item_name, prefix, Site.SOCIAL, loc)
            values = parse_values(body.values)
            await backend(
                client.set_chart_notifications(
                    session,
                    chart,
                    {
                        template: values[template] == "1"
                        for template in CHART_TEMPLATES
                        if template in values
                    },
                ),
                Site.SOCIAL,
                loc,
            )
            return respond(ServerSubmitItemActionResponse(key="", hashes=[], shouldUpdateItem=True))
        case "report":
            chart = require_chart_id(item_name, prefix, Site.REPORT, loc)
            await backend(
                client.report_chart(session, chart, form.reason, form.explanation),
                Site.REPORT,
                loc,
            )
            return respond(ServerSubmitItemActionResponse(key="", hashes=[]))
    raise SonolusError(404, loc.not_found)
