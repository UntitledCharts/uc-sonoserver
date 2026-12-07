import json
import time
from collections.abc import Mapping, Sequence
from typing import Any, TypeVar
from urllib.parse import quote

import aiohttp
from pydantic import BaseModel, TypeAdapter
from yarl import URL

from app.backend.models import (
    Chart,
    ChartDetails,
    ChartNotificationSettings,
    ChartSpotlight,
    CommentLocation,
    CommentPage,
    FollowEntry,
    GlobalRecord,
    LeaderboardPage,
    Me,
    NewSession,
    Notification,
    NotificationPage,
    OfficialTag,
    Page,
    PendingInvite,
    PendingOffer,
    Profile,
    PromotionServe,
    RecordDetails,
    ReplaySaved,
    ReportReasons,
    Resource,
    SiteAssets,
    TaggedAccount,
)

ModelT = TypeVar("ModelT", bound=BaseModel)
QueryValue = str | int | float | bool
Query = Sequence[tuple[str, QueryValue]] | Mapping[str, QueryValue | None]

CHART_LIST = TypeAdapter(list[Chart])
TAG_LIST = TypeAdapter(list[OfficialTag])
TAGS_CACHE_SECONDS = 300.0
REASONS_CACHE_SECONDS = 300.0
RESOURCE_LIST = TypeAdapter(list[Resource])
RESOURCE_PAGE = TypeAdapter(Page[Resource])
RESOURCES_CACHE_SECONDS = 300.0
GLOBAL_RECORD_LIST = TypeAdapter(list[GlobalRecord])
FOLLOW_PAGE = TypeAdapter(Page[FollowEntry])
ACCOUNT_LIST = TypeAdapter(list[TaggedAccount])
INVITE_LIST = TypeAdapter(list[PendingInvite])
OFFER_LIST = TypeAdapter(list[PendingOffer])

SONOSERVER_KEY_HEADER = "X-SonoServer-Key"
VIEWER_IP_HEADER = "X-Viewer-IP"


class BackendError(Exception):
    """Error response from the chart backend.

    Attributes:
        status: HTTP status of the response.
        code: Error code such as ``error.chart.not_found``.
        params: Error parameters.
    """

    def __init__(self, status: int, code: str, params: dict[str, Any] | None = None) -> None:
        """Create a backend error.

        Args:
            status: HTTP status of the response.
            code: Error code.
            params: Error parameters.
        """
        super().__init__(f"{status} {code}")
        self.status = status
        self.code = code
        self.params = params or {}


def segment(value: str | int) -> str:
    """Percent-encode one URL path segment, dots too when the segment is only dots.

    Args:
        value: Segment value.

    Returns:
        str: The encoded segment.
    """
    encoded = quote(str(value), safe="")
    return encoded.replace(".", "%2E") if encoded in (".", "..") else encoded


def _query_pairs(query: Query | None) -> list[tuple[str, str]]:
    """Turn query values into encoded-ready string pairs, dropping None.

    Args:
        query: Query values.

    Returns:
        list[tuple[str, str]]: The pairs.
    """
    if query is None:
        return []
    items = query.items() if isinstance(query, Mapping) else query
    pairs: list[tuple[str, str]] = []
    for key, value in items:
        if value is None:
            continue
        if isinstance(value, bool):
            pairs.append((key, "true" if value else "false"))
        else:
            pairs.append((key, str(value)))
    return pairs


class BackendClient:
    """Typed calls to the chart backend over one shared session.

    Attributes:
        _http: Shared aiohttp session.
        _base_url: Backend base URL.
        _sonoserver_key: Value of the X-SonoServer-Key header.
        _tags: Official tags and when they were fetched, None before the first fetch.
        _reasons: Report reasons and when they were fetched, None before the first fetch.
    """

    def __init__(self, http: aiohttp.ClientSession, base_url: str, sonoserver_key: str) -> None:
        """Create the client.

        Args:
            http: Shared aiohttp session.
            base_url: Backend base URL without a trailing slash.
            sonoserver_key: Value of the X-SonoServer-Key header.
        """
        self._http = http
        self._base_url = base_url.rstrip("/")
        self._sonoserver_key = sonoserver_key
        self._tags: tuple[float, list[OfficialTag]] | None = None
        self._reasons: tuple[float, ReportReasons] | None = None
        self._official: tuple[float, list[Resource]] | None = None

    async def _request(
        self,
        method: str,
        path: str,
        *,
        session: str | None = None,
        query: Query | None = None,
        json_body: Any = None,
        data: bytes | aiohttp.FormData | None = None,
        headers: dict[str, str] | None = None,
        internal: bool = False,
        viewer_ip: str | None = None,
    ) -> bytes:
        """Send a request and return the body of a successful response.

        Args:
            method: HTTP method.
            path: Path with every dynamic segment already encoded.
            session: Player session forwarded as a bearer token.
            query: Query values.
            json_body: JSON body.
            data: Raw or multipart body.
            headers: Extra headers.
            internal: Send the X-SonoServer-Key header.
            viewer_ip: Player address sent as X-Viewer-IP with internal calls.

        Returns:
            bytes: Response body.
        """
        request_headers = dict(headers or {})
        if session:
            request_headers["Authorization"] = f"Bearer {session}"
        if internal:
            request_headers[SONOSERVER_KEY_HEADER] = self._sonoserver_key
            if viewer_ip:
                request_headers[VIEWER_IP_HEADER] = viewer_ip
        url = URL(self._base_url + path, encoded=True)
        async with self._http.request(
            method,
            url,
            params=_query_pairs(query) or None,
            json=json_body,
            data=data,
            headers=request_headers,
        ) as response:
            body = await response.read()
            if 200 <= response.status < 300:
                return body
            code = "error.unknown"
            params: dict[str, Any] = {}
            try:
                parsed = json.loads(body)
            except ValueError:
                parsed = None
            if isinstance(parsed, dict) and isinstance(parsed.get("error"), str):
                code = parsed["error"]
                if isinstance(parsed.get("params"), dict):
                    params = parsed["params"]
            raise BackendError(response.status, code, params)

    async def me(self, session: str | None) -> Me:
        """Return the logged-in account.

        Args:
            session: Player session.

        Returns:
            Me: The account.
        """
        body = await self._request("GET", "/v1/me", session=session)
        return Me.model_validate_json(body)

    async def chart(
        self, session: str | None, chart_id: str, preview: bool = False
    ) -> ChartDetails:
        """Return a chart with the viewer's permissions.

        Args:
            session: Player session.
            chart_id: Validated chart id.
            preview: Don't count the request as opening the chart.

        Returns:
            ChartDetails: The chart.
        """
        body = await self._request(
            "GET",
            f"/v1/charts/{segment(chart_id)}",
            session=session,
            query={"is_preview": True} if preview else None,
        )
        return ChartDetails.model_validate_json(body)

    async def assets(self) -> SiteAssets:
        """Return the shared site images.

        Returns:
            SiteAssets: The images.
        """
        return SiteAssets.model_validate_json(await self._request("GET", "/v1/assets"))

    async def list_charts(self, session: str | None, query: Query) -> Page[Chart]:
        """Search charts.

        Args:
            session: Player session.
            query: Listing filters.

        Returns:
            Page[Chart]: The page.
        """
        body = await self._request("GET", "/v1/charts", session=session, query=query)
        return Page[Chart].model_validate_json(body)

    async def random_charts(self, session: str | None, chart_tiers: str | None) -> list[Chart]:
        """Pick random public charts.

        Args:
            session: Player session.
            chart_tiers: Comma-separated staff tiers, empty for none, None for any.

        Returns:
            list[Chart]: The charts.
        """
        body = await self._request(
            "GET",
            "/v1/charts/random",
            session=session,
            query={"chart_tiers": chart_tiers},
        )
        return CHART_LIST.validate_json(body)

    async def official_tags(self) -> list[OfficialTag]:
        """List the official tags, cached for a few minutes, the stale list when a refresh fails.

        Returns:
            list[OfficialTag]: The tags, warning tags first.
        """
        if self._tags is not None and time.monotonic() - self._tags[0] < TAGS_CACHE_SECONDS:
            return self._tags[1]
        try:
            tags = TAG_LIST.validate_json(await self._request("GET", "/v1/tags"))
        except (BackendError, aiohttp.ClientError, TimeoutError, ValueError):
            if self._tags is None:
                raise
            return self._tags[1]
        self._tags = (time.monotonic(), tags)
        return tags

    async def report_reasons(self) -> ReportReasons:
        """List the report reasons, cached for a few minutes, the stale ones when a refresh fails.

        Returns:
            ReportReasons: The reason ids for charts and comments.
        """
        if (
            self._reasons is not None
            and time.monotonic() - self._reasons[0] < REASONS_CACHE_SECONDS
        ):
            return self._reasons[1]
        try:
            reasons = ReportReasons.model_validate_json(
                await self._request("GET", "/v1/reports/reasons")
            )
        except (BackendError, aiohttp.ClientError, TimeoutError, ValueError):
            if self._reasons is None:
                raise
            return self._reasons[1]
        self._reasons = (time.monotonic(), reasons)
        return reasons

    async def official_resources(self) -> list[Resource]:
        """List the official resources, cached for a few minutes, the stale list when a refresh fails.

        The same list object comes back until the cache refreshes, so callers can tell when to
        rebuild what they made from it.

        Returns:
            list[Resource]: Every official engine, skin, particle and effect.
        """
        if (
            self._official is not None
            and time.monotonic() - self._official[0] < RESOURCES_CACHE_SECONDS
        ):
            return self._official[1]
        try:
            found = RESOURCE_LIST.validate_json(
                await self._request("GET", "/v1/resources/official")
            )
        except (BackendError, aiohttp.ClientError, TimeoutError, ValueError):
            if self._official is None:
                raise
            return self._official[1]
        self._official = (time.monotonic(), found)
        return found

    async def community_resources(
        self, kind: str, page: int, keywords: str | None
    ) -> Page[Resource]:
        """List one kind of resources accounts uploaded, newest first.

        Args:
            kind: skin, particle or effect.
            page: Zero-based page.
            keywords: Substring of the title, description or author.

        Returns:
            Page[Resource]: The page.
        """
        body = await self._request(
            "GET",
            "/v1/resources",
            query={"kind": kind, "official": False, "page": page, "q": keywords or None},
        )
        return RESOURCE_PAGE.validate_json(body)

    async def resource(self, session: str | None, kind: str, name: str) -> Resource:
        """Return one resource, saying whether the player owns it.

        Args:
            session: Player session.
            kind: Resource kind.
            name: Resource name.

        Returns:
            Resource: The resource.
        """
        body = await self._request(
            "GET", f"/v1/resources/{segment(kind)}/{segment(name)}", session=session
        )
        return Resource.model_validate_json(body)

    async def report_resource(
        self, session: str | None, kind: str, name: str, reason: str | None, explanation: str | None
    ) -> None:
        """Report a community skin, particle or effect.

        Args:
            session: Player session.
            kind: Resource kind.
            name: Resource name.
            reason: Resource reason id.
            explanation: The player's own words, None for none.
        """
        await self._request(
            "POST",
            f"/v1/resources/{segment(kind)}/{segment(name)}/report",
            session=session,
            json_body={"reason": reason, "explanation": explanation},
        )

    async def download(self, url: str) -> bytes:
        """Download a stored file from its public URL.

        Args:
            url: Public URL from the backend.

        Returns:
            bytes: The file.
        """
        async with self._http.get(url) as response:
            response.raise_for_status()
            return await response.read()

    async def report_chart(
        self, session: str | None, chart_id: str, reason: str | None, explanation: str | None
    ) -> None:
        """Report a chart.

        Args:
            session: Player session.
            chart_id: Validated chart id.
            reason: Chart reason id.
            explanation: The player's own words, None for none.
        """
        await self._request(
            "POST",
            f"/v1/charts/{segment(chart_id)}/report",
            session=session,
            json_body={"reason": reason, "explanation": explanation},
        )

    async def report_comment(
        self,
        session: str | None,
        chart_id: str,
        comment_id: int,
        reason: str | None,
        explanation: str | None,
    ) -> None:
        """Report a comment.

        Args:
            session: Player session.
            chart_id: Validated chart id.
            comment_id: Comment id.
            reason: Comment reason id.
            explanation: The player's own words, None for none.
        """
        await self._request(
            "POST",
            f"/v1/charts/{segment(chart_id)}/comments/{segment(comment_id)}/report",
            session=session,
            json_body={"reason": reason, "explanation": explanation},
        )

    async def report_record(
        self, session: str | None, chart_id: str, record_id: int, explanation: str | None
    ) -> None:
        """Report a leaderboard record's replay.

        Args:
            session: Player session.
            chart_id: Validated chart id.
            record_id: Record id.
            explanation: The player's own words, required by the backend.
        """
        await self._request(
            "POST",
            f"/v1/charts/{segment(chart_id)}/leaderboards/{segment(record_id)}/report",
            session=session,
            json_body={"explanation": explanation},
        )

    async def set_like(self, session: str | None, chart_id: str, liked: bool) -> None:
        """Like or unlike a chart.

        Args:
            session: Player session.
            chart_id: Validated chart id.
            liked: True to like, False to unlike.
        """
        await self._request(
            "PUT" if liked else "DELETE",
            f"/v1/charts/{segment(chart_id)}/like",
            session=session,
        )

    async def delete_chart(self, session: str | None, chart_id: str) -> None:
        """Delete a chart.

        Args:
            session: Player session.
            chart_id: Validated chart id.
        """
        await self._request("DELETE", f"/v1/charts/{segment(chart_id)}", session=session)

    async def restore_chart(self, session: str | None, chart_id: str) -> None:
        """Restore a deleted chart.

        Args:
            session: Player session.
            chart_id: Validated chart id.
        """
        await self._request("POST", f"/v1/charts/{segment(chart_id)}/restore", session=session)

    async def set_visibility(
        self,
        session: str | None,
        chart_id: str,
        status: str,
        force: bool = False,
        notice: str | None = None,
    ) -> None:
        """Change a chart's visibility.

        Args:
            session: Player session.
            chart_id: Validated chart id.
            status: PUBLIC, UNLISTED or PRIVATE.
            force: Make it public without a preview, as staff.
            notice: Moderator notice to set, blank to clear it, None to keep it.
        """
        body: dict[str, object] = {"status": status, "force": force}
        if notice is not None:
            body["notice"] = notice
        await self._request(
            "PUT",
            f"/v1/charts/{segment(chart_id)}/visibility",
            session=session,
            json_body=body,
        )

    async def set_rating(self, session: str | None, chart_id: str, rating: float) -> None:
        """Change a chart's rating as staff, through a metadata edit.

        Args:
            session: Player session.
            chart_id: Validated chart id.
            rating: New rating.
        """
        form = aiohttp.FormData()
        form.add_field("data", json.dumps({"rating": rating}))
        await self._request("PATCH", f"/v1/charts/{segment(chart_id)}", session=session, data=form)

    async def set_chart_tier(self, session: str | None, chart_id: str, tier: int) -> None:
        """Set a chart's staff tier, such as staff picking it.

        Args:
            session: Player session.
            chart_id: Validated chart id.
            tier: 0 not picked, 1 staff pick, 2 Spotlight Chart (forced, as is leaving it).
        """
        await self._request(
            "PUT",
            f"/v1/charts/{segment(chart_id)}/tier",
            session=session,
            json_body={"tier": tier},
        )

    async def chart_spotlight(self, session: str | None, chart_id: str) -> ChartSpotlight:
        """Read a chart's Spotlight nominations, for staff with chart.tier.

        Args:
            session: Player session.
            chart_id: Validated chart id.

        Returns:
            ChartSpotlight: The nominations and how many it takes.
        """
        body = await self._request(
            "GET", f"/v1/charts/{segment(chart_id)}/spotlight", session=session
        )
        return ChartSpotlight.model_validate_json(body)

    async def set_spotlight_nomination(
        self, session: str | None, chart_id: str, removal: bool, nominate: bool
    ) -> None:
        """Nominate a chart for Spotlight or for removal from it, or withdraw the nomination.

        Args:
            session: Player session.
            chart_id: Validated chart id.
            removal: Whether it's a removal nomination.
            nominate: Nominate, or withdraw.
        """
        await self._request(
            "PUT" if nominate else "DELETE",
            f"/v1/charts/{segment(chart_id)}/spotlight{'/removal' if removal else ''}",
            session=session,
        )

    async def comments(self, session: str | None, chart_id: str, page: int) -> CommentPage:
        """List a chart's comments.

        Args:
            session: Player session.
            chart_id: Validated chart id.
            page: Zero-based page.

        Returns:
            CommentPage: The page.
        """
        body = await self._request(
            "GET",
            f"/v1/charts/{segment(chart_id)}/comments",
            session=session,
            query={"page": page} if page else None,
        )
        return CommentPage.model_validate_json(body)

    async def post_comment(
        self, session: str | None, chart_id: str, content: str, reply_to: int | None = None
    ) -> None:
        """Post a comment, or a reply to another comment on the same chart.

        Args:
            session: Player session.
            chart_id: Validated chart id.
            content: Comment text.
            reply_to: Comment it answers, None for a plain comment.
        """
        await self._request(
            "POST",
            f"/v1/charts/{segment(chart_id)}/comments",
            session=session,
            json_body={"content": content, "reply_to": reply_to},
        )

    async def comment_location(
        self, session: str | None, chart_id: str, comment_id: int
    ) -> CommentLocation:
        """Find a comment and the page of the chart's comments it's on.

        Args:
            session: Player session.
            chart_id: Validated chart id.
            comment_id: Comment id.

        Returns:
            CommentLocation: The comment and its page.
        """
        body = await self._request(
            "GET",
            f"/v1/charts/{segment(chart_id)}/comments/{segment(comment_id)}",
            session=session,
        )
        return CommentLocation.model_validate_json(body)

    async def chart_notifications(
        self, session: str | None, chart_id: str
    ) -> ChartNotificationSettings:
        """Return which notifications about a chart the player gets.

        Args:
            session: Player session.
            chart_id: Validated chart id.

        Returns:
            ChartNotificationSettings: Template to whether it's sent for this chart.
        """
        body = await self._request(
            "GET", f"/v1/charts/{segment(chart_id)}/notification-settings", session=session
        )
        return ChartNotificationSettings.model_validate_json(body)

    async def set_chart_notifications(
        self, session: str | None, chart_id: str, notifications: dict[str, bool]
    ) -> None:
        """Mute or unmute notifications about a chart.

        Args:
            session: Player session.
            chart_id: Validated chart id.
            notifications: Template to whether it's sent for this chart.
        """
        await self._request(
            "PATCH",
            f"/v1/charts/{segment(chart_id)}/notification-settings",
            session=session,
            json_body={"notifications": notifications},
        )

    async def delete_comment(self, session: str | None, chart_id: str, comment_id: int) -> None:
        """Delete a comment.

        Args:
            session: Player session.
            chart_id: Validated chart id.
            comment_id: Comment id.
        """
        await self._request(
            "DELETE",
            f"/v1/charts/{segment(chart_id)}/comments/{segment(comment_id)}",
            session=session,
        )

    async def leaderboard(
        self,
        session: str | None,
        chart_id: str,
        leaderboard_type: str,
        page: int,
        limit: int,
    ) -> LeaderboardPage:
        """List a chart's leaderboard.

        Args:
            session: Player session.
            chart_id: Validated chart id.
            leaderboard_type: Ranking.
            page: Zero-based page.
            limit: Records per page.

        Returns:
            LeaderboardPage: The page.
        """
        body = await self._request(
            "GET",
            f"/v1/charts/{segment(chart_id)}/leaderboards",
            session=session,
            query={"page": page, "limit": limit, "leaderboard_type": leaderboard_type},
        )
        return LeaderboardPage.model_validate_json(body)

    async def record(self, session: str | None, chart_id: str, record_id: int) -> RecordDetails:
        """Return a leaderboard record.

        Args:
            session: Player session.
            chart_id: Validated chart id.
            record_id: Record id.

        Returns:
            RecordDetails: The record.
        """
        body = await self._request(
            "GET",
            f"/v1/charts/{segment(chart_id)}/leaderboards/{segment(record_id)}",
            session=session,
        )
        return RecordDetails.model_validate_json(body)

    async def delete_record(self, session: str | None, chart_id: str, record_id: int) -> None:
        """Delete a leaderboard record.

        Args:
            session: Player session.
            chart_id: Validated chart id.
            record_id: Record id.
        """
        await self._request(
            "DELETE",
            f"/v1/charts/{segment(chart_id)}/leaderboards/{segment(record_id)}",
            session=session,
        )

    async def recent_records(self, page: int, limit: int) -> Page[GlobalRecord]:
        """List the newest public records.

        Args:
            page: Zero-based page.
            limit: Records per page.

        Returns:
            Page[GlobalRecord]: The page.
        """
        body = await self._request(
            "GET", "/v1/leaderboards/recent", query={"page": page, "limit": limit}
        )
        return Page[GlobalRecord].model_validate_json(body)

    async def random_records(self, limit: int) -> list[GlobalRecord]:
        """Pick random public records.

        Args:
            limit: Records to return.

        Returns:
            list[GlobalRecord]: The records.
        """
        body = await self._request("GET", "/v1/leaderboards/random", query={"limit": limit})
        return GLOBAL_RECORD_LIST.validate_json(body)

    async def notifications(
        self, session: str | None, page: int, only_unread: bool
    ) -> NotificationPage:
        """List the player's notifications.

        Args:
            session: Player session.
            page: Zero-based page.
            only_unread: Only unread notifications.

        Returns:
            NotificationPage: The page.
        """
        body = await self._request(
            "GET",
            "/v1/me/notifications",
            session=session,
            query={"page": page, "only_unread": only_unread},
        )
        return NotificationPage.model_validate_json(body)

    async def notification_window(
        self, session: str | None, offset: int, limit: int
    ) -> NotificationPage:
        """List the player's notifications from an offset, newest first.

        Args:
            session: Player session.
            offset: Index of the first notification.
            limit: Notifications to return, at most the backend's maximum.

        Returns:
            NotificationPage: The notifications, with its page count counted in pages of limit.
        """
        body = await self._request(
            "GET",
            "/v1/me/notifications",
            session=session,
            query={"offset": offset, "limit": limit, "only_unread": False},
        )
        return NotificationPage.model_validate_json(body)

    async def notification(self, session: str | None, notification_id: int) -> Notification:
        """Open a notification, marking it read.

        Args:
            session: Player session.
            notification_id: Notification id.

        Returns:
            Notification: The notification with its content.
        """
        body = await self._request(
            "GET", f"/v1/me/notifications/{segment(notification_id)}", session=session
        )
        return Notification.model_validate_json(body)

    async def profile(self, session: str | None, account_id: str) -> Profile:
        """Return a public profile with the player's follow and block state.

        Args:
            session: Player session.
            account_id: Account id.

        Returns:
            Profile: The profile.
        """
        body = await self._request("GET", f"/v1/accounts/{segment(account_id)}", session=session)
        return Profile.model_validate_json(body)

    async def follow(self, session: str | None, account_id: str, notify: bool) -> None:
        """Follow an account.

        Args:
            session: Player session.
            account_id: Account id.
            notify: Whether to hear about its new charts.
        """
        await self._request(
            "PUT",
            f"/v1/accounts/{segment(account_id)}/follow",
            session=session,
            json_body={"notify": notify},
        )

    async def set_follow_notify(self, session: str | None, account_id: str, notify: bool) -> None:
        """Change whether a followed account's new charts are announced, never following it.

        Args:
            session: Player session.
            account_id: Account id.
            notify: Whether to hear about its new charts.
        """
        await self._request(
            "PATCH",
            f"/v1/accounts/{segment(account_id)}/follow",
            session=session,
            json_body={"notify": notify},
        )

    async def unfollow(self, session: str | None, account_id: str) -> None:
        """Stop following an account.

        Args:
            session: Player session.
            account_id: Account id.
        """
        await self._request("DELETE", f"/v1/accounts/{segment(account_id)}/follow", session=session)

    async def block(self, session: str | None, account_id: str) -> None:
        """Block an account.

        Args:
            session: Player session.
            account_id: Account id.
        """
        await self._request("PUT", f"/v1/accounts/{segment(account_id)}/block", session=session)

    async def unblock(self, session: str | None, account_id: str) -> None:
        """Unblock an account.

        Args:
            session: Player session.
            account_id: Account id.
        """
        await self._request("DELETE", f"/v1/accounts/{segment(account_id)}/block", session=session)

    async def followers(self, session: str | None, account_id: str, page: int) -> Page[FollowEntry]:
        """List an account's followers, newest first.

        Args:
            session: Player session.
            account_id: Account id.
            page: Zero-based page.

        Returns:
            Page[FollowEntry]: The page.
        """
        body = await self._request(
            "GET",
            f"/v1/accounts/{segment(account_id)}/followers",
            session=session,
            query={"page": page} if page else None,
        )
        return FOLLOW_PAGE.validate_json(body)

    async def following(self, session: str | None, account_id: str, page: int) -> Page[FollowEntry]:
        """List the accounts an account follows, newest first.

        Args:
            session: Player session.
            account_id: Account id.
            page: Zero-based page.

        Returns:
            Page[FollowEntry]: The page.
        """
        body = await self._request(
            "GET",
            f"/v1/accounts/{segment(account_id)}/following",
            session=session,
            query={"page": page} if page else None,
        )
        return FOLLOW_PAGE.validate_json(body)

    async def blocks(self, session: str | None, page: int) -> Page[FollowEntry]:
        """List the accounts the player blocked, newest first.

        Args:
            session: Player session.
            page: Zero-based page.

        Returns:
            Page[FollowEntry]: The page.
        """
        body = await self._request(
            "GET", "/v1/me/blocks", session=session, query={"page": page} if page else None
        )
        return FOLLOW_PAGE.validate_json(body)

    async def follow_suggestions(self, session: str | None) -> list[TaggedAccount]:
        """Suggest accounts the player could follow.

        Args:
            session: Player session.

        Returns:
            list[TaggedAccount]: The accounts, best first.
        """
        body = await self._request("GET", "/v1/me/follow-suggestions", session=session)
        return ACCOUNT_LIST.validate_json(body)

    async def pending_invites(self, session: str | None) -> list[PendingInvite]:
        """List the collaboration invites the player hasn't answered yet.

        Args:
            session: Player session.

        Returns:
            list[PendingInvite]: The invites.
        """
        body = await self._request("GET", "/v1/me/collaboration-invites", session=session)
        return INVITE_LIST.validate_json(body)

    async def pending_offers(self, session: str | None) -> list[PendingOffer]:
        """List the ownership offers the player hasn't answered yet.

        Args:
            session: Player session.

        Returns:
            list[PendingOffer]: The offers.
        """
        body = await self._request("GET", "/v1/me/ownership-offers", session=session)
        return OFFER_LIST.validate_json(body)

    async def answer_invite(self, session: str | None, invite_id: str, accept: bool) -> None:
        """Accept or decline an invite to collaborate on a chart.

        Args:
            session: Player session.
            invite_id: Invite id.
            accept: Accept rather than decline.
        """
        await self._request(
            "POST",
            f"/v1/me/collaboration-invites/{segment(invite_id)}/{'accept' if accept else 'decline'}",
            session=session,
        )

    async def answer_offer(self, session: str | None, chart_id: str, accept: bool) -> None:
        """Accept or decline an offer to take over a chart.

        Args:
            session: Player session.
            chart_id: Validated chart id.
            accept: Accept rather than decline.
        """
        await self._request(
            "POST",
            f"/v1/me/ownership-offers/{segment(chart_id)}/{'accept' if accept else 'decline'}",
            session=session,
        )

    async def ban(self, session: str | None, account_id: str, delete: bool) -> None:
        """Ban an account.

        Args:
            session: Player session of the acting admin.
            account_id: Account id.
            delete: Also schedule the account's content for deletion.
        """
        await self._request(
            "PUT",
            f"/v1/accounts/{segment(account_id)}/ban",
            session=session,
            json_body={"delete": delete},
        )

    async def unban(self, session: str | None, account_id: str) -> None:
        """Unban an account.

        Args:
            session: Player session of the acting admin.
            account_id: Account id.
        """
        await self._request("DELETE", f"/v1/accounts/{segment(account_id)}/ban", session=session)

    async def game_session(self, body: bytes, signature: str | None) -> NewSession:
        """Log in with a body Sonolus signed.

        Args:
            body: Raw request body exactly as received.
            signature: Sonolus-Signature header.

        Returns:
            NewSession: The game session.
        """
        headers = {"Content-Type": "application/json"}
        if signature is not None:
            headers["Sonolus-Signature"] = signature
        response = await self._request("POST", "/v1/sessions/game", data=body, headers=headers)
        return NewSession.model_validate_json(response)

    async def approve_login(self, request_id: str, body: bytes, signature: str | None) -> None:
        """Approve a website login with a body Sonolus signed.

        Args:
            request_id: Login request id.
            body: Raw request body exactly as received.
            signature: Sonolus-Signature header.
        """
        headers = {"Content-Type": "application/json"}
        if signature is not None:
            headers["Sonolus-Signature"] = signature
        await self._request(
            "POST",
            f"/v1/sessions/website/login-requests/{segment(request_id)}/approve",
            data=body,
            headers=headers,
        )

    async def serve_promotion(self, session: str | None, viewer_ip: str | None) -> PromotionServe:
        """Maybe pick a promotion for the player.

        Args:
            session: Player session.
            viewer_ip: Player address.

        Returns:
            PromotionServe: The promotion, or none.
        """
        body = await self._request(
            "POST",
            "/v1/promotions/serve",
            session=session,
            internal=True,
            viewer_ip=viewer_ip,
        )
        return PromotionServe.model_validate_json(body)

    async def click_promotion(self, session: str | None, chart_id: str, view_code: str) -> None:
        """Count the player opening a served promotion.

        Args:
            session: Player session.
            chart_id: Validated chart id.
            view_code: View code from the serve response.
        """
        await self._request(
            "POST",
            "/v1/promotions/clicks",
            session=session,
            json_body={"chart_id": chart_id, "view_code": view_code},
        )

    async def submit_replay(
        self,
        session: str | None,
        chart_id: str,
        display_name: str,
        engine_name: str,
        replay_data: bytes,
        replay_config: bytes,
        speed: float,
    ) -> ReplaySaved:
        """Save the player's replay as their record if it beats the old one.

        Args:
            session: Player session.
            chart_id: Validated chart id.
            display_name: Name shown on the leaderboard.
            engine_name: Engine the replay was played on.
            replay_data: Gzipped replay data.
            replay_config: Gzipped replay configuration.
            speed: Playback speed.

        Returns:
            ReplaySaved: Whether the record changed.
        """
        form = aiohttp.FormData()
        form.add_field("chart_id", chart_id)
        form.add_field("display_name", display_name)
        form.add_field("engine_name", engine_name)
        form.add_field("speed", str(speed))
        form.add_field(
            "replay_data",
            replay_data,
            content_type="application/gzip",
            filename="replay_data",
        )
        form.add_field(
            "replay_config",
            replay_config,
            content_type="application/gzip",
            filename="replay_configuration",
        )
        body = await self._request(
            "POST", "/v1/internal/replays", session=session, data=form, internal=True
        )
        return ReplaySaved.model_validate_json(body)
