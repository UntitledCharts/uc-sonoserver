import logging
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Literal, TypeVar

import aiohttp

from app.backend.client import BackendError
from app.backend.models import (
    AccountSummary,
    Chart,
    Comment,
    CommentQuote,
    FileRef,
    LeaderboardRecord,
    Notification,
    OfficialTag,
    TaggedAccount,
)
from app.context import AppContext
from app.errors import SonolusError
from app.localization import Loc
from app.rated import SPOTLIGHT_TIER, STAFF_PICK_TIER
from app.resources import LevelBackgroundFiles, engine_items
from app.sonolus_core import (
    BackgroundItem,
    EngineItem,
    LevelItem,
    PostItem,
    ReplayItem,
    ServerForm,
    ServerItemCommunityComment,
    ServerItemLeaderboardRecord,
    SonolusModel,
    Srl,
    Tag,
    UseItemUseDefaultFalse,
    UseItemUseDefaultTrue,
    UserItem,
)
from app.state import RequestState
from app.timefmt import epoch_ms, time_ago, time_until

ItemT = TypeVar("ItemT", bound=SonolusModel)
LevelContext = Literal["list", "level"]
DIFFICULTY_TITLES = {
    "append": "#APPEND",
    "master": "#MASTER",
    "expert": "#EXPERT",
    "hard": "#HARD",
    "normal": "#NORMAL",
    "easy": "#EASY",
    "other": "Other",
}

NOTICE_RULE = "-" * 22

logger = logging.getLogger("uc.sonoserver")

GRADES = {"allPerfect": "AP", "fullCombo": "FC", "pass": "P", "fail": "X"}
NOTIFICATION_AUTHOR = "UntitledCharts"
SEVERITY_ICONS = {"critical": "warning", "important": "warning"}
DELETED_COMMENT = "[DELETED]"
DELETED_COMMENT_MOD_VIEW = "[DELETED]\nMod View:\n----------\n"


def srl(file: FileRef) -> Srl:
    """Turn a backend file into a resource locator.

    Args:
        file: Stored file.

    Returns:
        Srl: The locator.
    """
    return Srl(hash=file.hash, url=file.url)


def rating_number(rating: Decimal) -> int | float:
    """Render a rating as the JSON number the old server sent.

    Args:
        rating: Rating.

    Returns:
        int | float: An int when integral, otherwise a float.
    """
    return int(rating) if rating == rating.to_integral_value() else float(rating)


def rating_text(rating: Decimal) -> str:
    """Render a rating as text.

    Args:
        rating: Rating.

    Returns:
        str: Text like ``31`` or ``12.5``.
    """
    return str(rating_number(rating))


def delete_form() -> ServerForm:
    """Build the confirmation-only delete form.

    Returns:
        ServerForm: The form.
    """
    return ServerForm(
        type="delete",
        title="#DELETE",
        icon="delete",
        requireConfirmation=True,
        options=[],
    )


def account_tags(account: TaggedAccount) -> list[Tag]:
    """Build the staff and ban tags of an account.

    Args:
        account: Account with its tag flags.

    Returns:
        list[Tag]: The tags.
    """
    tags: list[Tag] = []
    if account.is_admin:
        tags.append(Tag(title="#ADMIN", icon="crown"))
    elif account.is_mod:
        tags.append(Tag(title="#MODERATOR", icon="crown"))
    if account.banned:
        tags.append(Tag(title="#BANNED", icon="lock"))
    return tags


def user_item(account: TaggedAccount) -> UserItem:
    """Build the user item of an account.

    Args:
        account: Account with its tag flags.

    Returns:
        UserItem: The user item.
    """
    return UserItem(
        name=account.id,
        title=account.username,
        handle=str(account.handle),
        tags=account_tags(account),
    )


def account_label(account: AccountSummary) -> str:
    """Name an account the way comments and notifications do.

    Args:
        account: The account.

    Returns:
        str: ``username#handle``.
    """
    return f"{account.username}#{account.handle}"


def uwu_fields(item: ItemT, state: RequestState, fields: Iterable[str]) -> ItemT:
    """Owoify text fields of an item copy, the author without symbols.

    Args:
        item: Item to copy.
        state: Player configuration.
        fields: Field names among title, author and subtitle.

    Returns:
        ItemT: The changed copy.
    """
    update: dict[str, str] = {}
    for field in fields:
        value = getattr(item, field, None)
        if value and "##LOCALIZE:" not in value:
            update[field] = state.owo(value, symbols=field != "author")
    return item.model_copy(update=update) if update else item.model_copy()


def uwu_items(items: list[ItemT], state: RequestState) -> list[ItemT]:
    """Owoify the title, author and subtitle of items.

    Args:
        items: Items to copy.
        state: Player configuration.

    Returns:
        list[ItemT]: The changed copies.
    """
    return [uwu_fields(item, state, ("title", "author", "subtitle")) for item in items]


def uwu_levels(items: list[LevelItem], state: RequestState) -> list[LevelItem]:
    """Owoify level authors; titles were owoified when the levels were built.

    Args:
        items: Levels to copy.
        state: Player configuration.

    Returns:
        list[LevelItem]: The changed copies.
    """
    return [uwu_fields(item, state, ("author",)) for item in items]


def uwu_replays(items: list[ReplayItem], state: RequestState) -> list[ReplayItem]:
    """Owoify replay subtitles and authors; titles come from already owoified levels.

    Args:
        items: Replays to copy.
        state: Player configuration.

    Returns:
        list[ReplayItem]: The changed copies.
    """
    return [uwu_fields(item, state, ("author", "subtitle")) for item in items]


@dataclass(frozen=True)
class LevelKit:
    """Compiled resources needed to turn charts into level items for one request.

    Attributes:
        state: Player configuration.
        source: Public server URL.
        prefix: Chart prefix.
        background: The PLEASE-SELECT background, the base of every level background.
        background_files: Layouts and configurations of generated and uploaded level backgrounds.
        engines: Engine items keyed by name.
        default_engine: Engine used when a level does not specify one.
        official_tags: Official tags keyed by tag.
    """

    state: RequestState
    source: str
    prefix: str
    background: BackgroundItem
    background_files: LevelBackgroundFiles
    engines: dict[str, EngineItem]
    default_engine: EngineItem
    official_tags: dict[str, OfficialTag]

    def engine(self, name: str) -> EngineItem:
        """Return an engine item or fail with 404.

        Args:
            name: Engine name.

        Returns:
            EngineItem: The engine.
        """
        engine = self.engines.get(name)
        if engine is None:
            raise SonolusError(404, self.state.loc.item_not_found("Engine", name))
        return engine

    def _background(self, chart: Chart) -> BackgroundItem:
        """Build a level's background from the configured background choice.

        Args:
            chart: The chart.

        Returns:
            BackgroundItem: The background.
        """
        loc = self.state.loc
        kind = self.state.levelbg
        uploaded = kind.startswith("default_or_")
        file: FileRef | None = None
        if uploaded:
            kind = kind.removeprefix("default_or_")
            file = chart.files.background
        if not file:
            uploaded = False
            file = chart.files.background_v1 if kind == "v1" else chart.files.background_v3
        files = self.background_files
        generated = files.v1_data if kind == "v1" else files.v3_data
        update: dict[str, object] = {
            "image": srl(file),
            "thumbnail": srl(chart.files.jacket),
            "name": "configured",
            "data": files.custom_data if uploaded else generated,
            "configuration": files.custom_configuration if uploaded else files.configuration,
        }
        if not uploaded and kind == "v3":
            title = loc.background.V3
        elif not uploaded and kind == "v1":
            title = loc.background.V1
        else:
            title = loc.background.UPLOADED
        update["title"] = self.state.owo(title)
        return self.background.model_copy(update=update)

    def _official_tags(self, chart: Chart) -> list[Tag]:
        """Build a chart's official and difficulty tags: warnings, then the difficulty, then the rest.

        Warnings and the difficulty carry an icon, in listings and on the details page alike.

        Args:
            chart: The chart.

        Returns:
            list[Tag]: The tags.
        """
        state = self.state
        warnings: list[Tag] = []
        others: list[Tag] = []
        for name in chart.tags:
            info = self.official_tags.get(name)
            title = state.loc.tag_name(info) if info else name
            shown = title if title.startswith("#") else state.owo(title)
            if info and info.warning:
                warnings.append(Tag(title=shown, icon="warning"))
            else:
                others.append(Tag(title=shown))
        difficulty = (
            [Tag(title=DIFFICULTY_TITLES.get(chart.difficulty, chart.difficulty), icon="level")]
            if chart.difficulty
            else []
        )
        return warnings + difficulty + others

    def _tags(self, chart: Chart, context: LevelContext) -> list[Tag]:
        """Build a level's tags.

        Args:
            chart: The chart.
            context: ``list`` for listings, ``level`` for the details page.

        Returns:
            list[Tag]: The tags.
        """
        state = self.state
        loc = state.loc
        elapsed = time_ago(chart.published_at or chart.created_at)
        date = state.owo(
            loc.time_ago(elapsed) if chart.published_at else loc.time_ago_not_published(elapsed)
        )
        metadata = [
            Tag(title=date, icon="clock"),
            Tag(
                title=str(chart.like_count),
                icon="heart" if chart.liked else "heartHollow",
            ),
            Tag(title=str(chart.comment_count), icon="comment"),
        ]
        if context == "list":
            tags = metadata + self._official_tags(chart)
        else:
            visibility = {
                "PUBLIC": Tag(title="#PUBLIC", icon="globe"),
                "PRIVATE": Tag(title="#PRIVATE", icon="lock"),
                "UNLISTED": Tag(title=loc.search.VISIBILITY_UNLISTED, icon="unlock"),
            }
            tags = [visibility[chart.status]] + metadata + self._official_tags(chart)
        if chart.chart_tier >= STAFF_PICK_TIER:
            spotlight = chart.chart_tier >= SPOTLIGHT_TIER
            title = loc.spotlight if spotlight else loc.staff_pick
            tags.insert(
                0,
                Tag(
                    title=title if context == "level" else None,
                    icon="award" if spotlight else "trophy",
                ),
            )
        return tags

    def level(
        self,
        chart: Chart,
        context: LevelContext = "list",
        use_engine: str | None = None,
    ) -> LevelItem:
        """Turn a chart into a level item, owoifying its title, artists and tags.

        Args:
            chart: The chart.
            context: ``list`` for listings, ``level`` for the details page.
            use_engine: Engine recorded on a replay, including its previous names.

        Returns:
            LevelItem: The level.
        """
        state = self.state
        engine = self.default_engine if use_engine is None else self.engine(use_engine)
        files = chart.files
        return LevelItem(
            name=f"{self.prefix}{chart.id}",
            source=self.source,
            version=1,
            rating=rating_number(chart.rating),
            title=state.owo(chart.title),
            artists=state.owo(chart.artists or ""),
            author=f"{chart.charter}#{chart.owner.handle}",
            authorUser=UserItem(
                name=chart.owner.id,
                title=chart.charter,
                handle=str(chart.owner.handle),
                tags=[],
            ),
            tags=self._tags(chart, context),
            engine=engine,
            useSkin=UseItemUseDefaultTrue(useDefault=True),
            useBackground=UseItemUseDefaultFalse[BackgroundItem](
                useDefault=False, item=self._background(chart)
            ),
            useEffect=UseItemUseDefaultTrue(useDefault=True),
            useParticle=UseItemUseDefaultTrue(useDefault=True),
            cover=srl(files.jacket),
            bgm=srl(files.music),
            preview=srl(files.preview) if files.preview else srl(files.music),
            data=srl(files.chart),
        )


async def known_tags(context: AppContext) -> list[OfficialTag]:
    """Fetch the official tags, treating a backend failure as no tags so pages still load.

    Args:
        context: App context.

    Returns:
        list[OfficialTag]: The tags, warning tags first.
    """
    try:
        return await context.backend.official_tags()
    except (BackendError, aiohttp.ClientError, TimeoutError, ValueError):
        logger.warning("couldn't fetch the official tags", exc_info=True)
        return []


async def level_kit(context: AppContext, state: RequestState) -> LevelKit:
    """Collect the compiled resources needed to build level items.

    Args:
        context: App context.
        state: Player configuration.

    Returns:
        LevelKit: The resources.
    """
    resources = context.resources
    official_tags = await known_tags(context)
    backgrounds = await resources.backgrounds(state.localization, state.fallback_localization)
    engines = await resources.engines(state.localization, state.fallback_localization)
    if not engines:
        raise SonolusError(404, state.loc.items_not_found("engines"))
    return LevelKit(
        state=state,
        source=context.config.server.public_url,
        prefix=context.config.sonolus.chart_prefix,
        background=next(item for item in backgrounds if item.name == "PLEASE-SELECT"),
        background_files=await resources.level_backgrounds(),
        engines=engine_items(engines),
        default_engine=engines[0].item,
        official_tags={tag.tag: tag for tag in official_tags},
    )


def quote_block(quote: CommentQuote, loc: Loc, limit: int) -> str:
    """Quote the comment a reply answers, shortened to one line.

    Args:
        quote: The answered comment.
        loc: Player locale.
        limit: Most characters of its text shown.

    Returns:
        str: The quote lines.
    """
    if quote.deleted:
        snippet = loc.social.quote_deleted
    elif quote.blocked:
        snippet = loc.social.quote_blocked
    else:
        snippet = " ".join((quote.content or "").split())
        if len(snippet) > limit:
            snippet = snippet[:limit].rstrip() + "..."
    lines = [f">> {account_label(quote.author)}"] if quote.author and not quote.blocked else []
    lines.append(f"> {snippet}")
    return "\n".join(lines)


@dataclass(frozen=True)
class CommentForms:
    """Forms offered on each comment of a list.

    Attributes:
        report: Report form on other players' comments, None for none.
        reply: Reply form, None when logged out.
        quote_limit: Most characters of an answered comment quoted above a reply.
    """

    report: ServerForm | None
    reply: ServerForm | None
    quote_limit: int


def comment_item(
    comment: Comment, state: RequestState, can_moderate: bool, forms: CommentForms
) -> ServerItemCommunityComment:
    """Turn a backend comment into a community comment, quoting the comment it answers.

    Comments from blocked accounts only say so; their text sits behind a Show action.

    Args:
        comment: The comment.
        state: Player configuration.
        can_moderate: Whether the viewer may delete any comment.
        forms: Forms offered on comments.

    Returns:
        ServerItemCommunityComment: The comment.
    """
    loc = state.loc
    author = comment.author
    username = account_label(author) if author else ""
    actions: list[ServerForm] = []
    if comment.deleted:
        content = (
            DELETED_COMMENT
            if comment.content is None
            else DELETED_COMMENT_MOD_VIEW + comment.content
        )
    elif comment.blocked:
        content = loc.social.blocked_comment
        actions.append(
            ServerForm(
                type="show",
                title="#SHOW",
                icon="show",
                description=state.owo(comment.content or ""),
                requireConfirmation=True,
                options=[],
            )
        )
    else:
        content = comment.content or ""
        if comment.reply_to is not None:
            content = f"{quote_block(comment.reply_to, loc, forms.quote_limit)}\n\n{content}"
    if comment.reply_to is not None:
        actions.append(
            ServerForm(
                type="quote",
                title=loc.social.go_to_quote,
                icon="arrowUp",
                requireConfirmation=False,
                options=[],
            )
        )
    if not comment.deleted:
        if forms.reply is not None:
            actions.append(forms.reply)
        if comment.is_own or can_moderate:
            actions.append(delete_form())
        if forms.report is not None and not comment.is_own:
            actions.append(forms.report)
    return ServerItemCommunityComment(
        name=str(comment.id),
        author=state.owo(username, symbols=False),
        authorUser=user_item(author) if author else None,
        time=epoch_ms(comment.created_at),
        content=state.owo(content),
        actions=actions,
    )


def notification_title(notification: Notification, loc: Loc) -> str:
    """Name a notification: its template's localized title, or the custom title staff wrote.

    Args:
        notification: The notification.
        loc: Player locale.

    Returns:
        str: The title.
    """
    if notification.template is None:
        return notification.title or ""
    return loc.notification.templates.title(notification.template)


def notification_post(notification: Notification, state: RequestState, source: str) -> PostItem:
    """Turn a notification into a post item tagged with its read state and severity.

    Args:
        notification: The notification.
        state: Player configuration.
        source: Public server URL.

    Returns:
        PostItem: The post.
    """
    loc = state.loc
    severity = notification.severity
    return PostItem(
        name=f"notification-{notification.id}",
        source=source,
        version=1,
        title=notification_title(notification, loc),
        time=epoch_ms(notification.created_at),
        author=NOTIFICATION_AUTHOR,
        tags=[
            (
                Tag(title=loc.notification.READ_STATUS, icon="envelopeOpen")
                if notification.is_read
                else Tag(title=loc.notification.UNREAD_STATUS, icon="envelope")
            ),
            Tag(
                title=loc.notification.severity(severity),
                icon=SEVERITY_ICONS.get(severity, "information"),
            ),
        ],
    )


def notice_block(notice: str) -> str:
    """Set a moderator notice apart between dashed lines, since Sonolus shows plain text.

    Args:
        notice: The notice.

    Returns:
        str: The block.
    """
    return f"{NOTICE_RULE}\n{notice}\n{NOTICE_RULE}"


def param_text(params: Mapping[str, Any], key: str) -> str:
    """Read a notification param as text.

    Args:
        params: Template params.
        key: Param name.

    Returns:
        str: The value, empty when it's missing.
    """
    value = params.get(key)
    return "" if value is None else str(value)


def param_list(params: Mapping[str, Any], key: str) -> list[str]:
    """Read a list of texts from notification params.

    Args:
        params: Notification params.
        key: Param key.

    Returns:
        list[str]: The texts, empty when the param is missing or not a list.
    """
    value = params.get(key)
    return [str(entry) for entry in value] if isinstance(value, list) else []


def param_time(params: Mapping[str, Any], key: str) -> datetime | None:
    """Read a notification param as an aware time.

    Args:
        params: Template params.
        key: Param name.

    Returns:
        datetime | None: The time, None when it's missing or not an ISO time.
    """
    try:
        moment = datetime.fromisoformat(param_text(params, key))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def visibility_name(loc: Loc, status: str) -> str:
    """Name a chart visibility for the player.

    Args:
        loc: Player locale.
        status: PUBLIC, UNLISTED or PRIVATE.

    Returns:
        str: The localized name, the status itself when it isn't known.
    """
    names = {
        "PUBLIC": loc.search.VISIBILITY_PUBLIC,
        "UNLISTED": loc.search.VISIBILITY_UNLISTED,
        "PRIVATE": loc.search.VISIBILITY_PRIVATE,
    }
    return names.get(status, status)


def template_body(template: str, params: Mapping[str, Any], loc: Loc) -> str:
    """Render the body of a template notification from its params.

    Args:
        template: Template key.
        params: Values the template fills in.
        loc: Player locale.

    Returns:
        str: The body, a generic one for templates this server doesn't know.
    """
    templates = loc.notification.templates
    chart = param_text(params, "chart")
    match template:
        case "account_banned":
            parts = [templates.account_banned]
            if params.get("deletion") is True:
                parts.append(templates.account_banned_deletion)
        case "chart_deleted":
            parts = [templates.chart_deleted(chart)]
        case "chart_visibility":
            status = visibility_name(loc, param_text(params, "status"))
            parts = [templates.chart_visibility(chart, status)]
            notice = param_text(params, "notice").strip()
            if notice:
                parts += [loc.make_public_confirm_notice, notice_block(notice)]
        case "comment_deleted":
            parts = [templates.comment_deleted]
            if chart:
                parts.append(templates.comment_deleted_chart(chart))
            parts.append(templates.comment_deleted_comment(param_text(params, "comment")))
        case "replay_deleted":
            parts = [templates.replay_deleted(chart)]
        case "chart_metadata":
            fields = params.get("fields")
            names = (
                [templates.chart_metadata_field(str(field)) for field in fields]
                if isinstance(fields, list)
                else []
            )
            parts = [templates.chart_metadata(chart, "\n".join(f"- {name}" for name in names))]
        case "staff_pick":
            parts = [templates.staff_pick(chart)]
        case "collaboration_invite":
            parts = [templates.collaboration_invite(chart, param_text(params, "inviter"))]
            # only while it's ahead, an expired invite just says who invited
            expires = param_time(params, "expires_at")
            if expires is not None and expires > datetime.now(timezone.utc):
                parts.append(templates.collaboration_invite_expires(time_until(expires)))
        case "collaboration_accepted":
            parts = [templates.collaboration_accepted(chart, param_text(params, "collaborator"))]
        case "collaboration_permissions":
            granted = params.get("permissions")
            names = (
                [templates.collaboration_permission(str(name)) for name in granted]
                if isinstance(granted, list)
                else []
            )
            parts = [
                templates.collaboration_permissions(chart, "\n".join(f"- {name}" for name in names))
            ]
        case "collaboration_removed":
            parts = [templates.collaboration_removed(chart)]
        case "ownership_offer":
            parts = [templates.ownership_offer(chart, param_text(params, "owner"))]
            expires = param_time(params, "expires_at")
            if expires is not None and expires > datetime.now(timezone.utc):
                parts.append(templates.ownership_offer_expires(time_until(expires)))
        case "ownership_accepted":
            parts = [templates.ownership_accepted(chart, param_text(params, "owner"))]
        case "chart_comment" | "comment_reply" | "new_follower":
            actors = param_list(params, "actors")
            more = max(len(param_list(params, "actor_ids")) - len(actors), 0)
            parts = [templates.grouped(template, ", ".join(actors), more, chart)]
            comment = param_text(params, "comment")
            if template != "new_follower" and comment:
                parts.append(templates.latest(template, comment))
        case "followed_published":
            parts = [templates.followed_published(chart, param_text(params, "owner"))]
        case "followed_scheduled":
            parts = [templates.followed_scheduled(chart, param_text(params, "owner"))]
            publish_at = param_time(params, "publish_at")
            if publish_at is not None and publish_at > datetime.now(timezone.utc):
                parts.append(templates.followed_scheduled_when(time_until(publish_at)))
        case "report_sent" | "report_dismissed" | "report_resolved":
            parts = [
                templates.report(
                    template, param_text(params, "target"), chart, param_text(params, "resource")
                )
            ]
        case _:
            parts = [templates.unknown]
    return "\n\n".join(parts)


def notification_description(notification: Notification, state: RequestState) -> str | None:
    """Render a notification body: its template filled from its params, or the custom text.

    Args:
        notification: The notification with its content.
        state: Player configuration.

    Returns:
        str | None: The body, None for a custom notification without content.
    """
    if notification.template is None:
        return notification.content
    return template_body(notification.template, notification.params, state.loc)


def speed_multiplier(speed: float | None) -> float:
    """Return the arcade score multiplier of a playback speed.

    Args:
        speed: Playback speed, None for 1.0.

    Returns:
        float: The multiplier.
    """
    if speed is None:
        return 1.0
    tier = int(speed * 10) / 10
    if tier < 1:
        return tier - 0.4
    return 1.0 + ((tier - 1.0) * 0.075)


def record_value(record: LeaderboardRecord, leaderboard_type: str) -> int:
    """Return the value a leaderboard ranks a record by.

    Args:
        record: The record.
        leaderboard_type: Ranking.

    Returns:
        int: The value.
    """
    match leaderboard_type:
        case "arcade_score_speed":
            return int(record.arcade_score * speed_multiplier(record.speed))
        case "accuracy_score":
            return record.accuracy_score
        case "arcade_score_no_speed":
            return record.arcade_score
        case "rank_match":
            return 3 * record.perfect + 2 * record.great + record.good
        case "least_combo_breaks":
            return record.good + record.miss
        case "least_misses":
            return record.miss
        case _:
            return record.perfect


def speed_text(speed: float | None) -> str:
    """Describe a non-default playback speed.

    Args:
        speed: Playback speed, None for 1.0.

    Returns:
        str: Text like `` | 1.25x``, empty at 1x.
    """
    value = 1.0 if speed is None else speed
    return f" | {round(value, 2)}x" if value != 1 else ""


def record_items(
    records: list[LeaderboardRecord],
    leaderboard_type: str,
    rank_offset: int,
    prefix: str,
) -> list[ServerItemLeaderboardRecord]:
    """Turn backend records into leaderboard records.

    Args:
        records: Records in rank order.
        leaderboard_type: Ranking.
        rank_offset: Rank of the first record minus one.
        prefix: Chart prefix.

    Returns:
        list[ServerItemLeaderboardRecord]: The records.
    """
    items: list[ServerItemLeaderboardRecord] = []
    for index, record in enumerate(records):
        value = record_value(record, leaderboard_type)
        shown = "727 WYSI" if value == 727 else str(value)
        grade = GRADES.get(record.grade, record.grade)
        items.append(
            ServerItemLeaderboardRecord(
                name=f"{prefix}{record.chart_id}-{record.id}",
                rank=f"#{index + rank_offset + 1}",
                player=record.display_name,
                playerUser=user_item(record.submitter) if record.submitter else None,
                value=f"{grade} | {shown}{speed_text(record.speed)}",
            )
        )
    return items


def replay_item(kit: LevelKit, record: LeaderboardRecord, chart: Chart) -> ReplayItem:
    """Turn a record and its chart into a replay item.

    Args:
        kit: Level resources.
        record: The record.
        chart: The record's chart.

    Returns:
        ReplayItem: The replay.
    """
    level = kit.level(chart, use_engine=record.engine)
    grade = GRADES.get(record.grade, record.grade)
    subtitle = (
        f"{grade} | {record.arcade_score} / {record.accuracy_score} | "
        f"{record.perfect} / {record.great} / {record.good} / {record.miss}"
        f"{speed_text(record.speed)}"
    )
    loc = kit.state.loc
    return ReplayItem(
        name=f"{level.name}-{record.id}",
        source=kit.source,
        version=1,
        title=level.title,
        subtitle=subtitle,
        author=record.display_name,
        authorUser=user_item(record.submitter) if record.submitter else None,
        tags=[
            Tag(
                title=kit.state.owo(loc.time_ago(time_ago(record.created_at))),
                icon="clock",
            )
        ],
        level=level,
        data=srl(record.replay.data),
        configuration=srl(record.replay.configuration),
    )
