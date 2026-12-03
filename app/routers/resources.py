import logging
from typing import Annotated, Any, Literal

import aiohttp
from fastapi import APIRouter, Query, Response

from app.backend.client import BackendError
from app.backend.error_text import Site
from app.context import AppContext
from app.errors import SonolusError
from app.items import uwu_items
from app.resources import community_item, servable
from app.routers.common import (
    BackgroundSection,
    EffectSection,
    EngineSection,
    ParticleSection,
    SkinSection,
    OUT_OF_RANGE,
    ReportAction,
    backend,
    parse_form,
    reason_values,
    report_form,
    report_reasons,
    require_session,
    respond,
    text_option,
)
from app.sonolus_core import (
    BackgroundItem,
    EffectItem,
    EngineItem,
    ParticleItem,
    ServerForm,
    ServerItemDetails,
    ServerItemInfo,
    ServerItemList,
    ServerSubmitItemActionRequest,
    ServerSubmitItemActionResponse,
    SkinItem,
    SonolusModel,
)
from app.state import Context, RequestState, State

logger = logging.getLogger("uc.sonoserver")

router = APIRouter()
item_router = APIRouter()

# accounts upload these, they get a section of their own under ours
COMMUNITY_KINDS = {"skins": "skin", "particles": "particle", "effects": "effect"}
COMMUNITY = "community"

ItemType = Literal[
    "posts",
    "playlists",
    "levels",
    "skins",
    "backgrounds",
    "effects",
    "particles",
    "engines",
    "replays",
    "rooms",
    "users",
]
ResourceItem = BackgroundItem | EffectItem | EngineItem | ParticleItem | SkinItem

ITEM_CLASSES: dict[str, type[SonolusModel]] = {
    "backgrounds": BackgroundItem,
    "effects": EffectItem,
    "engines": EngineItem,
    "particles": ParticleItem,
    "skins": SkinItem,
}
SECTIONS: dict[str, Any] = {
    "backgrounds": BackgroundSection,
    "effects": EffectSection,
    "engines": EngineSection,
    "particles": ParticleSection,
    "skins": SkinSection,
}


async def resource_items(
    context: AppContext, state: RequestState, item_type: str, for_engine: bool
) -> list[Any] | None:
    """Return the compiled items of a resource type.

    Args:
        context: App context.
        state: Player configuration.
        item_type: Plural item type.
        for_engine: Keep only skins meant for the configured engine.

    Returns:
        list[Any] | None: The items, None for types this server doesn't list.
    """
    resources = context.resources
    match item_type:
        case "engines":
            return [
                engine.item
                for engine in await resources.engines(
                    state.localization, state.fallback_localization
                )
            ]
        case "skins":
            compatible_names = set()
            if for_engine:
                engines = await resources.engines(state.localization, state.fallback_localization)
                if engines:
                    compatible_names = {engines[0].item.name, *engines[0].aliases}
            return [
                skin.item
                for skin in await resources.skins()
                if not compatible_names
                or not skin.engines
                or not compatible_names.isdisjoint(skin.engines)
            ]
        case "backgrounds":
            return list(
                await resources.backgrounds(state.localization, state.fallback_localization)
            )
        case "effects":
            return list(await resources.effects())
        case "particles":
            return [particle.item for particle in await resources.particles()]
    return None


def community_search(context: AppContext, state: RequestState) -> ServerForm:
    """Build the search through resources accounts uploaded.

    Args:
        context: App context.
        state: Player configuration.

    Returns:
        ServerForm: The search form.
    """
    loc = state.loc
    return ServerForm(
        type=COMMUNITY,
        title=loc.resources_community,
        requireConfirmation=False,
        options=[
            text_option(
                "keywords",
                "#KEYWORDS",
                "",
                loc.search.ENTER_TEXT,
                context.constants.search.keywords_limit,
            )
        ],
    )


async def community_page(
    context: AppContext, state: RequestState, item_type: str, page: int, keywords: str | None
) -> tuple[list[Any], int]:
    """Fetch a page of the resources accounts uploaded.

    Args:
        context: App context.
        state: Player configuration.
        item_type: skins, particles or effects.
        page: Zero-based page.
        keywords: Substring of the title, description or author.

    Returns:
        tuple[list[Any], int]: The items and the page count.
    """
    found = await context.backend.community_resources(COMMUNITY_KINDS[item_type], page, keywords)
    source = context.config.server.public_url
    items = [community_item(resource, source) for resource in found.items if servable(resource)]
    return items, found.page_count


async def community_details(
    context: AppContext, state: RequestState, item_type: str, item_name: str
) -> tuple[Any, list[ServerForm], str] | None:
    """Look up a resource an account uploaded, with the report action for other players.

    Args:
        context: App context.
        state: Player configuration.
        item_type: skins, particles or effects.
        item_name: Item name.

    Returns:
        tuple[Any, list[ServerForm]] | None: The item and its actions, None when there's no such
            upload.
    """
    try:
        resource = await context.backend.resource(
            state.session, COMMUNITY_KINDS[item_type], item_name
        )
    except BackendError as error:
        if error.status == 404:
            return None
        raise
    if resource.official or not servable(resource):
        return None
    actions: list[ServerForm] = []
    reasons = await report_reasons(context) if state.session else None
    if reasons and reasons.resource and not resource.is_own:
        loc = state.loc
        actions.append(
            report_form(
                loc,
                context.constants.moderation.report_limit,
                reason_values(loc, "resource", reasons.resource),
            )
        )
    return community_item(resource, context.config.server.public_url), actions, resource.description


@router.get("/sonolus/{item_type}/info")
async def resource_info(item_type: ItemType, context: Context, state: State) -> Response:
    """Return the home section of a resource type.

    Args:
        item_type: Plural item type.
        context: App context.
        state: Player configuration.

    Returns:
        Response: The item info.
    """
    loc = state.loc
    banner = await context.banner.get()
    items = await resource_items(context, state, item_type, for_engine=True)
    if items is None:
        raise SonolusError(404, loc.item_type_not_found(item_type))
    singular = item_type[:-1]
    size = context.constants.lists.resource_section_size
    sections = [
        SECTIONS[item_type](
            title="#" + singular.upper(),
            icon=singular,
            description=state.owo(loc.server_description or context.config.sonolus.description),
            itemType=singular,
            items=uwu_items(items[:size], state),
        )
    ]
    searches: list[ServerForm] | None = None
    if item_type in COMMUNITY_KINDS:
        search = community_search(context, state)
        searches = [search]
        try:
            community, _ = await community_page(context, state, item_type, 0, None)
        except (BackendError, aiohttp.ClientError, TimeoutError) as error:
            logger.warning("couldn't list the community %s: %s", item_type, error)
            community = []
        if community:
            sections.append(
                SECTIONS[item_type](
                    title=loc.resources_community,
                    icon=singular,
                    itemType=singular,
                    items=uwu_items(community[:size], state),
                    search=search,
                    searchValues=f"type={COMMUNITY}",
                )
            )
    return respond(ServerItemInfo(searches=searches, sections=sections, banner=banner))


@router.get("/sonolus/{item_type}/list")
async def resource_list(
    item_type: ItemType,
    context: Context,
    state: State,
    page: Annotated[int, Query(ge=0)] = 0,
    type: str | None = None,  # noqa: A002
    keywords: str | None = None,
) -> Response:
    """Return a page of a resource type, or of the ones accounts uploaded.

    Args:
        item_type: Plural item type.
        context: App context.
        state: Player configuration.
        page: Zero-based page.
        type: ``community`` for the resources accounts uploaded.
        keywords: Substring of their title, description or author.

    Returns:
        Response: The page of items.
    """
    loc = state.loc
    model = ServerItemList[ITEM_CLASSES.get(item_type, SonolusModel)]
    if type == COMMUNITY and item_type in COMMUNITY_KINDS:
        community, page_count = await backend(
            community_page(context, state, item_type, page, keywords), Site.BARE, loc
        )
        if page_count == 0:
            raise SonolusError(404, loc.items_not_found(item_type))
        if page >= page_count:
            raise SonolusError(404, OUT_OF_RANGE)
        return respond(model(pageCount=page_count, items=uwu_items(community, state)))
    items = await resource_items(context, state, item_type, for_engine=True)
    if items is None:
        raise SonolusError(404, loc.item_type_not_found(item_type))
    per_page = context.constants.lists.per_page(item_type)
    page_count = (len(items) + per_page - 1) // per_page
    if page_count == 0:
        raise SonolusError(404, loc.items_not_found(item_type))
    if page >= page_count:
        raise SonolusError(404, OUT_OF_RANGE)
    chunk = items[page * per_page : (page + 1) * per_page]
    return respond(model(pageCount=page_count, items=uwu_items(chunk, state)))


@item_router.get("/sonolus/{item_type}/{item_name}")
async def resource_details(
    item_type: ItemType, item_name: str, context: Context, state: State
) -> Response:
    """Return one resource item.

    Args:
        item_type: Plural item type.
        item_name: Item name or a previous name of an official resource.
        context: App context.
        state: Player configuration.

    Returns:
        Response: The item details.
    """
    loc = state.loc
    items = await resource_items(context, state, item_type, for_engine=False)
    if items is None:
        raise SonolusError(404, loc.item_not_found(item_type, item_name))

    official = await context.resources.official_resource(item_type.removesuffix("s"), item_name)
    name = official.name if official else item_name
    item = next((entry for entry in items if entry.name == name), None)
    actions: list[ServerForm] = []
    description = official.description if official else None
    if item is None and item_type == "backgrounds" and item_name == "configured":
        builtin = next(entry for entry in items if entry.name == "PLEASE-SELECT")
        item = builtin.model_copy(
            update={"name": item_name, "title": item_name.title(), "subtitle": item_name.title()}
        )
    if item is None and item_type in COMMUNITY_KINDS:
        found = await community_details(context, state, item_type, item_name)
        if found is not None:
            item, actions, description = found
    if item is None:
        raise SonolusError(
            404, loc.item_not_found(item_type.capitalize().removesuffix("s"), item_name)
        )
    if official and name != item_name:
        item = item.model_copy(update={"name": item_name})
    if description and "##LOCALIZE:" not in description:
        description = state.owo(description)
    model = ServerItemDetails[ITEM_CLASSES[item_type]]
    return respond(
        model(
            item=uwu_items([item], state)[0],
            description=description or None,
            actions=actions,
            hasCommunity=False,
            leaderboards=[],
            sections=[],
        )
    )


@item_router.post("/sonolus/{item_type}/{item_name}/submit")
async def resource_submit(
    item_type: ItemType,
    item_name: str,
    context: Context,
    state: State,
    body: ServerSubmitItemActionRequest,
) -> Response:
    """Report a community skin, particle or effect.

    Args:
        item_type: skins, particles or effects.
        item_name: Item name.
        context: App context.
        state: Player configuration.
        body: Submitted form values.

    Returns:
        Response: Empty action response.
    """
    loc = state.loc
    form = parse_form(ReportAction, body.values)
    if form.type != "report" or item_type not in COMMUNITY_KINDS:
        raise SonolusError(404, loc.not_found)
    session = require_session(state)
    await backend(
        context.backend.report_resource(
            session, COMMUNITY_KINDS[item_type], item_name, form.reason, form.explanation
        ),
        Site.REPORT,
        loc,
    )
    return respond(ServerSubmitItemActionResponse(key="", hashes=[]))
