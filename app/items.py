import logging
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Literal, TypeVar

import aiohttp

from app.backend.client import BackendError
from app.backend.models import (
    Chart,
    Comment,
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
from app.resources import CompiledSkin, LevelBackgroundFiles
from app.sonolus_core import (
    BackgroundItem,
    EngineItem,
    LevelItem,
    ParticleItem,
    PostItem,
    ReplayItem,
    ServerForm,
    ServerItemCommunityComment,
    ServerItemLeaderboardRecord,
    SkinItem,
    SonolusModel,
    Srl,
    Tag,
    UseItemUseDefaultFalse,
    UseItemUseDefaultTrue,
    UserItem,
)
from app.state import ENGINE_DEFAULT, RequestState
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
        if value:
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
        particle: Particle item from the configuration, None for the engine default.
        skins: Compiled skins.
        official_tags: Official tags keyed by tag.
    """

    state: RequestState
    source: str
    prefix: str
    background: BackgroundItem
    background_files: LevelBackgroundFiles
    engines: dict[str, EngineItem]
    particle: ParticleItem | None
    skins: list[CompiledSkin]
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

    def _skin(self, engine_name: str) -> SkinItem | None:
        """Pick the skin of the player's chosen theme for an engine, preferring their language.

        Args:
            engine_name: Engine the level uses.

        Returns:
            SkinItem | None: The skin, or None for the engine default.
        """
        candidates = [
            skin
            for skin in self.skins
            if skin.themes
            and self.state.skin in skin.themes
            and (not skin.engines or engine_name in skin.engines)
        ]
        if not candidates:
            return None
        for skin in candidates:
            if skin.locale == self.state.localization:
                return skin.item
        for skin in candidates:
            if skin.locale is None:
                return skin.item
        return candidates[0].item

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
            use_engine: Engine to use instead of the configured one.

        Returns:
            LevelItem: The level.
        """
        state = self.state
        engine_name = use_engine or state.engine
        engine = self.engine(engine_name)
        skin = None if state.skin == ENGINE_DEFAULT else self._skin(engine_name)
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
            useSkin=(
                UseItemUseDefaultTrue(useDefault=True)
                if skin is None
                else UseItemUseDefaultFalse[SkinItem](useDefault=False, item=skin)
            ),
            useBackground=UseItemUseDefaultFalse[BackgroundItem](
                useDefault=False, item=self._background(chart)
            ),
            useEffect=UseItemUseDefaultTrue(useDefault=True),
            useParticle=(
                UseItemUseDefaultTrue(useDefault=True)
                if self.particle is None
                else UseItemUseDefaultFalse[ParticleItem](useDefault=False, item=self.particle)
            ),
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
    particle: ParticleItem | None = None
    if state.particle != ENGINE_DEFAULT:
        particle = next(
            item.item for item in await resources.particles() if item.item.name == state.particle
        )
    return LevelKit(
        state=state,
        source=context.config.server.public_url,
        prefix=context.config.sonolus.chart_prefix,
        background=next(item for item in backgrounds if item.name == "PLEASE-SELECT"),
        background_files=await resources.level_backgrounds(),
        engines={engine.item.name: engine.item for engine in engines},
        particle=particle,
        skins=await resources.skins(),
        official_tags={tag.tag: tag for tag in official_tags},
    )


def comment_item(
    comment: Comment, state: RequestState, can_moderate: bool, report: ServerForm | None
) -> ServerItemCommunityComment:
    """Turn a backend comment into a community comment.

    Args:
        comment: The comment.
        state: Player configuration.
        can_moderate: Whether the viewer may delete any comment.
        report: Report form offered on other players' comments, None for none.

    Returns:
        ServerItemCommunityComment: The comment.
    """
    author = comment.author
    username = f"{author.username}#{author.handle}" if author else ""
    if comment.deleted:
        content = (
            DELETED_COMMENT
            if comment.content is None
            else DELETED_COMMENT_MOD_VIEW + comment.content
        )
    else:
        content = comment.content or ""
    actions: list[ServerForm] = []
    if not comment.deleted:
        if comment.is_own or can_moderate:
            actions.append(delete_form())
        if report is not None and not comment.is_own:
            actions.append(report)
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
