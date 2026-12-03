from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request

from app.context import AppContext, get_context
from app.localization import Loc
from app.owoify import handle_uwu
from app.rated import ALL_TIERS, parse_rated

UWU_LOCALES = ("tr", "en")
UWU_LEVELS = ("off", "uwu", "owo", "uvu", "max")
LEVEL_BACKGROUNDS = ("default_or_v3", "default_or_v1", "v1", "v3")
CONFIG_QUERIES = (
    "localization",
    "fallbackLocalization",
    "uwu",
    "levelbg",
    "stpickconfig",
    # Ignore old player preferences when propagating configuration to other requests.
    "defaultparticle",
    "defaultengine",
    "defaultskin",
)


@dataclass(frozen=True)
class RequestState:
    """Player configuration read from the query string of one request.

    Attributes:
        localization: Normalized locale code.
        fallback_localization: Sonolus fallbackLocalization, filling in texts the locale lacks.
        loc: Player locale texts, missing ones from the fallback locale, then English.
        uwu: Owoify level.
        levelbg: Level background choice.
        rated: Staff rating tiers the configuration shows.
        show_resource_buttons: ``1`` to show the resource buttons.
        session: Value of the Sonolus-Session header, None when absent.
        query_params: Query values other than the configuration ones.
    """

    localization: str
    fallback_localization: str | None
    loc: Loc
    uwu: str
    levelbg: str
    rated: frozenset[int]
    show_resource_buttons: str
    session: str | None
    query_params: dict[str, str]

    def owo(self, text: str, symbols: bool = True) -> str:
        """Owoify a text at the player's level.

        Args:
            text: Text to change.
            symbols: Whether brackets and punctuation may be replaced.

        Returns:
            str: The text, unchanged when owoify is off.
        """
        return handle_uwu(text, self.localization, self.uwu, symbols)


async def build_state(context: AppContext, request: Request) -> RequestState:
    """Read and validate the player's configuration.

    Args:
        context: App context.
        request: Current request.

    Returns:
        RequestState: The configuration.
    """
    query = request.query_params
    raw_locale = query.get("localization", "en").lower()
    fallback = query.get("fallbackLocalization", "").lower() or None
    uwu = query.get("uwu", "off").lower() if raw_locale in UWU_LOCALES else "off"
    levelbg = query.get("levelbg", "default_or_v3").lower()
    rated = parse_rated(query.get("stpickconfig"))
    show_resource_buttons = query.get("showresourcebuttons", "0")
    loc, localization = context.locales.get_messages(raw_locale, fallback)
    if show_resource_buttons not in ("0", "1"):
        show_resource_buttons = "0"
    if levelbg not in LEVEL_BACKGROUNDS:
        levelbg = "default_or_v3"
    if uwu not in UWU_LEVELS:
        uwu = "off"
    session = request.headers.get("Sonolus-Session") or None
    return RequestState(
        localization=localization,
        fallback_localization=fallback,
        loc=loc,
        uwu=uwu,
        levelbg=levelbg,
        rated=ALL_TIERS if rated is None else rated,
        show_resource_buttons=show_resource_buttons,
        session=session,
        query_params={key: value for key, value in query.items() if key not in CONFIG_QUERIES},
    )


async def get_state(request: Request) -> RequestState:
    """Dependency returning the player's configuration.

    Args:
        request: Current request.

    Returns:
        RequestState: The configuration.
    """
    return await build_state(get_context(request), request)


State = Annotated[RequestState, Depends(get_state)]
Context = Annotated[AppContext, Depends(get_context)]
