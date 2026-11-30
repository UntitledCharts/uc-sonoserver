import asyncio
from typing import Annotated

from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, ConfigDict

from app.backend.client import BackendError
from app.backend.error_text import Site, to_sonolus_error
from app.context import AppContext
from app.errors import SonolusError
from app.items import comment_item
from app.names import MAX_ROW_ID
from app.routers.common import (
    ReportAction,
    backend,
    check_page,
    invalid_page,
    parse_form,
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
    page, report = await asyncio.gather(
        backend(context.backend.comments(state.session, chart, 0), Site.DETAIL, loc),
        comment_report_form(context, state),
    )
    actions: list[ServerForm] = []
    if state.session:
        actions.append(
            ServerForm(
                type="comment",
                title="#COMMENT",
                icon="comment",
                requireConfirmation=False,
                options=[
                    text_area_option(
                        "content",
                        "#COMMENT",
                        "#COMMENT_PLACEHOLDER",
                        context.constants.moderation.comment_limit,
                        required=True,
                    )
                ],
            )
        )
    return respond(
        ServerItemCommunityInfo(
            actions=actions,
            topComments=[
                comment_item(comment, state, page.can_moderate, report) for comment in page.items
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
    result, report = await asyncio.gather(
        backend(context.backend.comments(state.session, chart, page), Site.DETAIL, loc),
        comment_report_form(context, state),
    )
    if page > result.page_count:
        raise invalid_page(loc, page, result.page_count)
    return respond(
        ServerItemCommunityCommentList(
            pageCount=result.page_count,
            comments=[
                comment_item(comment, state, result.can_moderate, report)
                for comment in result.items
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


@item_router.post("/sonolus/levels/{item_name}/community/comments/{comment_id}/submit")
async def comment_submit(
    item_name: str,
    comment_id: int,
    context: Context,
    state: State,
    body: ServerSubmitItemCommunityCommentActionRequest,
) -> Response:
    """Delete or report a comment.

    Args:
        item_name: Level name.
        comment_id: Comment id.
        context: App context.
        state: Player configuration.
        body: Submitted form values.

    Returns:
        Response: Tells the client to refresh the comments after a delete.
    """
    loc = state.loc
    form = parse_form(ReportAction, body.values)
    session = state.session
    if not session:
        raise SonolusError(401, loc.not_logged_in)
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
