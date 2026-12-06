import asyncio
from typing import Annotated

from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, ConfigDict

from app.backend.client import BackendError
from app.backend.error_text import Site, to_sonolus_error
from app.context import AppContext
from app.errors import SonolusError
from app.items import CommentForms, comment_item
from app.localization import Loc
from app.names import MAX_ROW_ID
from app.routers.common import (
    ReportAction,
    backend,
    check_page,
    invalid_page,
    parse_form,
    parse_values,
    reason_values,
    report_form,
    report_reasons,
    require_chart_id,
    respond,
    text_area_option,
)
from app.sonolus_core import (
    ServerForm,
    ServerItemCommunityCommentList,
    ServerItemCommunityInfo,
    ServerSubmitItemCommunityActionRequest,
    ServerSubmitItemCommunityActionResponse,
    ServerSubmitItemCommunityCommentActionRequest,
    ServerSubmitItemCommunityCommentActionResponse,
)
from app.state import Context, RequestState, State

item_router = APIRouter()


class CommentAction(BaseModel):
    """Values submitted from the comment form.

    Attributes:
        model_config: Ignores unknown values.
        type: Action type.
        content: Comment text.
    """

    model_config = ConfigDict(extra="ignore")

    type: str
    content: str


def comment_form(
    context: AppContext, kind: str, title: str, icon: str, name: str, placeholder: str
) -> ServerForm:
    """Build a form with one required comment text area.

    Args:
        context: App context.
        kind: Form type.
        title: Form title.
        icon: Form icon.
        name: Text area name.
        placeholder: Text area placeholder.

    Returns:
        ServerForm: The form.
    """
    return ServerForm(
        type=kind,
        title=title,
        icon=icon,
        requireConfirmation=False,
        options=[
            text_area_option(
                "content",
                name,
                placeholder,
                context.constants.moderation.comment_limit,
                required=True,
            )
        ],
    )


async def comment_forms(context: AppContext, state: RequestState) -> CommentForms:
    """Build the forms offered on each comment.

    Args:
        context: App context.
        state: Player configuration.

    Returns:
        CommentForms: The forms.
    """
    return CommentForms(
        report=await comment_report_form(context, state),
        reply=(
            comment_form(context, "reply", "#REPLY", "reply", "#REPLY", "#REPLY_PLACEHOLDER")
            if state.session
            else None
        ),
        quote_limit=context.constants.moderation.quote_limit,
    )


async def comment_report_form(context: AppContext, state: RequestState) -> ServerForm | None:
    """Build the comment report form for signed-in players.

    Args:
        context: App context.
        state: Player configuration.

    Returns:
        ServerForm | None: The form, None without a session or comment reasons.
    """
    if not state.session:
        return None
    reasons = await report_reasons(context)
    if reasons is None or not reasons.comment:
        return None
    loc = state.loc
    return report_form(
        loc,
        context.constants.moderation.report_limit,
        reason_values(loc, "comment", reasons.comment),
    )


@item_router.get("/sonolus/levels/{item_name}/community/info")
async def community_info(item_name: str, context: Context, state: State) -> Response:
    """Return a level's newest comments and the comment form.

    Args:
        item_name: Level name.
        context: App context.
        state: Player configuration.

    Returns:
        Response: The community info.
    """
    loc = state.loc
    chart = require_chart_id(item_name, context.config.sonolus.chart_prefix, Site.DETAIL, loc)
    page, forms = await asyncio.gather(
        backend(context.backend.comments(state.session, chart, 0), Site.DETAIL, loc),
        comment_forms(context, state),
    )
    actions: list[ServerForm] = []
    if state.session:
        actions.append(
            comment_form(
                context, "comment", "#COMMENT", "comment", "#COMMENT", "#COMMENT_PLACEHOLDER"
            )
        )
    return respond(
        ServerItemCommunityInfo(
            actions=actions,
            topComments=[
                comment_item(comment, state, page.can_moderate, forms) for comment in page.items
            ],
        )
    )


@item_router.get("/sonolus/levels/{item_name}/community/comments/list")
async def comments_list(
    item_name: str,
    context: Context,
    state: State,
    page: Annotated[int, Query(ge=0)] = 0,
) -> Response:
    """Return a page of a level's comments.

    Args:
        item_name: Level name.
        context: App context.
        state: Player configuration.
        page: Zero-based page.

    Returns:
        Response: The comments.
    """
    loc = state.loc
    check_page(page, context.constants.lists.max_page)
    chart = require_chart_id(item_name, context.config.sonolus.chart_prefix, Site.DETAIL, loc)
    result, forms = await asyncio.gather(
        backend(context.backend.comments(state.session, chart, page), Site.DETAIL, loc),
        comment_forms(context, state),
    )
    if page > result.page_count:
        raise invalid_page(loc, page, result.page_count)
    return respond(
        ServerItemCommunityCommentList(
            pageCount=result.page_count,
            comments=[
                comment_item(comment, state, result.can_moderate, forms) for comment in result.items
            ],
        )
    )


@item_router.post("/sonolus/levels/{item_name}/community/submit")
async def community_submit(
    item_name: str,
    context: Context,
    state: State,
    body: ServerSubmitItemCommunityActionRequest,
) -> Response:
    """Post a comment on a level.

    Args:
        item_name: Level name.
        context: App context.
        state: Player configuration.
        body: Submitted form values.

    Returns:
        Response: Tells the client to refresh the comments.
    """
    loc = state.loc
    form = parse_form(CommentAction, body.values)
    if not state.session:
        raise SonolusError(401, loc.not_logged_in)
    if form.type != "comment":
        raise SonolusError(404, loc.not_found)
    chart = require_chart_id(item_name, context.config.sonolus.chart_prefix, Site.COMMENT_POST, loc)
    await backend(
        context.backend.post_comment(state.session, chart, form.content),
        Site.COMMENT_POST,
        loc,
    )
    return respond(
        ServerSubmitItemCommunityActionResponse(key="", hashes=[], shouldUpdateComments=True)
    )


def commented_chart(item_name: str, comment_id: int, context: AppContext, loc: Loc) -> str:
    """Check the level and comment a reply or quote names.

    Args:
        item_name: Level name.
        comment_id: Comment id.
        context: App context.
        loc: Player locale.

    Returns:
        str: The chart id.
    """
    chart = require_chart_id(item_name, context.config.sonolus.chart_prefix, Site.COMMENT_POST, loc)
    if not 0 < comment_id <= MAX_ROW_ID:
        raise to_sonolus_error(BackendError(404, "error.comment.not_found"), Site.COMMENT_POST, loc)
    return chart


@item_router.post("/sonolus/levels/{item_name}/community/comments/{comment_id}/submit")
async def comment_submit(
    item_name: str,
    comment_id: int,
    context: Context,
    state: State,
    body: ServerSubmitItemCommunityCommentActionRequest,
) -> Response:
    """Reply to, delete or report a comment, or jump to the comment it answers.

    Args:
        item_name: Level name.
        comment_id: Comment id.
        context: App context.
        state: Player configuration.
        body: Submitted form values.

    Returns:
        Response: Tells the client to refresh or move the comments.
    """
    loc = state.loc
    kind = parse_values(body.values).get("type")
    if kind == "show":
        return respond(ServerSubmitItemCommunityCommentActionResponse(key="", hashes=[]))
    if kind == "quote":
        chart = commented_chart(item_name, comment_id, context, loc)
        found = await backend(
            context.backend.comment_location(state.session, chart, comment_id), Site.DETAIL, loc
        )
        if found.comment.reply_to is None:
            raise SonolusError(404, loc.not_found)
        quoted = await backend(
            context.backend.comment_location(state.session, chart, found.comment.reply_to.id),
            Site.DETAIL,
            loc,
        )
        return respond(
            ServerSubmitItemCommunityCommentActionResponse(
                key="", hashes=[], shouldNavigateCommentsToPage=quoted.page
            )
        )
    session = state.session
    if not session:
        raise SonolusError(401, loc.not_logged_in)
    if kind == "reply":
        chart = commented_chart(item_name, comment_id, context, loc)
        reply = parse_form(CommentAction, body.values)
        await backend(
            context.backend.post_comment(session, chart, reply.content, comment_id),
            Site.COMMENT_POST,
            loc,
        )
        return respond(
            ServerSubmitItemCommunityCommentActionResponse(
                key="", hashes=[], shouldUpdateComments=True, shouldNavigateCommentsToPage=0
            )
        )
    form = parse_form(ReportAction, body.values)
    if form.type == "report":
        chart = require_chart_id(item_name, context.config.sonolus.chart_prefix, Site.REPORT, loc)
        if not 0 < comment_id <= MAX_ROW_ID:
            raise to_sonolus_error(BackendError(404, "error.comment.not_found"), Site.REPORT, loc)
        await backend(
            context.backend.report_comment(
                session, chart, comment_id, form.reason, form.explanation
            ),
            Site.REPORT,
            loc,
        )
        return respond(ServerSubmitItemCommunityCommentActionResponse(key="", hashes=[]))
    if form.type != "delete":
        raise SonolusError(404, loc.not_found)
    chart = require_chart_id(
        item_name, context.config.sonolus.chart_prefix, Site.COMMENT_DELETE, loc
    )
    if not 0 < comment_id <= MAX_ROW_ID:
        raise to_sonolus_error(
            BackendError(404, "error.comment.not_found"), Site.COMMENT_DELETE, loc
        )
    await backend(
        context.backend.delete_comment(session, chart, comment_id),
        Site.COMMENT_DELETE,
        loc,
    )
    return respond(
        ServerSubmitItemCommunityCommentActionResponse(key="", hashes=[], shouldUpdateComments=True)
    )
