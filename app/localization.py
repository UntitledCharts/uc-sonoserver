import json
from pathlib import Path
from typing import Any

from app.backend.models import OfficialTag

SUPPORTED_LOCALES = (
    "el",
    "en",
    "es",
    "fr",
    "id",
    "it",
    "ja",
    "ko",
    "ru",
    "tr",
    "pt",
    "zh-cn",
    "zh-TW",
    "vi",
    "tl",
)

LOCALE_ALIASES = {"zhs": "zh-cn", "zht": "zh-TW"}
# requested codes match whatever their case, then read the locale file's own spelling
CANONICAL_LOCALES = {code.lower(): code for code in SUPPORTED_LOCALES}


class _Group:
    """Nested group of locale texts with a per-key English fallback.

    Attributes:
        _data: Whole mapping of the locale.
        _default: Whole English mapping used as the fallback.
        _path: Keys leading from the root mapping to this group.
    """

    def __init__(
        self, data: dict[str, Any], default: dict[str, Any], path: tuple[str, ...]
    ) -> None:
        """Create a group view.

        Args:
            data: Whole mapping of the locale.
            default: Whole English mapping used as the fallback.
            path: Keys leading from the root mapping to this group.
        """
        self._data = data
        self._default = default
        self._path = path

    @staticmethod
    def _lookup(mapping: dict[str, Any], path: tuple[str, ...], key: str) -> Any:
        """Read a key below a group path, raising KeyError when any part is missing.

        Args:
            mapping: Root mapping.
            path: Group keys.
            key: Text key.

        Returns:
            Any: The stored value.
        """
        node: Any = mapping
        for part in path:
            node = node[part]
        return node[key]

    def _get(self, key: str) -> str:
        """Read a text, falling back to English when the locale lacks it.

        Args:
            key: Text key.

        Returns:
            str: The text.
        """
        try:
            return self._lookup(self._data, self._path, key)
        except KeyError:
            return self._lookup(self._default, self._path, key)


class LeaderboardTexts(_Group):
    """Texts of the ``leaderboard`` group.

    Attributes:
        _data: Whole mapping of the locale.
        _default: Whole English mapping used as the fallback.
        _path: Keys leading to this group.
    """

    @property
    def YOU_ARE_BANNED(self) -> str:
        """The ``YOU_ARE_BANNED`` text.

        Returns:
            str: The localized text.
        """
        return self._get("YOU_ARE_BANNED")

    @property
    def ARCADE_SCORE_SPEED(self) -> str:
        """The ``ARCADE_SCORE_SPEED`` text.

        Returns:
            str: The localized text.
        """
        return self._get("ARCADE_SCORE_SPEED")

    @property
    def ACCURACY_SCORE(self) -> str:
        """The ``ACCURACY_SCORE`` text.

        Returns:
            str: The localized text.
        """
        return self._get("ACCURACY_SCORE")

    @property
    def ARCADE_SCORE_NO_SPEED(self) -> str:
        """The ``ARCADE_SCORE_NO_SPEED`` text.

        Returns:
            str: The localized text.
        """
        return self._get("ARCADE_SCORE_NO_SPEED")

    @property
    def RANK_MATCH(self) -> str:
        """The ``RANK_MATCH`` text.

        Returns:
            str: The localized text.
        """
        return self._get("RANK_MATCH")

    @property
    def LEAST_COMBO_BREAKS(self) -> str:
        """The ``LEAST_COMBO_BREAKS`` text.

        Returns:
            str: The localized text.
        """
        return self._get("LEAST_COMBO_BREAKS")

    @property
    def LEAST_MISSES(self) -> str:
        """The ``LEAST_MISSES`` text.

        Returns:
            str: The localized text.
        """
        return self._get("LEAST_MISSES")

    @property
    def PERFECT(self) -> str:
        """The ``PERFECT`` text.

        Returns:
            str: The localized text.
        """
        return self._get("PERFECT")

    def BAD_ENGINE(self, engine_name: str) -> str:
        """The ``BAD_ENGINE`` text with its placeholders filled.

        Args:
            engine_name: Engine name.

        Returns:
            str: The localized text.
        """
        return self._get("BAD_ENGINE").format(engine_name=engine_name)


class PlaylistTexts(_Group):
    """Texts of the ``playlist`` group.

    Attributes:
        _data: Whole mapping of the locale.
        _default: Whole English mapping used as the fallback.
        _path: Keys leading to this group.
    """

    @property
    def UPLOADED(self) -> str:
        """The ``UPLOADED`` text.

        Returns:
            str: The localized text.
        """
        return self._get("UPLOADED")

    @property
    def UPLOADEDSUB(self) -> str:
        """The ``UPLOADEDSUB`` text.

        Returns:
            str: The localized text.
        """
        return self._get("UPLOADEDSUB")


class BackgroundTexts(_Group):
    """Texts of the ``background`` group.

    Attributes:
        _data: Whole mapping of the locale.
        _default: Whole English mapping used as the fallback.
        _path: Keys leading to this group.
    """

    @property
    def UPLOADED(self) -> str:
        """The ``UPLOADED`` text.

        Returns:
            str: The localized text.
        """
        return self._get("UPLOADED")

    @property
    def USEBACKGROUNDDESC(self) -> str:
        """The ``USEBACKGROUNDDESC`` text.

        Returns:
            str: The localized text.
        """
        return self._get("USEBACKGROUNDDESC")

    @property
    def USEBACKGROUND(self) -> str:
        """The ``USEBACKGROUND`` text.

        Returns:
            str: The localized text.
        """
        return self._get("USEBACKGROUND")

    @property
    def V1(self) -> str:
        """The ``V1`` text.

        Returns:
            str: The localized text.
        """
        return self._get("V1")

    @property
    def V3(self) -> str:
        """The ``V3`` text.

        Returns:
            str: The localized text.
        """
        return self._get("V3")

    @property
    def DEF_OR_V1(self) -> str:
        """The ``DEF_OR_V1`` text.

        Returns:
            str: The localized text.
        """
        return self._get("DEF_OR_V1")

    @property
    def DEF_OR_V3(self) -> str:
        """The ``DEF_OR_V3`` text.

        Returns:
            str: The localized text.
        """
        return self._get("DEF_OR_V3")

    @property
    def BACKGROUNDSELECT(self) -> str:
        """The ``BACKGROUNDSELECT`` text.

        Returns:
            str: The localized text.
        """
        return self._get("BACKGROUNDSELECT")

    @property
    def BACKGROUNDSELECTSUB(self) -> str:
        """The ``BACKGROUNDSELECTSUB`` text.

        Returns:
            str: The localized text.
        """
        return self._get("BACKGROUNDSELECTSUB")


class SearchTexts(_Group):
    """Texts of the ``search`` group.

    Attributes:
        _data: Whole mapping of the locale.
        _default: Whole English mapping used as the fallback.
        _path: Keys leading to this group.
    """

    def FILTERS(self, page: int, max_page: int) -> str:
        """The ``FILTERS`` text with its placeholders filled.

        Args:
            page: Page number.
            max_page: Page count.

        Returns:
            str: The localized text.
        """
        return self._get("FILTERS").format(page=f"{page:,}", pageCount=f"{max_page:,}")

    @property
    def ONLY_FOLLOWING(self) -> str:
        """The ``ONLY_FOLLOWING`` text.

        Returns:
            str: The localized text.
        """
        return self._get("ONLY_FOLLOWING")

    @property
    def OWNERSHIP(self) -> str:
        """The ``OWNERSHIP`` text.

        Returns:
            str: The localized text.
        """
        return self._get("OWNERSHIP")

    @property
    def OWNERSHIP_MINE(self) -> str:
        """The ``OWNERSHIP_MINE`` text.

        Returns:
            str: The localized text.
        """
        return self._get("OWNERSHIP_MINE")

    @property
    def OWNERSHIP_SHARED(self) -> str:
        """The ``OWNERSHIP_SHARED`` text.

        Returns:
            str: The localized text.
        """
        return self._get("OWNERSHIP_SHARED")

    @property
    def VISIBILITY(self) -> str:
        """The ``VISIBILITY`` text.

        Returns:
            str: The localized text.
        """
        return self._get("VISIBILITY")

    @property
    def VISIBILITY_ALL(self) -> str:
        """The ``VISIBILITY_ALL`` text.

        Returns:
            str: The localized text.
        """
        return self._get("VISIBILITY_ALL")

    @property
    def VISIBILITY_PUBLIC(self) -> str:
        """The ``VISIBILITY_PUBLIC`` text.

        Returns:
            str: The localized text.
        """
        return self._get("VISIBILITY_PUBLIC")

    @property
    def VISIBILITY_UNLISTED(self) -> str:
        """The ``VISIBILITY_UNLISTED`` text.

        Returns:
            str: The localized text.
        """
        return self._get("VISIBILITY_UNLISTED")

    @property
    def VISIBILITY_PRIVATE(self) -> str:
        """The ``VISIBILITY_PRIVATE`` text.

        Returns:
            str: The localized text.
        """
        return self._get("VISIBILITY_PRIVATE")

    @property
    def ADVANCED_SEARCH(self) -> str:
        """The ``ADVANCED_SEARCH`` text.

        Returns:
            str: The localized text.
        """
        return self._get("ADVANCED_SEARCH")

    @property
    def MIN_RATING(self) -> str:
        """The ``MIN_RATING`` text.

        Returns:
            str: The localized text.
        """
        return self._get("MIN_RATING")

    @property
    def MAX_RATING(self) -> str:
        """The ``MAX_RATING`` text.

        Returns:
            str: The localized text.
        """
        return self._get("MAX_RATING")

    @property
    def TITLE_CONTAINS(self) -> str:
        """The ``TITLE_CONTAINS`` text.

        Returns:
            str: The localized text.
        """
        return self._get("TITLE_CONTAINS")

    @property
    def DESCRIPTION_CONTAINS(self) -> str:
        """The ``DESCRIPTION_CONTAINS`` text.

        Returns:
            str: The localized text.
        """
        return self._get("DESCRIPTION_CONTAINS")

    @property
    def ARTISTS_CONTAINS(self) -> str:
        """The ``ARTISTS_CONTAINS`` text.

        Returns:
            str: The localized text.
        """
        return self._get("ARTISTS_CONTAINS")

    @property
    def CHARTER_CONTAINS(self) -> str:
        """The ``CHARTER_CONTAINS`` text.

        Returns:
            str: The localized text.
        """
        return self._get("CHARTER_CONTAINS")

    @property
    def ONLY_LEVELS_I_LIKED(self) -> str:
        """The ``ONLY_LEVELS_I_LIKED`` text.

        Returns:
            str: The localized text.
        """
        return self._get("ONLY_LEVELS_I_LIKED")

    @property
    def MIN_LIKES(self) -> str:
        """The ``MIN_LIKES`` text.

        Returns:
            str: The localized text.
        """
        return self._get("MIN_LIKES")

    @property
    def MAX_LIKES(self) -> str:
        """The ``MAX_LIKES`` text.

        Returns:
            str: The localized text.
        """
        return self._get("MAX_LIKES")

    @property
    def RATED_CHARTS_DESC(self) -> str:
        """The ``RATED_CHARTS_DESC`` text.

        Returns:
            str: The localized text.
        """
        return self._get("RATED_CHARTS_DESC")

    @property
    def ONLY_LEVELS_I_COMMENTED_ON(self) -> str:
        """The ``ONLY_LEVELS_I_COMMENTED_ON`` text.

        Returns:
            str: The localized text.
        """
        return self._get("ONLY_LEVELS_I_COMMENTED_ON")

    @property
    def COMMENTS(self) -> str:
        """The ``COMMENTS`` text.

        Returns:
            str: The localized text.
        """
        return self._get("COMMENTS")

    @property
    def MIN_COMMENTS(self) -> str:
        """The ``MIN_COMMENTS`` text.

        Returns:
            str: The localized text.
        """
        return self._get("MIN_COMMENTS")

    @property
    def MAX_COMMENTS(self) -> str:
        """The ``MAX_COMMENTS`` text.

        Returns:
            str: The localized text.
        """
        return self._get("MAX_COMMENTS")

    @property
    def MUST_INCLUDE_TAGS(self) -> str:
        """The ``MUST_INCLUDE_TAGS`` text.

        Returns:
            str: The localized text.
        """
        return self._get("MUST_INCLUDE_TAGS")

    @property
    def MUST_NOT_INCLUDE_TAGS(self) -> str:
        """The ``MUST_NOT_INCLUDE_TAGS`` text.

        Returns:
            str: The localized text.
        """
        return self._get("MUST_NOT_INCLUDE_TAGS")

    @property
    def ENTER_TEXT(self) -> str:
        """The ``ENTER_TEXT`` text.

        Returns:
            str: The localized text.
        """
        return self._get("ENTER_TEXT")

    @property
    def SORT_BY(self) -> str:
        """The ``SORT_BY`` text.

        Returns:
            str: The localized text.
        """
        return self._get("SORT_BY")

    @property
    def SORT_BY_DESCRIPTION(self) -> str:
        """The ``SORT_BY_DESCRIPTION`` text.

        Returns:
            str: The localized text.
        """
        return self._get("SORT_BY_DESCRIPTION")

    @property
    def DATE_CREATED(self) -> str:
        """The ``DATE_CREATED`` text.

        Returns:
            str: The localized text.
        """
        return self._get("DATE_CREATED")

    @property
    def DATE_PUBLISHED(self) -> str:
        """The ``DATE_PUBLISHED`` text.

        Returns:
            str: The localized text.
        """
        return self._get("DATE_PUBLISHED")

    @property
    def RATING(self) -> str:
        """The ``RATING`` text.

        Returns:
            str: The localized text.
        """
        return self._get("RATING")

    @property
    def LIKES(self) -> str:
        """The ``LIKES`` text.

        Returns:
            str: The localized text.
        """
        return self._get("LIKES")

    @property
    def DECAYING_LIKES(self) -> str:
        """The ``DECAYING_LIKES`` text.

        Returns:
            str: The localized text.
        """
        return self._get("DECAYING_LIKES")

    @property
    def TITLE_A_Z(self) -> str:
        """The ``TITLE_A_Z`` text.

        Returns:
            str: The localized text.
        """
        return self._get("TITLE_A_Z")

    @property
    def SORT_ORDER(self) -> str:
        """The ``SORT_ORDER`` text.

        Returns:
            str: The localized text.
        """
        return self._get("SORT_ORDER")

    @property
    def DESCENDING(self) -> str:
        """The ``DESCENDING`` text.

        Returns:
            str: The localized text.
        """
        return self._get("DESCENDING")

    @property
    def ASCENDING(self) -> str:
        """The ``ASCENDING`` text.

        Returns:
            str: The localized text.
        """
        return self._get("ASCENDING")


class NotificationTemplateTexts(_Group):
    """Texts of the ``notification.templates`` group, a title and body per template key.

    Attributes:
        _data: Whole mapping of the locale.
        _default: Whole English mapping used as the fallback.
        _path: Keys leading to this group.
    """

    def _part(self, template: str, part: str) -> str:
        """Read one text of a template, falling back to English.

        Args:
            template: Template key.
            part: Text key inside the template.

        Returns:
            str: The text.
        """
        return _Group(self._data, self._default, (*self._path, template))._get(part)

    def title(self, template: str) -> str:
        """The title of a template.

        Args:
            template: Template key.

        Returns:
            str: The localized title, the ``unknown`` one when no locale has the template.
        """
        try:
            return self._part(template, "title")
        except KeyError:
            return self._part("unknown", "title")

    @property
    def account_banned(self) -> str:
        """The ``account_banned.body`` text.

        Returns:
            str: The localized text.
        """
        return self._part("account_banned", "body")

    @property
    def account_banned_deletion(self) -> str:
        """The ``account_banned.deletion`` text.

        Returns:
            str: The localized text.
        """
        return self._part("account_banned", "deletion")

    def chart_deleted(self, chart: str) -> str:
        """The ``chart_deleted.body`` text with its placeholders filled.

        Args:
            chart: Chart title.

        Returns:
            str: The localized text.
        """
        return self._part("chart_deleted", "body").format(chart=chart)

    def chart_visibility(self, chart: str, status: str) -> str:
        """The ``chart_visibility.body`` text with its placeholders filled.

        Args:
            chart: Chart title.
            status: New visibility, already named for the player.

        Returns:
            str: The localized text.
        """
        return self._part("chart_visibility", "body").format(chart=chart, status=status)

    @property
    def comment_deleted(self) -> str:
        """The ``comment_deleted.body`` text.

        Returns:
            str: The localized text.
        """
        return self._part("comment_deleted", "body")

    def comment_deleted_chart(self, chart: str) -> str:
        """The ``comment_deleted.chart`` text with its placeholders filled.

        Args:
            chart: Title of the chart the comment was on.

        Returns:
            str: The localized text.
        """
        return self._part("comment_deleted", "chart").format(chart=chart)

    def comment_deleted_comment(self, comment: str) -> str:
        """The ``comment_deleted.comment`` text with its placeholders filled.

        Args:
            comment: Deleted comment text.

        Returns:
            str: The localized text.
        """
        return self._part("comment_deleted", "comment").format(comment=comment)

    def replay_deleted(self, chart: str) -> str:
        """The ``replay_deleted.body`` text with its placeholders filled.

        Args:
            chart: Chart title.

        Returns:
            str: The localized text.
        """
        return self._part("replay_deleted", "body").format(chart=chart)

    def chart_metadata(self, chart: str, fields: str) -> str:
        """The ``chart_metadata.body`` text with its placeholders filled.

        Args:
            chart: Current chart title.
            fields: Changed fields, one ``- name`` line each.

        Returns:
            str: The localized text.
        """
        return self._part("chart_metadata", "body").format(chart=chart, fields=fields)

    def chart_metadata_field(self, field: str) -> str:
        """The name of a chart field from ``chart_metadata.fields``.

        Args:
            field: Field key from the backend.

        Returns:
            str: The localized name, the key itself when no locale names it.
        """
        fields = _Group(self._data, self._default, (*self._path, "chart_metadata", "fields"))
        try:
            return fields._get(field)
        except KeyError:
            return field

    def staff_pick(self, chart: str) -> str:
        """The ``staff_pick.body`` text with its placeholders filled.

        Args:
            chart: Chart title.

        Returns:
            str: The localized text.
        """
        return self._part("staff_pick", "body").format(chart=chart)

    def collaboration_invite(self, chart: str, inviter: str) -> str:
        """The ``collaboration_invite.body`` text with its placeholders filled.

        Args:
            chart: Chart title.
            inviter: Inviting account as ``username#handle``.

        Returns:
            str: The localized text.
        """
        return self._part("collaboration_invite", "body").format(chart=chart, inviter=inviter)

    def collaboration_invite_expires(self, left: str) -> str:
        """The ``collaboration_invite.expires`` text with its placeholder filled.

        Args:
            left: Time left until the invite expires, like ``7d``.

        Returns:
            str: The localized text.
        """
        return self._part("collaboration_invite", "expires").replace("{1}", left)

    def collaboration_accepted(self, chart: str, collaborator: str) -> str:
        """The ``collaboration_accepted.body`` text with its placeholders filled.

        Args:
            chart: Chart title.
            collaborator: New collaborator as ``username#handle``.

        Returns:
            str: The localized text.
        """
        return self._part("collaboration_accepted", "body").format(
            chart=chart, collaborator=collaborator
        )

    def collaboration_permissions(self, chart: str, permissions: str) -> str:
        """The ``collaboration_permissions.body`` text with its placeholders filled.

        Args:
            chart: Chart title.
            permissions: Granted permissions, one ``- name`` line each.

        Returns:
            str: The localized text.
        """
        return self._part("collaboration_permissions", "body").format(
            chart=chart, permissions=permissions
        )

    def collaboration_permission(self, permission: str) -> str:
        """The name of a collaborator permission from ``collaboration_permissions.permissions``.

        Args:
            permission: Permission key from the backend.

        Returns:
            str: The localized name, the key itself when no locale names it.
        """
        names = _Group(
            self._data, self._default, (*self._path, "collaboration_permissions", "permissions")
        )
        try:
            return names._get(permission)
        except KeyError:
            return permission

    def collaboration_removed(self, chart: str) -> str:
        """The ``collaboration_removed.body`` text with its placeholder filled.

        Args:
            chart: Chart title.

        Returns:
            str: The localized text.
        """
        return self._part("collaboration_removed", "body").format(chart=chart)

    def ownership_offer(self, chart: str, owner: str) -> str:
        """The ``ownership_offer.body`` text with its placeholders filled.

        Args:
            chart: Chart title.
            owner: Offering owner as ``username#handle``.

        Returns:
            str: The localized text.
        """
        return self._part("ownership_offer", "body").format(chart=chart, owner=owner)

    def ownership_offer_expires(self, left: str) -> str:
        """The ``ownership_offer.expires`` text with its placeholder filled.

        Args:
            left: Time left until the offer expires, like ``7d``.

        Returns:
            str: The localized text.
        """
        return self._part("ownership_offer", "expires").replace("{1}", left)

    def ownership_accepted(self, chart: str, owner: str) -> str:
        """The ``ownership_accepted.body`` text with its placeholders filled.

        Args:
            chart: Chart title.
            owner: New owner as ``username#handle``.

        Returns:
            str: The localized text.
        """
        return self._part("ownership_accepted", "body").format(chart=chart, owner=owner)

    def grouped(self, template: str, actors: str, more: int, chart: str) -> str:
        """The body of a grouped template, naming the newest people and counting the rest.

        Args:
            template: ``chart_comment``, ``comment_reply`` or ``new_follower``.
            actors: Newest people, comma-separated.
            more: People left unnamed.
            chart: Chart title, ignored by templates without one.

        Returns:
            str: The localized text.
        """
        part = "body" if more == 0 else "body_one_more" if more == 1 else "body_more"
        return self._part(template, part).format(actors=actors, more=more, chart=chart)

    def latest(self, template: str, comment: str) -> str:
        """The ``latest`` text of a comment template with the newest comment filled in.

        Args:
            template: ``chart_comment`` or ``comment_reply``.
            comment: Newest comment text.

        Returns:
            str: The localized text.
        """
        return self._part(template, "latest").format(comment=comment)

    def followed_published(self, chart: str, owner: str) -> str:
        """The ``followed_published.body`` text with its placeholders filled.

        Args:
            chart: Chart title.
            owner: Chart owner as ``username#handle``.

        Returns:
            str: The localized text.
        """
        return self._part("followed_published", "body").format(chart=chart, owner=owner)

    def followed_scheduled(self, chart: str, owner: str) -> str:
        """The ``followed_scheduled.body`` text with its placeholders filled.

        Args:
            chart: Chart title.
            owner: Chart owner as ``username#handle``.

        Returns:
            str: The localized text.
        """
        return self._part("followed_scheduled", "body").format(chart=chart, owner=owner)

    def followed_scheduled_when(self, left: str) -> str:
        """The ``followed_scheduled.when`` text with its placeholder filled.

        Args:
            left: Time left until the chart is published, like ``2d``.

        Returns:
            str: The localized text.
        """
        return self._part("followed_scheduled", "when").replace("{1}", left)

    def report(self, template: str, target: str, chart: str, resource: str) -> str:
        """The body of a report template for what was reported, with its placeholders filled.

        Args:
            template: ``report_sent``, ``report_dismissed`` or ``report_resolved``.
            target: ``chart``, ``comment``, ``replay`` or ``resource``.
            chart: Title of the chart, or of the one the comment or replay is on.
            resource: Title of the reported resource.

        Returns:
            str: The localized text.
        """
        part = target if target in ("chart", "comment", "replay", "resource") else "chart"
        return self._part(template, part).format(chart=chart, resource=resource)

    @property
    def unknown(self) -> str:
        """The ``unknown.body`` text, shown for templates this server doesn't know.

        Returns:
            str: The localized text.
        """
        return self._part("unknown", "body")


class NotificationTexts(_Group):
    """Texts of the ``notification`` group.

    Attributes:
        _data: Whole mapping of the locale.
        _default: Whole English mapping used as the fallback.
        _path: Keys leading to this group.
        templates: Notification body templates.
    """

    def __init__(
        self, data: dict[str, Any], default: dict[str, Any], path: tuple[str, ...]
    ) -> None:
        """Create the group view and its templates.

        Args:
            data: Whole mapping of the locale.
            default: Whole English mapping used as the fallback.
            path: Keys leading from the root mapping to this group.
        """
        super().__init__(data, default, path)
        self.templates = NotificationTemplateTexts(data, default, (*path, "templates"))

    def severity(self, severity: str) -> str:
        """The name of a notification severity from ``severity``.

        Args:
            severity: critical, important, moderate or informational.

        Returns:
            str: The localized name, the severity itself when no locale names it.
        """
        try:
            return _Group(self._data, self._default, (*self._path, "severity"))._get(severity)
        except KeyError:
            return severity

    @property
    def READ_STATUS(self) -> str:
        """The ``READ_STATUS`` text.

        Returns:
            str: The localized text.
        """
        return self._get("READ_STATUS")

    @property
    def UNREAD_STATUS(self) -> str:
        """The ``UNREAD_STATUS`` text.

        Returns:
            str: The localized text.
        """
        return self._get("UNREAD_STATUS")

    @property
    def NOTIFICATION(self) -> str:
        """The ``NOTIFICATION`` text.

        Returns:
            str: The localized text.
        """
        return self._get("NOTIFICATION")

    @property
    def NOTIFICATION_DESC_UNREAD(self) -> str:
        """The ``NOTIFICATION_DESC_UNREAD`` text.

        Returns:
            str: The localized text.
        """
        return self._get("NOTIFICATION_DESC_UNREAD")

    @property
    def NOTIFICATION_DESC(self) -> str:
        """The ``NOTIFICATION_DESC`` text.

        Returns:
            str: The localized text.
        """
        return self._get("NOTIFICATION_DESC")

    @property
    def UNREAD(self) -> str:
        """The ``UNREAD`` text.

        Returns:
            str: The localized text.
        """
        return self._get("UNREAD")

    @property
    def none(self) -> str:
        """The ``none`` text.

        Returns:
            str: The localized text.
        """
        return self._get("none")

    @property
    def none_past(self) -> str:
        """The ``none_past`` text.

        Returns:
            str: The localized text.
        """
        return self._get("none_past")


class SocialErrorTexts(_Group):
    """Texts of the ``social.errors`` group.

    Attributes:
        _data: Whole mapping of the locale.
        _default: Whole English mapping used as the fallback.
        _path: Keys leading to this group.
    """

    @property
    def comment_blocked(self) -> str:
        """The ``comment_blocked`` text.

        Returns:
            str: The localized text.
        """
        return self._get("comment_blocked")

    @property
    def follow_blocked(self) -> str:
        """The ``follow_blocked`` text.

        Returns:
            str: The localized text.
        """
        return self._get("follow_blocked")

    @property
    def follow_self(self) -> str:
        """The ``follow_self`` text.

        Returns:
            str: The localized text.
        """
        return self._get("follow_self")

    @property
    def block_self(self) -> str:
        """The ``block_self`` text.

        Returns:
            str: The localized text.
        """
        return self._get("block_self")

    @property
    def invite_gone(self) -> str:
        """The ``invite_gone`` text.

        Returns:
            str: The localized text.
        """
        return self._get("invite_gone")

    @property
    def offer_gone(self) -> str:
        """The ``offer_gone`` text.

        Returns:
            str: The localized text.
        """
        return self._get("offer_gone")

    def follow_limit(self, limit: int) -> str:
        """The ``follow_limit`` text with its placeholder filled.

        Args:
            limit: Most accounts one may follow.

        Returns:
            str: The localized text.
        """
        return self._get("follow_limit").format(limit=limit)

    @property
    def not_following(self) -> str:
        """The ``not_following`` text.

        Returns:
            str: The localized text.
        """
        return self._get("not_following")

    def block_limit(self, limit: int) -> str:
        """The ``block_limit`` text with its placeholder filled.

        Args:
            limit: Most accounts one may block.

        Returns:
            str: The localized text.
        """
        return self._get("block_limit").format(limit=limit)


class SocialTexts(_Group):
    """Texts of the ``social`` group: follows, blocks, replies and collaboration.

    Attributes:
        _data: Whole mapping of the locale.
        _default: Whole English mapping used as the fallback.
        _path: Keys leading to this group.
        errors: Error texts of social actions.
    """

    def __init__(
        self, data: dict[str, Any], default: dict[str, Any], path: tuple[str, ...]
    ) -> None:
        """Create the group view and its error texts.

        Args:
            data: Whole mapping of the locale.
            default: Whole English mapping used as the fallback.
            path: Keys leading from the root mapping to this group.
        """
        super().__init__(data, default, path)
        self.errors = SocialErrorTexts(data, default, (*path, "errors"))

    @property
    def FOLLOWERS(self) -> str:
        """The ``FOLLOWERS`` text.

        Returns:
            str: The localized text.
        """
        return self._get("FOLLOWERS")

    @property
    def BLOCKED(self) -> str:
        """The ``BLOCKED`` text.

        Returns:
            str: The localized text.
        """
        return self._get("BLOCKED")

    @property
    def block(self) -> str:
        """The ``block`` text.

        Returns:
            str: The localized text.
        """
        return self._get("block")

    @property
    def unblock(self) -> str:
        """The ``unblock`` text.

        Returns:
            str: The localized text.
        """
        return self._get("unblock")

    @property
    def block_desc(self) -> str:
        """The ``block_desc`` text.

        Returns:
            str: The localized text.
        """
        return self._get("block_desc")

    @property
    def blocked_comment(self) -> str:
        """The ``blocked_comment`` text.

        Returns:
            str: The localized text.
        """
        return self._get("blocked_comment")

    @property
    def quote_deleted(self) -> str:
        """The ``quote_deleted`` text.

        Returns:
            str: The localized text.
        """
        return self._get("quote_deleted")

    @property
    def quote_blocked(self) -> str:
        """The ``quote_blocked`` text.

        Returns:
            str: The localized text.
        """
        return self._get("quote_blocked")

    @property
    def go_to_quote(self) -> str:
        """The ``go_to_quote`` text.

        Returns:
            str: The localized text.
        """
        return self._get("go_to_quote")

    @property
    def following_desc(self) -> str:
        """The ``following_desc`` text.

        Returns:
            str: The localized text.
        """
        return self._get("following_desc")

    @property
    def shared(self) -> str:
        """The ``shared`` text.

        Returns:
            str: The localized text.
        """
        return self._get("shared")

    @property
    def chart_notifications_desc(self) -> str:
        """The ``chart_notifications_desc`` text.

        Returns:
            str: The localized text.
        """
        return self._get("chart_notifications_desc")

    def follow_counts(self, followers: int, following: int) -> str:
        """The ``follow_counts`` text with its placeholders filled.

        Args:
            followers: Accounts following the profile.
            following: Accounts the profile follows.

        Returns:
            str: The localized text.
        """
        return self._get("follow_counts").format(followers=followers, following=following)

    def subscribe_desc(self, name: str) -> str:
        """The ``subscribe_desc`` text with its placeholder filled.

        Args:
            name: Account name.

        Returns:
            str: The localized text.
        """
        return self._get("subscribe_desc").format(name=name)

    def unsubscribe_desc(self, name: str) -> str:
        """The ``unsubscribe_desc`` text with its placeholder filled.

        Args:
            name: Account name.

        Returns:
            str: The localized text.
        """
        return self._get("unsubscribe_desc").format(name=name)

    def collaborators(self, names: str) -> str:
        """The ``collaborators`` text with its placeholder filled.

        Args:
            names: Credited collaborators, comma-separated.

        Returns:
            str: The localized text.
        """
        return self._get("collaborators").format(names=names)

    def chart_notification(self, template: str) -> str:
        """The name of a per-chart notification toggle from ``chart_notifications``.

        Args:
            template: Notification template key.

        Returns:
            str: The localized name, the key itself when no locale names it.
        """
        names = _Group(self._data, self._default, (*self._path, "chart_notifications"))
        try:
            return names._get(template)
        except KeyError:
            return template


class Loc(_Group):
    """Every text of one locale, falling back to English per key.

    Attributes:
        _data: Whole mapping of the locale.
        _default: Whole English mapping used as the fallback.
        _path: Empty, the root group.
        search: Search form texts.
        playlist: Playlist texts.
        background: Background texts.
        notification: Notification texts.
        leaderboards: Leaderboard texts.
        social: Follow, block, reply and collaboration texts.
    """

    def __init__(self, data: dict[str, Any], default: dict[str, Any]) -> None:
        """Create the locale and its groups.

        Args:
            data: Mapping read from the locale file.
            default: English mapping used as the fallback, empty for English itself.
        """
        super().__init__(data, default, ())
        self.search = SearchTexts(data, default, ("search",))
        self.playlist = PlaylistTexts(data, default, ("playlist",))
        self.background = BackgroundTexts(data, default, ("background",))
        self.notification = NotificationTexts(data, default, ("notification",))
        self.leaderboards = LeaderboardTexts(data, default, ("leaderboard",))
        self.social = SocialTexts(data, default, ("social",))

    @property
    def data(self) -> dict[str, Any]:
        """The raw mapping read from the locale file.

        Returns:
            dict[str, Any]: The mapping.
        """
        return self._data

    def _lines(self, key: str) -> list[str]:
        """Read a list of lines, falling back to English.

        Args:
            key: Text key.

        Returns:
            list[str]: The lines.
        """
        try:
            return self._data[key]
        except KeyError:
            return self._default[key]

    def invalid_page_plural(self, page: int, max_page: int) -> str:
        """The ``invalid_page_plural`` text with its placeholders filled.

        Args:
            page: Page number.
            max_page: Page count.

        Returns:
            str: The localized text.
        """
        return self._get("invalid_page_plural").format(page=f"{page:,}", max_page=f"{max_page:,}")

    def invalid_page_singular(self, page: int, max_page: int) -> str:
        """The ``invalid_page_singular`` text with its placeholders filled.

        Args:
            page: Page number.
            max_page: Page count.

        Returns:
            str: The localized text.
        """
        return self._get("invalid_page_singular").format(page=f"{page:,}", max_page=f"{max_page:,}")

    @property
    def not_mod(self) -> str:
        """The ``not_mod`` text.

        Returns:
            str: The localized text.
        """
        return self._get("not_mod")

    @property
    def not_mod_or_owner(self) -> str:
        """The ``not_mod_or_owner`` text.

        Returns:
            str: The localized text.
        """
        return self._get("not_mod_or_owner")

    @property
    def is_mod(self) -> str:
        """The ``is_mod`` text.

        Returns:
            str: The localized text.
        """
        return self._get("is_mod")

    @property
    def not_admin(self) -> str:
        """The ``not_admin`` text.

        Returns:
            str: The localized text.
        """
        return self._get("not_admin")

    @property
    def is_admin(self) -> str:
        """The ``is_admin`` text.

        Returns:
            str: The localized text.
        """
        return self._get("is_admin")

    @property
    def not_admin_or_owner(self) -> str:
        """The ``not_admin_or_owner`` text.

        Returns:
            str: The localized text.
        """
        return self._get("not_admin_or_owner")

    @property
    def staff_pick(self) -> str:
        """The ``staff_pick`` text.

        Returns:
            str: The localized text.
        """
        return self._get("staff_pick")

    @property
    def off(self) -> str:
        """The ``off`` text.

        Returns:
            str: The localized text.
        """
        return self._get("off")

    @property
    def other(self) -> str:
        """The ``other`` text.

        Returns:
            str: The localized text.
        """
        return self._get("other")

    @property
    def resources_community(self) -> str:
        """The ``resources_community`` text, naming the resources accounts uploaded.

        Returns:
            str: The localized text.
        """
        return self._get("resources_community")

    @property
    def on(self) -> str:
        """The ``on`` text.

        Returns:
            str: The localized text.
        """
        return self._get("on")

    def like(self, num: int) -> str:
        """The ``like`` text with its placeholders filled.

        Args:
            num: Count.

        Returns:
            str: The localized text.
        """
        return self._get("like").format(num=f"{num:,}")

    def unlike(self, num: int) -> str:
        """The ``unlike`` text with its placeholders filled.

        Args:
            num: Count.

        Returns:
            str: The localized text.
        """
        return self._get("unlike").format(num=f"{num:,}")

    def notifications_singular(self, num: int) -> str:
        """The ``notifications_singular`` text with its placeholders filled.

        Args:
            num: Count.

        Returns:
            str: The localized text.
        """
        return self._get("notifications_singular").format(num=f"{num:,}")

    def notifications_plural(self, num: int) -> str:
        """The ``notifications_plural`` text with its placeholders filled.

        Args:
            num: Count.

        Returns:
            str: The localized text.
        """
        return self._get("notifications_plural").format(num=f"{num:,}")

    def unread_notifications_singular(self, num: int) -> str:
        """The ``unread_notifications_singular`` text with its placeholders filled.

        Args:
            num: Count.

        Returns:
            str: The localized text.
        """
        return self._get("unread_notifications_singular").format(num=f"{num:,}")

    def unread_notifications_plural(self, num: int) -> str:
        """The ``unread_notifications_plural`` text with its placeholders filled.

        Args:
            num: Count.

        Returns:
            str: The localized text.
        """
        return self._get("unread_notifications_plural").format(num=f"{num:,}")

    @property
    def find_in_playlists(self) -> str:
        """The ``find_in_playlists`` text.

        Returns:
            str: The localized text.
        """
        return self._get("find_in_playlists")

    @property
    def staff_pick_desc(self) -> str:
        """The ``staff_pick_desc`` text.

        Returns:
            str: The localized text.
        """
        return self._get("staff_pick_desc")

    @property
    def random_unrated_desc(self) -> str:
        """The ``random_unrated_desc`` text.

        Returns:
            str: The localized text.
        """
        return self._get("random_unrated_desc")

    @property
    def rated_charts(self) -> str:
        """The ``rated_charts`` text.

        Returns:
            str: The localized text.
        """
        return self._get("rated_charts")

    @property
    def rated_charts_desc(self) -> str:
        """The ``rated_charts_desc`` text.

        Returns:
            str: The localized text.
        """
        return self._get("rated_charts_desc")

    @property
    def rated_unrated(self) -> str:
        """The ``rated_unrated`` text.

        Returns:
            str: The localized text.
        """
        return self._get("rated_unrated")

    @property
    def spotlight(self) -> str:
        """The ``spotlight`` text.

        Returns:
            str: The localized text.
        """
        return self._get("spotlight")

    @property
    def staff_pick_notice(self) -> str:
        """The ``staff_pick_notice`` text.

        Returns:
            str: The localized text.
        """
        return self._get("staff_pick_notice")

    @property
    def staff_pick_confirm(self) -> str:
        """The ``staff_pick_confirm`` text.

        Returns:
            str: The localized text.
        """
        return self._get("staff_pick_confirm")

    def spotlight_nominate(self, count: int, needed: int) -> str:
        """The ``spotlight_nominate`` text with its placeholders filled.

        Args:
            count: Nominations so far.
            needed: Nominations it takes.

        Returns:
            str: The localized text.
        """
        return self._get("spotlight_nominate").format(count=count, needed=needed)

    def spotlight_withdraw(self, count: int, needed: int) -> str:
        """The ``spotlight_withdraw`` text with its placeholders filled.

        Args:
            count: Nominations so far.
            needed: Nominations it takes.

        Returns:
            str: The localized text.
        """
        return self._get("spotlight_withdraw").format(count=count, needed=needed)

    def spotlight_removal_nominate(self, count: int, needed: int) -> str:
        """The ``spotlight_removal_nominate`` text with its placeholders filled.

        Args:
            count: Nominations so far.
            needed: Nominations it takes.

        Returns:
            str: The localized text.
        """
        return self._get("spotlight_removal_nominate").format(count=count, needed=needed)

    def spotlight_removal_withdraw(self, count: int, needed: int) -> str:
        """The ``spotlight_removal_withdraw`` text with its placeholders filled.

        Args:
            count: Nominations so far.
            needed: Nominations it takes.

        Returns:
            str: The localized text.
        """
        return self._get("spotlight_removal_withdraw").format(count=count, needed=needed)

    @property
    def spotlight_force(self) -> str:
        """The ``spotlight_force`` text.

        Returns:
            str: The localized text.
        """
        return self._get("spotlight_force")

    @property
    def spotlight_force_revoke(self) -> str:
        """The ``spotlight_force_revoke`` text.

        Returns:
            str: The localized text.
        """
        return self._get("spotlight_force_revoke")

    @property
    def staff_pick_add(self) -> str:
        """The ``staff_pick_add`` text.

        Returns:
            str: The localized text.
        """
        return self._get("staff_pick_add")

    @property
    def staff_pick_remove(self) -> str:
        """The ``staff_pick_remove`` text.

        Returns:
            str: The localized text.
        """
        return self._get("staff_pick_remove")

    @property
    def undelete(self) -> str:
        """The ``undelete`` text.

        Returns:
            str: The localized text.
        """
        return self._get("undelete")

    @property
    def promoted(self) -> str:
        """The ``promoted`` text.

        Returns:
            str: The localized text.
        """
        return self._get("promoted")

    @property
    def make_public(self) -> str:
        """The ``make_public`` text.

        Returns:
            str: The localized text.
        """
        return self._get("make_public")

    @property
    def make_public_confirm_finished(self) -> str:
        """The ``make_public_confirm_finished`` text.

        Returns:
            str: The localized text.
        """
        return self._get("make_public_confirm_finished")

    @property
    def make_public_confirm_jacket(self) -> str:
        """The ``make_public_confirm_jacket`` text.

        Returns:
            str: The localized text.
        """
        return self._get("make_public_confirm_jacket")

    @property
    def make_public_confirm_title(self) -> str:
        """The ``make_public_confirm_title`` text.

        Returns:
            str: The localized text.
        """
        return self._get("make_public_confirm_title")

    @property
    def make_public_confirm_joke(self) -> str:
        """The ``make_public_confirm_joke`` text.

        Returns:
            str: The localized text.
        """
        return self._get("make_public_confirm_joke")

    @property
    def make_public_confirm_official(self) -> str:
        """The ``make_public_confirm_official`` text.

        Returns:
            str: The localized text.
        """
        return self._get("make_public_confirm_official")

    @property
    def make_public_confirm_bpm(self) -> str:
        """The ``make_public_confirm_bpm`` text.

        Returns:
            str: The localized text.
        """
        return self._get("make_public_confirm_bpm")

    @property
    def make_public_confirm_desc(self) -> str:
        """The ``make_public_confirm_desc`` text.

        Returns:
            str: The localized text.
        """
        return self._get("make_public_confirm_desc")

    @property
    def make_public_confirm_bpm_desc(self) -> str:
        """The ``make_public_confirm_bpm_desc`` text.

        Returns:
            str: The localized text.
        """
        return self._get("make_public_confirm_bpm_desc")

    @property
    def make_public_confirm_required(self) -> str:
        """The ``make_public_confirm_required`` text.

        Returns:
            str: The localized text.
        """
        return self._get("make_public_confirm_required")

    @property
    def make_public_preview_required(self) -> str:
        """The ``make_public_preview_required`` text.

        Returns:
            str: The localized text.
        """
        return self._get("make_public_preview_required")

    @property
    def make_public_confirm_tags(self) -> str:
        """The ``make_public_confirm_tags`` text.

        Returns:
            str: The localized text.
        """
        return self._get("make_public_confirm_tags")

    @property
    def make_public_confirm_notice(self) -> str:
        """The ``make_public_confirm_notice`` text.

        Returns:
            str: The localized text.
        """
        return self._get("make_public_confirm_notice")

    @property
    def notice_option(self) -> str:
        """The ``notice_option`` text.

        Returns:
            str: The localized text.
        """
        return self._get("notice_option")

    @property
    def notice_not_public(self) -> str:
        """The ``notice_not_public`` text.

        Returns:
            str: The localized text.
        """
        return self._get("notice_not_public")

    @property
    def notice_option_desc(self) -> str:
        """The ``notice_option_desc`` text.

        Returns:
            str: The localized text.
        """
        return self._get("notice_option_desc")

    @property
    def notice_option_placeholder(self) -> str:
        """The ``notice_option_placeholder`` text.

        Returns:
            str: The localized text.
        """
        return self._get("notice_option_placeholder")

    @property
    def make_public_difficulty_required(self) -> str:
        """The ``make_public_difficulty_required`` text.

        Returns:
            str: The localized text.
        """
        return self._get("make_public_difficulty_required")

    @property
    def custom_tags(self) -> str:
        """The ``custom_tags`` text.

        Returns:
            str: The localized text.
        """
        return self._get("custom_tags")

    def tag_name(self, tag: OfficialTag) -> str:
        """The name of an official tag: Sonolus's own text when it has one, else its translation.

        Args:
            tag: The tag.

        Returns:
            str: The name, or the tag itself when no locale names it.
        """
        if tag.sonolus_server_translation:
            return tag.sonolus_server_translation
        for mapping in (self._data, self._default):
            node: Any = mapping
            for part in tag.name_key.split("."):
                node = node.get(part) if isinstance(node, dict) else None
            if isinstance(node, str):
                return node
        return tag.tag

    def make_public_chart_too_short(self, seconds: float, min_seconds: float) -> str:
        """The ``make_public_chart_too_short`` text with its placeholders filled.

        Args:
            seconds: Time of the chart's last note, in seconds.
            min_seconds: Shortest chart allowed to go public, in seconds.

        Returns:
            str: The localized text.
        """
        whole = int(seconds)
        return self._get("make_public_chart_too_short").format(
            seconds=f"{whole // 60}:{whole % 60:02d}", min_seconds=f"{min_seconds:g}"
        )

    @property
    def make_public_force(self) -> str:
        """The ``make_public_force`` text.

        Returns:
            str: The localized text.
        """
        return self._get("make_public_force")

    @property
    def ban(self) -> str:
        """The ``ban`` text.

        Returns:
            str: The localized text.
        """
        return self._get("ban")

    @property
    def unban(self) -> str:
        """The ``unban`` text.

        Returns:
            str: The localized text.
        """
        return self._get("unban")

    @property
    def ban_confirm(self) -> str:
        """The ``ban_confirm`` text.

        Returns:
            str: The localized text.
        """
        return self._get("ban_confirm")

    @property
    def ban_delete(self) -> str:
        """The ``ban_delete`` text.

        Returns:
            str: The localized text.
        """
        return self._get("ban_delete")

    @property
    def ban_delete_desc(self) -> str:
        """The ``ban_delete_desc`` text.

        Returns:
            str: The localized text.
        """
        return self._get("ban_delete_desc")

    @property
    def report_desc(self) -> str:
        """The ``report_desc`` text.

        Returns:
            str: The localized text.
        """
        return self._get("report_desc")

    @property
    def report_reason_placeholder(self) -> str:
        """The ``report_reason_placeholder`` text.

        Returns:
            str: The localized text.
        """
        return self._get("report_reason_placeholder")

    @property
    def report_explanation(self) -> str:
        """The ``report_explanation`` text.

        Returns:
            str: The localized text.
        """
        return self._get("report_explanation")

    @property
    def report_explanation_placeholder(self) -> str:
        """The ``report_explanation_placeholder`` text.

        Returns:
            str: The localized text.
        """
        return self._get("report_explanation_placeholder")

    @property
    def report_explanation_desc(self) -> str:
        """The ``report_explanation_desc`` text.

        Returns:
            str: The localized text.
        """
        return self._get("report_explanation_desc")

    @property
    def report_replay_explanation_desc(self) -> str:
        """The ``report_replay_explanation_desc`` text.

        Returns:
            str: The localized text.
        """
        return self._get("report_replay_explanation_desc")

    @property
    def report_explanation_required(self) -> str:
        """The ``report_explanation_required`` text.

        Returns:
            str: The localized text.
        """
        return self._get("report_explanation_required")

    def report_too_many(self, limit: int) -> str:
        """The ``report_too_many`` text with its placeholders filled.

        Args:
            limit: Most open reports one account may have.

        Returns:
            str: The localized text.
        """
        return self._get("report_too_many").format(limit=f"{limit:,}")

    def report_reason(self, target: str, reason: str) -> str:
        """The name of a report reason from ``report_reasons``, ``other`` sharing the generic ``other``.

        Args:
            target: ``chart`` or ``comment``.
            reason: Reason id from the backend.

        Returns:
            str: The name, or the reason id itself when no locale names it.
        """
        if reason == "other":
            return self.other
        for mapping in (self._data, self._default):
            node: Any = mapping
            for part in ("report_reasons", target, reason):
                node = node.get(part) if isinstance(node, dict) else None
            if isinstance(node, str):
                return node
        return reason

    @property
    def random_rated_chart(self) -> str:
        """The ``random_rated_chart`` text.

        Returns:
            str: The localized text.
        """
        return self._get("random_rated_chart")

    @property
    def random_unrated_chart(self) -> str:
        """The ``random_unrated_chart`` text.

        Returns:
            str: The localized text.
        """
        return self._get("random_unrated_chart")

    @property
    def mod_powers(self) -> str:
        """The ``mod_powers`` lines as a bulleted list.

        Returns:
            str: One ``- line`` per entry.
        """
        return "\n".join(f"- {line}" for line in self._lines("mod_powers"))

    @property
    def admin_powers(self) -> str:
        """The ``admin_powers`` lines as a bulleted list.

        Returns:
            str: One ``- line`` per entry.
        """
        return "\n".join(f"- {line}" for line in self._lines("admin_powers"))

    @property
    def server_description(self) -> str:
        """The ``server_description`` text.

        Returns:
            str: The localized text.
        """
        return self._get("server_description")

    def welcome(self, username: str) -> str:
        """The ``welcome`` text with its placeholders filled.

        Args:
            username: Account name.

        Returns:
            str: The localized text.
        """
        return self._get("welcome").format(username=username)

    def item_not_found(self, item: str, name: str) -> str:
        """The ``item_not_found`` text with its placeholders filled.

        Args:
            item: Item kind.
            name: Item name.

        Returns:
            str: The localized text.
        """
        return self._get("item_not_found").format(item=item, name=name)

    def item_type_not_found(self, item: str) -> str:
        """The ``item_type_not_found`` text with its placeholders filled.

        Args:
            item: Item kind.

        Returns:
            str: The localized text.
        """
        return self._get("item_type_not_found").format(item=item)

    def items_not_found(self, item: str) -> str:
        """The ``items_not_found`` text with its placeholders filled.

        Args:
            item: Item kind.

        Returns:
            str: The localized text.
        """
        return self._get("items_not_found").format(item=item)

    def items_not_found_search(self, item: str) -> str:
        """The ``items_not_found_search`` text with its placeholders filled.

        Args:
            item: Item kind.

        Returns:
            str: The localized text.
        """
        return self._get("items_not_found_search").format(item=item)

    @property
    def not_logged_in(self) -> str:
        """The ``not_logged_in`` text.

        Returns:
            str: The localized text.
        """
        return self._get("not_logged_in")

    @property
    def not_found(self) -> str:
        """The ``not_found`` text.

        Returns:
            str: The localized text.
        """
        return self._get("not_found")

    @property
    def unknown_error(self) -> str:
        """The ``unknown_error`` text.

        Returns:
            str: The localized text.
        """
        return self._get("unknown_error")

    @property
    def you(self) -> str:
        """The ``you`` text.

        Returns:
            str: The localized text.
        """
        return self._get("you")

    @property
    def uwu(self) -> str:
        """The ``uwu`` text.

        Returns:
            str: The localized text.
        """
        return self._get("uwu")

    @property
    def uwu_desc(self) -> str:
        """The ``uwu_desc`` text.

        Returns:
            str: The localized text.
        """
        return self._get("uwu_desc")

    @property
    def slightly(self) -> str:
        """The ``slightly`` text.

        Returns:
            str: The localized text.
        """
        return self._get("slightly")

    @property
    def a_lot(self) -> str:
        """The ``a_lot`` text.

        Returns:
            str: The localized text.
        """
        return self._get("a_lot")

    @property
    def extreme(self) -> str:
        """The ``extreme`` text.

        Returns:
            str: The localized text.
        """
        return self._get("extreme")

    @property
    def max_uwu(self) -> str:
        """The ``max_uwu`` text.

        Returns:
            str: The localized text.
        """
        return self._get("max_uwu")

    @property
    def invalid_constant(self) -> str:
        """The ``invalid_constant`` text.

        Returns:
            str: The localized text.
        """
        return self._get("invalid_constant")

    @property
    def rerate(self) -> str:
        """The ``rerate`` text.

        Returns:
            str: The localized text.
        """
        return self._get("rerate")

    @property
    def rerate_desc(self) -> str:
        """The ``rerate_desc`` text.

        Returns:
            str: The localized text.
        """
        return self._get("rerate_desc")

    @property
    def show_resource_buttons(self) -> str:
        """The ``show_resource_buttons`` text.

        Returns:
            str: The localized text.
        """
        return self._get("show_resource_buttons")

    @property
    def announcements(self) -> str:
        """The ``announcements`` text.

        Returns:
            str: The localized text.
        """
        return self._get("announcements")

    def time_ago(self, time_str: str) -> str:
        """The ``time_ago`` text with its placeholders filled.

        Args:
            time_str: Elapsed time like ``5m``.

        Returns:
            str: The localized text.
        """
        return self._get("time_ago").format(time_ago=time_str)

    def time_ago_not_published(self, time_str: str) -> str:
        """The ``time_ago_not_published`` text with its placeholders filled.

        Args:
            time_str: Elapsed time like ``5m``.

        Returns:
            str: The localized text.
        """
        return self._get("time_ago_not_published").format(time_ago=time_str)

    def use_website_to_upload(self, website: str) -> str:
        """The ``use_website_to_upload`` text with its placeholders filled.

        Args:
            website: Website URL.

        Returns:
            str: The localized text.
        """
        return self._get("use_website_to_upload").format(url=website)


def _merged(first: dict[str, Any], then: dict[str, Any]) -> dict[str, Any]:
    """Overlay one locale mapping on another, group by group.

    Args:
        first: Mapping whose texts win.
        then: Mapping filling in what the first lacks.

    Returns:
        dict[str, Any]: The combined mapping.
    """
    combined = dict(then)
    for key, value in first.items():
        below = combined.get(key)
        combined[key] = (
            _merged(value, below) if isinstance(value, dict) and isinstance(below, dict) else value
        )
    return combined


class LocaleManager:
    """Loads locale files and resolves Sonolus localization codes.

    Attributes:
        _directory: Folder holding ``<code>.json`` files.
        _locales: Loaded locales keyed by code.
        _english: The English locale, also the fallback for missing files.
        _chains: Locales whose missing texts come from a fallback locale, keyed by both codes.
    """

    def __init__(self, directory: Path) -> None:
        """Load English and every supported locale.

        Args:
            directory: Folder holding ``<code>.json`` files.
        """
        self._directory = directory
        self._locales: dict[str, Loc] = {}
        self._chains: dict[tuple[str, str], Loc] = {}
        self._english = self._read("en", {})
        self._locales["en"] = self._english
        for code in SUPPORTED_LOCALES:
            self.load(code)

    def _read(self, code: str, default: dict[str, Any]) -> Loc:
        """Read one locale file.

        Args:
            code: Locale code.
            default: Fallback mapping.

        Returns:
            Loc: The locale.
        """
        with (self._directory / f"{code}.json").open("r", encoding="utf-8") as handle:
            return Loc(json.load(handle), default)

    def load(self, code: str) -> Loc:
        """Return a locale, using English when its file doesn't exist.

        Args:
            code: Locale code, ``zhs`` and ``zht`` allowed.

        Returns:
            Loc: The locale.
        """
        code = LOCALE_ALIASES.get(code, code)
        if code in self._locales:
            return self._locales[code]
        try:
            loc = self._read(code, self._english.data)
        except FileNotFoundError:
            return self._english
        self._locales[code] = loc
        return loc

    @staticmethod
    def _supported(code: str | None) -> str | None:
        """Normalize a requested code, None when it isn't a supported locale.

        Args:
            code: Requested code.

        Returns:
            str | None: The supported code, or None.
        """
        if not code:
            return None
        lowered = code.lower()
        return CANONICAL_LOCALES.get(LOCALE_ALIASES.get(lowered, lowered).lower())

    def resolve(self, code: str, fallback: str | None = None) -> tuple[str, str | None]:
        """Work out which locale a request reads and which one fills in its missing texts.

        A locale this server doesn't have lacks every text, so the fallback locale stands in for it.

        Args:
            code: Requested code.
            fallback: Sonolus fallbackLocalization, None for none.

        Returns:
            tuple[str, str | None]: The locale, ``en`` when nothing requested is supported, and
                the fallback, None when English already is the next step.
        """
        primary = self._supported(code)
        second = self._supported(fallback)
        resolved = primary or second or "en"
        if second in (resolved, "en"):
            second = None
        return resolved, second

    def get_messages(self, code: str, fallback: str | None = None) -> tuple[Loc, str]:
        """Resolve a request to a locale whose missing texts come from the fallback, then English.

        Args:
            code: Requested code.
            fallback: Sonolus fallbackLocalization, None for none.

        Returns:
            tuple[Loc, str]: The locale and the normalized code of the one it reads first.
        """
        resolved, second = self.resolve(code, fallback)
        if second is None:
            return self.load(resolved), resolved
        loc = self._chains.get((resolved, second))
        if loc is None:
            loc = Loc(self.load(resolved).data, _merged(self.load(second).data, self._english.data))
            self._chains[(resolved, second)] = loc
        return loc, resolved
