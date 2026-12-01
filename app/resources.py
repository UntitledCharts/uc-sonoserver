import asyncio
import gzip
import hashlib
import json
import os
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Any, TypeVar, get_args

from app.backend.client import BackendClient
from app.backend.models import FileRef, Resource
from app.localization import LocaleManager
from app.replay import EngineOption, engine_options
from app.repository import Repository
from app.sonolus_core import (
    BackgroundItem,
    EffectItem,
    EngineItem,
    ParticleItem,
    PlaylistItem,
    PostItem,
    SkinItem,
    Srl,
    Tag,
)

ValueT = TypeVar("ValueT")

# the item versions this Sonolus core speaks, resources uploaded under others are left out
ITEM_VERSIONS: dict[str, Any] = {
    kind: get_args(model.model_fields["version"].annotation)[0]
    for kind, model in (
        ("engine", EngineItem),
        ("skin", SkinItem),
        ("particle", ParticleItem),
        ("effect", EffectItem),
        ("background", BackgroundItem),
    )
}


@dataclass(frozen=True)
class StaticPost:
    """An announcement from ``files/posts``.

    Attributes:
        item: The post item.
        description: Post body.
    """

    item: PostItem
    description: str


@dataclass(frozen=True)
class CompiledParticle:
    """An official particle.

    Attributes:
        item: The particle item.
        engine_specific: Whether it is hidden from the default particle option.
    """

    item: ParticleItem
    engine_specific: bool


@dataclass(frozen=True)
class CompiledSkin:
    """An official skin.

    Attributes:
        item: The skin item.
        engines: Engine names the skin is meant for, empty for any.
        themes: Theme names offered in the default skin option.
        locale: Locale the skin is meant for.
    """

    item: SkinItem
    engines: list[str]
    themes: list[str]
    locale: str | None


@dataclass(frozen=True)
class LevelBackgroundFiles:
    """The layout and configuration of level backgrounds, generated ones apart from uploaded ones.

    Attributes:
        v1_data: Layout of generated v1 backgrounds.
        v3_data: Layout of generated v3 backgrounds.
        configuration: Configuration of generated backgrounds.
        custom_data: Layout of uploaded backgrounds.
        custom_configuration: Configuration of uploaded backgrounds, in their own scope.
    """

    v1_data: Srl
    v3_data: Srl
    configuration: Srl
    custom_data: Srl
    custom_configuration: Srl


@dataclass(frozen=True)
class CompiledEngine:
    """An official engine.

    Attributes:
        item: The engine item.
        sort_order: Position in engine lists, lower first.
        is_default: Whether this is the server default engine.
        aliases: Earlier Sonolus item names used by replays and links.
    """

    item: EngineItem
    sort_order: float
    is_default: bool
    aliases: list[str]


def resource_index(items: Iterable[tuple[str, list[str], ValueT]]) -> dict[str, ValueT]:
    """Prefer current names and omit aliases claimed by more than one item."""
    canonical: dict[str, ValueT] = {}
    aliases: dict[str, ValueT] = {}
    ambiguous: set[str] = set()
    for name, previous, item in items:
        canonical[name] = item
        for alias in set(previous):
            if alias in aliases:
                ambiguous.add(alias)
            else:
                aliases[alias] = item
    return {**{key: value for key, value in aliases.items() if key not in ambiguous}, **canonical}


def engine_items(engines: Iterable[CompiledEngine]) -> dict[str, EngineItem]:
    """Index compiled engines for level playback and replay submission."""
    return resource_index((engine.item.name, engine.aliases, engine.item) for engine in engines)


def _read_json(path: Path) -> dict[str, Any]:
    """Read a JSON file.

    Args:
        path: File to read.

    Returns:
        dict[str, Any]: The parsed object.
    """
    with path.open("r", encoding="utf8") as handle:
        return json.load(handle)


def servable(resource: Resource) -> bool:
    """Check a resource is on the item version this server's Sonolus core speaks.

    Args:
        resource: The resource.

    Returns:
        bool: Whether its item can be built.
    """
    return ITEM_VERSIONS.get(resource.kind) == resource.version


def _srl(file: FileRef) -> Srl:
    """Locate a backend file for Sonolus.

    Args:
        file: The stored file.

    Returns:
        Srl: Its locator.
    """
    return Srl(hash=file.hash, url=file.url)


def resource_tags(resource: Resource) -> list[Tag]:
    """Convert persisted metadata to Sonolus tags."""
    return [Tag(title=tag.title, icon=tag.icon) for tag in resource.tags]


def background_item(resource: Resource, source: str) -> BackgroundItem:
    """Build a Sonolus background item from an official resource."""
    return BackgroundItem(
        name=resource.name,
        source=source,
        version=ITEM_VERSIONS["background"],
        title=resource.title,
        subtitle=resource.subtitle,
        author=resource.author,
        tags=resource_tags(resource),
        thumbnail=_srl(resource.thumbnail),
        data=_srl(resource.files["data"]),
        image=_srl(resource.files["image"]),
        configuration=_srl(resource.files["configuration"]),
    )


def skin_item(resource: Resource, source: str) -> SkinItem:
    """Build a skin item from a backend resource.

    Args:
        resource: The skin.
        source: Public server URL.

    Returns:
        SkinItem: The item.
    """
    return SkinItem(
        name=resource.name,
        source=source,
        version=ITEM_VERSIONS[resource.kind],
        title=resource.title,
        subtitle=resource.subtitle,
        author=resource.author,
        tags=resource_tags(resource),
        thumbnail=_srl(resource.thumbnail),
        data=_srl(resource.files["data"]),
        texture=_srl(resource.files["texture"]),
    )


def particle_item(resource: Resource, source: str) -> ParticleItem:
    """Build a particle item from a backend resource.

    Args:
        resource: The particle.
        source: Public server URL.

    Returns:
        ParticleItem: The item.
    """
    return ParticleItem(
        name=resource.name,
        source=source,
        version=ITEM_VERSIONS[resource.kind],
        title=resource.title,
        subtitle=resource.subtitle,
        author=resource.author,
        tags=resource_tags(resource),
        thumbnail=_srl(resource.thumbnail),
        data=_srl(resource.files["data"]),
        texture=_srl(resource.files["texture"]),
    )


def effect_item(resource: Resource, source: str) -> EffectItem:
    """Build an effect item from a backend resource.

    Args:
        resource: The effect.
        source: Public server URL.

    Returns:
        EffectItem: The item.
    """
    return EffectItem(
        name=resource.name,
        source=source,
        version=ITEM_VERSIONS[resource.kind],
        title=resource.title,
        subtitle=resource.subtitle,
        author=resource.author,
        tags=resource_tags(resource),
        thumbnail=_srl(resource.thumbnail),
        data=_srl(resource.files["data"]),
        audio=_srl(resource.files["audio"]),
    )


def community_item(resource: Resource, source: str) -> SkinItem | ParticleItem | EffectItem:
    """Build the item of a resource an account uploaded.

    Args:
        resource: A skin, particle or effect.
        source: Public server URL.

    Returns:
        SkinItem | ParticleItem | EffectItem: The item.
    """
    match resource.kind:
        case "skin":
            return skin_item(resource, source)
        case "particle":
            return particle_item(resource, source)
        case "effect":
            return effect_item(resource, source)
    raise ValueError(f"accounts can't upload {resource.kind} resources")


def gzip_bytes(data: bytes) -> bytes:
    """Gzip bytes with a zero timestamp so the hash only depends on the content.

    Args:
        data: Bytes to compress.

    Returns:
        bytes: The gzip stream.
    """
    buffer = BytesIO()
    with gzip.GzipFile(fileobj=buffer, mode="wb", mtime=0) as handle:
        handle.write(data)
    return buffer.getvalue()


class Resources:
    """Server items compiled and cached per process.

    Playlists, posts and backgrounds come from ``files/``, the official engines, skins, particles
    and effects from the backend.

    Attributes:
        _root: Repository root containing ``files/``.
        _repository: Blob repository.
        _locales: Locale manager.
        _source: Public server URL put in every item's source.
        _backend: Backend client.
        _cache: Compiled file lists keyed by kind and locale.
        _locks: Locks preventing duplicate compiles.
        _official_from: The backend list the official cache was built from.
        _servable: Its resources on the item versions this server speaks.
        _official: Compiled official lists, rebuilt when the backend list refreshes.
        _configurations: Engine configurations with their overrides applied, keyed by file hash
            and overrides.
    """

    def __init__(
        self,
        root: Path,
        repository: Repository,
        locales: LocaleManager,
        source: str,
        backend: BackendClient,
    ) -> None:
        """Create the compiler.

        Args:
            root: Repository root containing ``files/``.
            repository: Blob repository.
            locales: Locale manager.
            source: Public server URL put in every item's source.
            backend: Backend client.
        """
        self._root = root
        self._repository = repository
        self._locales = locales
        self._source = source
        self._backend = backend
        self._cache: dict[str, Any] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._official_from: list[Resource] | None = None
        self._servable: list[Resource] = []
        self._official: dict[str, Any] = {}
        self._configurations: dict[str, dict[str, Any]] = {}

    def _folders(self, kind: str) -> list[str]:
        """List the item folders of a kind in directory order.

        Args:
            kind: Folder under ``files/``.

        Returns:
            list[str]: Folder names.
        """
        base = self._root / "files" / kind
        return [name for name in os.listdir(base) if (base / name).is_dir()]

    async def _json(self, relative: str) -> dict[str, Any]:
        """Read a JSON file under the root off the event loop.

        Args:
            relative: Path relative to the root.

        Returns:
            dict[str, Any]: The parsed object.
        """
        return await asyncio.to_thread(_read_json, self._root / relative)

    async def _srl(self, relative: str, required: bool = True) -> Srl | None:
        """Store a file and return its locator.

        Args:
            relative: Path relative to the root.
            required: Raise when the file is missing.

        Returns:
            Srl | None: The locator.
        """
        return await self._repository.file_srl(relative, error_on_file_nonexistent=required)

    async def _cached(self, key: str, build: Callable[[], Awaitable[ValueT]]) -> ValueT:
        """Return a cached value, compiling it once while it is missing or empty.

        Args:
            key: Cache key.
            build: Compiles the value.

        Returns:
            ValueT: The value.
        """
        value = self._cache.get(key)
        if value:
            return value
        lock = self._locks.setdefault(key, asyncio.Lock())
        async with lock:
            value = self._cache.get(key)
            if value:
                return value
            value = await build()
            self._cache[key] = value
            return value

    async def playlists(self, locale: str, fallback: str | None = None) -> list[PlaylistItem]:
        """Compile the playlists.

        Args:
            locale: Requested locale code.
            fallback: Locale filling in missing texts before English.

        Returns:
            list[PlaylistItem]: The playlists.
        """
        loc, code = self._locales.get_messages(locale, fallback)
        chain = self._locales.resolve(locale, fallback)

        def replace(value: str) -> str:
            """Fill the playlist text placeholders.

            Args:
                value: Raw text.

            Returns:
                str: Localized text.
            """
            return (
                value.replace("#YOU", loc.you)
                .replace("#UPLOADEDSUB", loc.playlist.UPLOADEDSUB)
                .replace("#UPLOADED", loc.playlist.UPLOADED)
            )

        async def build() -> list[PlaylistItem]:
            """Read every playlist folder.

            Returns:
                list[PlaylistItem]: The playlists.
            """
            items: list[PlaylistItem] = []
            for name in self._folders("playlists"):
                folder = f"files/playlists/{name}"
                data = await self._json(f"{folder}/playlist.json")
                if not data.get("enabled", True):
                    continue
                items.append(
                    PlaylistItem(
                        name=name,
                        source=self._source,
                        version=data["version"],
                        title=replace(data["title"]),
                        subtitle=replace(data["subtitle"]),
                        author=replace(data["author"]),
                        tags=[],
                        levels=[],
                        thumbnail=await self._srl(f"{folder}/thumbnail.png", required=False),
                    )
                )
            return items

        return await self._cached(f"playlists_{chain}", build)

    async def static_posts(self) -> list[StaticPost]:
        """Compile the announcements.

        Returns:
            list[StaticPost]: The posts in directory order.
        """

        async def build() -> list[StaticPost]:
            """Read every post folder.

            Returns:
                list[StaticPost]: The posts.
            """
            posts: list[StaticPost] = []
            for name in self._folders("posts"):
                folder = f"files/posts/{name}"
                data = await self._json(f"{folder}/post.json")
                if not data.get("enabled", True):
                    continue
                item = PostItem(
                    name=name,
                    source=self._source,
                    version=data["version"],
                    title=data["title"],
                    time=data["time"],
                    author=data["author"],
                    tags=[],
                    thumbnail=await self._srl(f"{folder}/thumbnail.png", required=False),
                )
                posts.append(StaticPost(item=item, description=data["description"]))
            return posts

        return await self._cached("static_posts", build)

    async def level_backgrounds(self) -> LevelBackgroundFiles:
        """Store the layouts and configurations of level backgrounds.

        Returns:
            LevelBackgroundFiles: The generated backgrounds' files and the uploaded ones'.
        """

        async def build() -> LevelBackgroundFiles:
            """Store the files.

            Returns:
                LevelBackgroundFiles: The locators.
            """
            folder = "files/backgrounds/PLEASE-SELECT"
            names = (
                "data-v1",
                "data-v3",
                "configuration.json.gz",
                "data-custom",
                "configuration-custom.json.gz",
            )
            found = [await self._srl(f"{folder}/{name}") for name in names]
            stored = [srl for srl in found if srl is not None]
            if len(stored) != len(names):
                raise FileNotFoundError(folder)
            return LevelBackgroundFiles(*stored)

        return await self._cached("level_backgrounds", build)

    async def _builtin_backgrounds(self, locale: str, fallback: str | None) -> list[BackgroundItem]:
        """Compile the backgrounds.

        Args:
            locale: Requested locale code.
            fallback: Locale filling in missing texts before English.

        Returns:
            list[BackgroundItem]: The backgrounds in directory order.
        """
        loc, code = self._locales.get_messages(locale, fallback)
        chain = self._locales.resolve(locale, fallback)

        def replace(value: str) -> str:
            """Fill the background text placeholders.

            Args:
                value: Raw text.

            Returns:
                str: Localized text.
            """
            return value.replace(
                "#BACKGROUNDSELECTSUB", loc.background.BACKGROUNDSELECTSUB
            ).replace("#BACKGROUNDSELECT", loc.background.BACKGROUNDSELECT)

        async def build() -> list[BackgroundItem]:
            """Read every background folder.

            Returns:
                list[BackgroundItem]: The backgrounds.
            """
            items: list[BackgroundItem] = []
            for name in self._folders("backgrounds"):
                folder = f"files/backgrounds/{name}"
                data = await self._json(f"{folder}/background.json")
                if not data.get("enabled", True):
                    continue
                items.append(
                    BackgroundItem(
                        name=name,
                        source=self._source,
                        version=data["version"],
                        title=replace(data["title"]),
                        subtitle=replace(data["subtitle"]),
                        author=replace(data["author"]),
                        tags=[],
                        thumbnail=await self._srl(f"{folder}/thumbnail.png"),
                        data=await self._srl(f"{folder}/data"),
                        image=await self._srl(f"{folder}/image.png"),
                        configuration=await self._srl(f"{folder}/configuration.json.gz"),
                    )
                )
            return items

        return await self._cached(f"backgrounds_{chain}", build)

    async def backgrounds(self, locale: str, fallback: str | None = None) -> list[BackgroundItem]:
        """List the built-in and dashboard-managed backgrounds."""
        builtin = await self._builtin_backgrounds(locale, fallback)

        async def build(found: list[Resource]) -> list[BackgroundItem]:
            return [
                background_item(item, self._source) for item in found if item.kind == "background"
            ]

        return builtin + await self._official_cached("backgrounds", build)

    async def official_resource(self, kind: str, name: str) -> Resource | None:
        """Look up a current official resource, accepting old Sonolus item names."""
        source = await self._backend.official_resources()
        return resource_index(
            (item.name, item.aliases, item)
            for item in source
            if item.kind == kind and servable(item)
        ).get(name)

    async def _official_cached(
        self, key: str, build: Callable[[list[Resource]], Awaitable[ValueT]]
    ) -> ValueT:
        """Return a value made from the official resources, rebuilt once the backend list refreshes.

        Args:
            key: Cache key.
            build: Makes the value from the official resources.

        Returns:
            ValueT: The value.
        """
        source = await self._backend.official_resources()
        if source is not self._official_from:
            self._official_from = source
            self._official = {}
            self._servable = [item for item in source if servable(item)]
        found = self._servable
        if key in self._official:
            return self._official[key]
        lock = self._locks.setdefault(f"official_{key}", asyncio.Lock())
        async with lock:
            if source is self._official_from and key in self._official:
                return self._official[key]
            # every list comes from the same backend snapshot, so the engines and their replay rules agree
            value = await build(found)
            if source is self._official_from:
                self._official[key] = value
            return value

    def _effects_from(self, found: list[Resource]) -> list[EffectItem]:
        """Make the effects of one backend snapshot.

        Args:
            found: The snapshot's servable resources.

        Returns:
            list[EffectItem]: The effects by title.
        """
        return [effect_item(item, self._source) for item in found if item.kind == "effect"]

    def _particles_from(self, found: list[Resource]) -> list[CompiledParticle]:
        """Make the particles of one backend snapshot.

        Args:
            found: The snapshot's servable resources.

        Returns:
            list[CompiledParticle]: The particles by title, engine-specific ones included.
        """
        return [
            CompiledParticle(
                item=particle_item(item, self._source),
                engine_specific=bool(item.settings.get("engine_specific")),
            )
            for item in found
            if item.kind == "particle"
        ]

    def _skins_from(self, found: list[Resource]) -> list[CompiledSkin]:
        """Make the skins of one backend snapshot.

        Args:
            found: The snapshot's servable resources.

        Returns:
            list[CompiledSkin]: The skins by title.
        """
        return [
            CompiledSkin(
                item=skin_item(item, self._source),
                engines=item.settings.get("engines") or [],
                themes=item.settings.get("themes") or [],
                locale=item.settings.get("locale"),
            )
            for item in found
            if item.kind == "skin"
        ]

    async def effects(self) -> list[EffectItem]:
        """List the official effects.

        Returns:
            list[EffectItem]: The effects by title.
        """

        async def build(found: list[Resource]) -> list[EffectItem]:
            return self._effects_from(found)

        return await self._official_cached("effects", build)

    async def particles(self) -> list[CompiledParticle]:
        """List the official particles.

        Returns:
            list[CompiledParticle]: The particles by title, engine-specific ones included.
        """

        async def build(found: list[Resource]) -> list[CompiledParticle]:
            return self._particles_from(found)

        return await self._official_cached("particles", build)

    async def skins(self) -> list[CompiledSkin]:
        """List the official skins.

        Returns:
            list[CompiledSkin]: The skins by title.
        """

        async def build(found: list[Resource]) -> list[CompiledSkin]:
            return self._skins_from(found)

        return await self._official_cached("skins", build)

    async def _configuration(self, engine: Resource) -> dict[str, Any]:
        """Read an engine's configuration with its option overrides applied.

        Args:
            engine: The engine.

        Returns:
            dict[str, Any]: The configuration.
        """
        file = engine.files["configuration"]
        overrides: dict[str, Any] = engine.settings.get("config_overrides") or {}
        # the same file with other overrides is another configuration
        key = f"{file.hash}:{json.dumps(overrides, sort_keys=True)}"
        cached = self._configurations.get(key)
        if cached is None:
            packed = await self._backend.download(file.url)
            # replay rules come from it, so it has to be the file the backend listed
            if hashlib.sha1(packed).hexdigest() != file.hash:
                raise ValueError(f"engine configuration {file.url} doesn't match its hash")
            cached = await asyncio.to_thread(lambda: json.loads(gzip.decompress(packed)))
            for option in cached.get("options", []):
                if option.get("name") in overrides:
                    option.update(overrides[option["name"]])
            self._configurations[key] = cached
        return cached

    async def _engine_configuration(self, engine: Resource) -> Srl:
        """Locate an engine's configuration, served from here when overrides change it.

        Args:
            engine: The engine.

        Returns:
            Srl: The locator.
        """
        if not engine.settings.get("config_overrides"):
            return _srl(engine.files["configuration"])
        data = await self._configuration(engine)
        encoded = json.dumps(data, ensure_ascii=False).encode("utf-8")
        digest = await self._repository.add_bytes(gzip_bytes(encoded))
        srl = await self._repository.get_srl(digest)
        assert srl is not None
        return srl

    async def engines(self, locale: str, fallback: str | None = None) -> list[CompiledEngine]:
        """List the official engines with their resources.

        Args:
            locale: Requested locale code.
            fallback: Locale filling in missing texts before English.

        Returns:
            list[CompiledEngine]: The engines in sort order.
        """
        code, second = self._locales.resolve(locale, fallback)
        builtin = await self._builtin_backgrounds(code, second)

        async def build(found: list[Resource]) -> list[CompiledEngine]:
            # the same snapshot the engines come from, a refresh meanwhile can't mix them up
            skins = self._skins_from(found)
            effects = self._effects_from(found)
            particles = self._particles_from(found)
            backgrounds = builtin + [
                background_item(item, self._source) for item in found if item.kind == "background"
            ]
            items: list[CompiledEngine] = []
            for engine in found:
                if engine.kind != "engine":
                    continue
                settings = engine.settings
                skins_by_locale = {
                    locale.lower().replace("_", "-"): name
                    for locale, name in (settings.get("skin_locales") or {}).items()
                }
                skin_name = (
                    skins_by_locale.get(code.lower())
                    or (skins_by_locale.get(second.lower()) if second else None)
                    or settings["skin"]
                )
                try:
                    skin = next(item for item in skins if item.item.name == skin_name)
                    effect = next(item for item in effects if item.name == settings["effect"])
                    particle = next(
                        item for item in particles if item.item.name == settings["particle"]
                    )
                    background = next(
                        item for item in backgrounds if item.name == settings["background"]
                    )
                except StopIteration:
                    raise KeyError(
                        f"engine {engine.name} points at a skin, effect, particle or background "
                        "that doesn't exist"
                    ) from None
                files = engine.files
                item = EngineItem(
                    name=engine.name,
                    source=self._source,
                    version=ITEM_VERSIONS["engine"],
                    title=engine.title,
                    subtitle=engine.subtitle,
                    author=engine.author,
                    tags=resource_tags(engine),
                    skin=skin.item,
                    background=background,
                    effect=effect,
                    particle=particle.item,
                    thumbnail=_srl(engine.thumbnail),
                    playData=_srl(files["playData"]),
                    watchData=_srl(files["watchData"]),
                    previewData=_srl(files["previewData"]),
                    tutorialData=_srl(files["tutorialData"]),
                    rom=_srl(files["rom"]) if "rom" in files else None,
                    configuration=await self._engine_configuration(engine),
                )
                order = settings.get("sort_order")
                items.append(
                    CompiledEngine(
                        item=item,
                        sort_order=float("inf") if order is None else order,
                        is_default=bool(settings.get("is_default")),
                        aliases=engine.aliases,
                    )
                )
            return sorted(
                items,
                key=lambda engine: (not engine.is_default, engine.sort_order, engine.item.name),
            )

        return await self._official_cached(f"engines_{code}_{second}", build)

    async def engine_rules(self) -> dict[str, list[EngineOption]]:
        """Build the option checks of every rankable official engine.

        Returns:
            dict[str, list[EngineOption]]: Options in configuration order, keyed by engine name.
        """

        async def build(found: list[Resource]) -> dict[str, list[EngineOption]]:
            indexed: list[tuple[str, list[str], list[EngineOption] | None]] = []
            for engine in found:
                if engine.kind != "engine":
                    continue
                options = None
                if engine.settings.get("can_be_ranked"):
                    configuration = await self._configuration(engine)
                    options = engine_options(configuration, engine.settings)
                # Unrankable engines still own their current names and aliases.
                indexed.append((engine.name, engine.aliases, options))
            return {
                name: options
                for name, options in resource_index(indexed).items()
                if options is not None
            }

        return await self._official_cached("engine_rules", build)
