from datetime import datetime
from decimal import Decimal
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict

ItemT = TypeVar("ItemT")

MOD_PERMISSIONS = frozenset(
    {
        "chart.visibility",
        "chart.delete",
        "chart.restore",
        "chart.view_hidden",
        "chart.tier",
        "chart.review",
        "chart.metadata",
        "comment.delete",
        "leaderboard.delete",
        "notification.send",
        "staff.log",
    }
)
ADMIN_PERMISSION = "account.ban"


class BackendModel(BaseModel):
    """Base for backend responses, ignoring fields this server doesn't read.

    Attributes:
        model_config: Ignores unknown fields.
    """

    model_config = ConfigDict(extra="ignore")


class FileRef(BackendModel):
    """A stored file.

    Attributes:
        hash: SHA-1 of the file.
        url: Public URL.
    """

    hash: str
    url: str


class SiteAssets(BackendModel):
    """Shared site images served from storage.

    Attributes:
        sonolus_banner: Server banner cropped to a 6:1 strip for Sonolus.
    """

    sonolus_banner: FileRef | None = None


class AccountSummary(BackendModel):
    """Short account reference.

    Attributes:
        id: Sonolus account id.
        handle: Sonolus handle.
        username: Sonolus display name.
    """

    id: str
    handle: int
    username: str


class ChartSpotlight(BackendModel):
    """A chart's Spotlight nominations as staff see them.

    Attributes:
        needed: Nominations that make a chart a Spotlight Chart, or remove it.
        own: Whether the caller owns or collaborates on it, so may not nominate it.
        nominations: Nominations for Spotlight.
        removal_nominations: Nominations for removal from Spotlight.
        nominated: Whether the caller has nominated it for Spotlight.
        removal_nominated: Whether the caller has nominated it for removal from Spotlight.
    """

    needed: int
    own: bool
    nominations: list[dict[str, Any]]
    removal_nominations: list[dict[str, Any]]
    nominated: bool = False
    removal_nominated: bool = False


class TaggedAccount(AccountSummary):
    """Account reference with the flags shown as tags.

    Attributes:
        banned: Whether the account is banned.
        permissions: Staff permissions the account holds.
    """

    banned: bool
    permissions: list[str]

    @property
    def is_admin(self) -> bool:
        """Whether the account had the old admin role.

        Returns:
            bool: True when it may ban accounts.
        """
        return ADMIN_PERMISSION in self.permissions

    @property
    def is_mod(self) -> bool:
        """Whether the account had the old moderator role.

        Returns:
            bool: True when it holds any moderation permission.
        """
        return self.is_admin or not MOD_PERMISSIONS.isdisjoint(self.permissions)


class PublicAccount(TaggedAccount):
    """Public profile data, read for its identity, tag flags and follow counts.

    Attributes:
        banned: Whether the account is banned.
        permissions: Staff permissions the account holds.
        followers: Accounts following it.
        following: Accounts it follows.
    """

    followers: int
    following: int


class ChartFiles(BackendModel):
    """A chart's files.

    Attributes:
        jacket: Jacket image.
        music: Audio.
        chart: Gzipped level data.
        preview: Preview audio.
        background: Uploaded background.
        background_v1: Generated v1 background.
        background_v3: Generated v3 background.
    """

    jacket: FileRef
    music: FileRef
    chart: FileRef
    preview: FileRef | None = None
    background: FileRef | None = None
    background_v1: FileRef
    background_v3: FileRef


class OfficialTag(BackendModel):
    """A tag charts can be given from the official list.

    Attributes:
        tag: The tag as stored on charts and used in tag queries.
        name_key: Localization key of the tag's name.
        description_key: Localization key of the tag's description.
        manual: Whether owners and staff choose it; otherwise only the backend sets it.
        warning: Whether it's shown as a warning.
        exclusive_with: Tags a chart can't have together with this one.
        sonolus_server_translation: Sonolus's own text for the name, shown as is; None without one.
    """

    tag: str
    name_key: str
    description_key: str
    manual: bool
    warning: bool
    exclusive_with: list[str]
    sonolus_server_translation: str | None = None


class ReportReasons(BackendModel):
    """Preset reasons charts, comments and resources can be reported for; replays take an explanation.

    Attributes:
        chart: Reason ids for reporting a chart.
        comment: Reason ids for reporting a comment.
        resource: Reason ids for reporting a community skin, particle or effect.
    """

    chart: list[str]
    comment: list[str]
    resource: list[str] = []


class Chart(BackendModel):
    """A chart.

    Attributes:
        id: Chart id.
        title: Title.
        artists: Artists.
        description: Description.
        tags: Official tags, warning tags first.
        custom_tags: The owner's own tags.
        difficulty: Difficulty name, None when not chosen yet.
        notice: Moderator notice to review before going public, sent to the owner, managers and staff.
        rating: Difficulty rating.
        status: Visibility.
        chart_tier: Staff tier: 0 not picked, 1 staff pick, 2 Spotlight Chart.
        owner: Owning account.
        credited: Collaborators credited on the chart, earliest first.
        chart_permissions: The viewer's chart permissions, on lists of their own and shared
            charts only.
        charter: Free-text charter name.
        like_count: Likes.
        comment_count: Comments.
        liked: Whether the viewer liked it.
        files: Stored files.
        created_at: Upload time.
        published_at: First publish time.
        deleted_at: Soft-deletion time, shown to staff and the owner.
    """

    id: str
    title: str
    artists: str | None = None
    description: str | None = None
    tags: list[str]
    custom_tags: list[str] = []
    difficulty: str | None = None
    notice: str | None = None
    rating: Decimal
    status: str
    chart_tier: int = 0
    owner: AccountSummary
    credited: list[AccountSummary]
    chart_permissions: list[str] | None = None
    charter: str
    like_count: int
    comment_count: int
    liked: bool | None = None
    files: ChartFiles
    created_at: datetime | None = None
    published_at: datetime | None = None
    deleted_at: datetime | None = None


class ChartViewer(BackendModel):
    """What the viewer may do with a chart.

    Attributes:
        is_owner: Whether the viewer owns the chart.
        chart_permissions: Collaborator permissions on the chart.
        staff_permissions: Staff permissions usable on the chart.
    """

    is_owner: bool
    chart_permissions: list[str]
    staff_permissions: list[str]

    def staff(self, permission: str) -> bool:
        """Check a staff permission.

        Args:
            permission: Permission name.

        Returns:
            bool: Whether the viewer may use it on this chart.
        """
        return permission in self.staff_permissions

    @property
    def manages_visibility(self) -> bool:
        """Whether the viewer changes visibility as the owner rather than as staff.

        Returns:
            bool: True for the owner and collaborators with the visibility permission.
        """
        return self.is_owner or "visibility" in self.chart_permissions


class ChartDetails(Chart):
    """A chart with the viewer's permissions.

    Attributes:
        viewer: The viewer's permissions.
    """

    viewer: ChartViewer


class ResourceTag(BackendModel):
    """Display text or an icon carried by a resource tag."""

    title: str | None = None
    icon: str | None = None


class Resource(BackendModel):
    """An engine, skin, particle or effect from the backend.

    Attributes:
        kind: engine, skin, particle or effect.
        name: Sonolus item name, unique within the kind.
        official: Whether it's one of ours, which our defaults and filters use.
        version: Sonolus item version.
        title: Title.
        subtitle: Subtitle.
        description: Description.
        author: Credit, or the owner as ``username#handle``.
        thumbnail: Thumbnail image.
        files: The other files keyed by Sonolus item field.
        settings: Kind-specific settings, only official ones have any set.
        is_own: Whether the player owns it, only filled in on the details of one resource.
    """

    kind: str
    name: str
    official: bool
    version: int
    title: str
    subtitle: str
    description: str
    author: str
    thumbnail: FileRef
    files: dict[str, FileRef]
    settings: dict[str, Any] = {}
    tags: list[ResourceTag]
    aliases: list[str]
    is_own: bool = False


class Page(BackendModel, Generic[ItemT]):
    """One page of a listing.

    Attributes:
        items: Items on the page.
        page: Zero-based page number.
        page_count: Total number of pages.
    """

    items: list[ItemT]
    page: int
    page_count: int


class CommentQuote(BackendModel):
    """The comment a reply answers.

    Attributes:
        id: Comment id.
        author: Its author, None when the account is gone.
        content: Text, None when deleted and the viewer can't moderate.
        deleted: Whether it was deleted.
        blocked: Whether the viewer blocked its author.
    """

    id: int
    author: AccountSummary | None = None
    content: str | None = None
    deleted: bool
    blocked: bool


class Comment(BackendModel):
    """A comment.

    Attributes:
        id: Comment id.
        author: Commenting account.
        content: Text, None when deleted and the viewer can't moderate.
        deleted: Whether the comment was deleted.
        is_own: Whether the viewer wrote it.
        blocked: Whether the viewer blocked its author.
        reply_to: The comment it answers, None when it isn't a reply or that comment is gone.
        created_at: Posting time.
    """

    id: int
    author: TaggedAccount | None = None
    content: str | None = None
    deleted: bool
    is_own: bool
    blocked: bool
    reply_to: CommentQuote | None = None
    created_at: datetime


class CommentPage(Page[Comment]):
    """A page of comments.

    Attributes:
        can_moderate: Whether the viewer may delete any comment.
    """

    can_moderate: bool


class CommentLocation(BackendModel):
    """A comment and the page of its chart's comment list it's on.

    Attributes:
        comment: The comment.
        page: Zero-based page.
    """

    comment: Comment
    page: int


class ChartNotificationSettings(BackendModel):
    """Which notifications about one chart the account gets.

    Attributes:
        notifications: Template to whether it's sent for this chart.
    """

    notifications: dict[str, bool]


class ReplayFiles(BackendModel):
    """A record's replay files.

    Attributes:
        data: Gzipped replay data.
        configuration: Gzipped replay configuration.
    """

    data: FileRef
    configuration: FileRef


class LeaderboardRecord(BackendModel):
    """A leaderboard record.

    Attributes:
        id: Record id.
        chart_id: Chart id.
        submitter: Submitting account.
        display_name: Name shown on the leaderboard.
        engine: Engine name.
        grade: Result grade.
        perfect: Perfect judgments.
        great: Great judgments.
        good: Good judgments.
        miss: Misses.
        arcade_score: Arcade score.
        accuracy_score: Accuracy score.
        speed: Playback speed, None for 1.0.
        replay: Replay files.
        is_own: Whether the viewer submitted it.
        created_at: Submission time.
    """

    id: int
    chart_id: str
    submitter: TaggedAccount | None = None
    display_name: str
    engine: str
    grade: str
    perfect: int
    great: int
    good: int
    miss: int
    arcade_score: int
    accuracy_score: int
    speed: float | None = None
    replay: ReplayFiles
    is_own: bool
    created_at: datetime


class LeaderboardPage(Page[LeaderboardRecord]):
    """A page of a chart's leaderboard.

    Attributes:
        can_moderate: Whether the viewer may delete any record.
    """

    can_moderate: bool


class RecordDetails(BackendModel):
    """A record with its chart.

    Attributes:
        record: The record.
        chart: The chart.
        can_delete: Whether the viewer may delete it.
    """

    record: LeaderboardRecord
    chart: Chart
    can_delete: bool


class GlobalRecord(BackendModel):
    """A record in a global listing.

    Attributes:
        record: The record.
        chart: The chart.
    """

    record: LeaderboardRecord
    chart: Chart


class Notification(BackendModel):
    """A notification: a template this server renders from its params, or custom text from staff.

    Attributes:
        id: Notification id.
        template: Template key, None for a custom notification.
        params: Values the template fills in.
        severity: critical, important, moderate or informational.
        title: Custom title, None for a template notification.
        content: Custom body text, absent in listings and for template notifications.
        is_read: Whether it was read.
        created_at: Sending time.
    """

    id: int
    template: str | None = None
    params: dict[str, Any] = {}
    severity: str
    title: str | None = None
    content: str | None = None
    is_read: bool
    created_at: datetime


class NotificationPage(Page[Notification]):
    """A page of notifications.

    Attributes:
        total: Notifications in total, counted in the same snapshot as the items.
        unread_count: Unread notifications in total.
        unread_critical: Unread critical notifications.
    """

    total: int
    unread_count: int
    unread_critical: int = 0


class Me(BackendModel):
    """The logged-in account.

    Attributes:
        account: Public profile.
        unread_notifications: Unread notifications.
        unread_critical_notifications: Unread critical notifications, which block the server.
    """

    account: PublicAccount
    unread_notifications: int
    unread_critical_notifications: int = 0


class ProfileViewer(BackendModel):
    """How the logged-in viewer relates to a profile.

    Attributes:
        following: Whether the viewer follows the account.
        notify: Whether the viewer hears about its new charts.
        blocked: Whether the viewer blocked the account.
    """

    following: bool
    notify: bool
    blocked: bool


class Profile(BackendModel):
    """A public profile with its most liked charts.

    Attributes:
        account: Public profile.
        charts: Most liked public charts it owns.
        collaborations: Most liked public charts crediting it as a collaborator.
        viewer: The viewer's follow and block state, None when logged out or on their own profile.
    """

    account: PublicAccount
    charts: list[Chart]
    collaborations: list[Chart]
    viewer: ProfileViewer | None = None


class FollowEntry(BackendModel):
    """An account in a follower, following or block list.

    Attributes:
        account: The account.
        created_at: When the follow or block started.
    """

    account: TaggedAccount
    created_at: datetime


class PendingInvite(BackendModel):
    """A collaboration invite the player hasn't answered yet.

    Attributes:
        id: Invite id.
        chart_id: Chart id.
    """

    id: str
    chart_id: str


class PendingOffer(BackendModel):
    """An ownership offer the player hasn't answered yet.

    Attributes:
        chart_id: Chart id.
    """

    chart_id: str


class NewSession(BackendModel):
    """A freshly created session.

    Attributes:
        session: Bearer token.
        expires_at: Expiry time.
    """

    session: str
    expires_at: datetime


class ServedPromotion(BackendModel):
    """A promotion picked for the viewer.

    Attributes:
        chart: The promoted chart.
        view_code: Code to send when the viewer opens it.
    """

    chart: Chart
    view_code: str


class PromotionServe(BackendModel):
    """Result of asking for a promotion.

    Attributes:
        promotion: The promotion, or None when none is shown.
    """

    promotion: ServedPromotion | None = None


class ReplaySaved(BackendModel):
    """Outcome of a replay submission.

    Attributes:
        status: ``ok`` or ``unchanged``.
    """

    status: str
