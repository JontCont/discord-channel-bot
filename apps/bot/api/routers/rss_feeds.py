"""
RSS Feeds Admin API Router (Web Controller Layer).

提供多筆 RSS/Atom 規則 CRUD、預覽抓取與手動立即推播端點。
相依層級：僅依賴 RssFeedService 與 RssScheduler（Cog），不直接存取 Repository。
"""
import logging
from typing import Any, Awaitable, Callable

import discord as discord_api
import httpx
from fastapi import APIRouter, Body, Depends, HTTPException, status

from service.rss_feed import RssFeedService, validate_max_items

logger = logging.getLogger(__name__)


def create_rss_feeds_router(
    *,
    require_session: Callable[..., Any],
    require_guild: Callable[[int, Any], Awaitable[dict[str, Any]]],
    get_rss_service: Callable[[], RssFeedService],
    get_rss_scheduler: Callable[[], Any],
) -> APIRouter:
    """Create APIRouter for per-guild RSS/Atom feed management."""
    router = APIRouter(
        prefix="/api/guilds/{guild_id}/rss-feeds",
        tags=["rss-feeds"],
    )

    @router.get("", summary="取得伺服器的所有 RSS/Atom 推播規則")
    async def list_rss_feeds(
        guild_id: int,
        auth: Any = Depends(require_session),
    ) -> dict[str, Any]:
        await require_guild(guild_id, auth)
        service = get_rss_service()
        rules = await service.list_rules(guild_id)
        return {"rules": [rule.to_dict() for rule in rules]}

    @router.post(
        "",
        status_code=status.HTTP_201_CREATED,
        summary="新增 RSS/Atom 推播規則",
    )
    async def create_rss_feed(
        guild_id: int,
        payload: dict[str, Any] = Body(...),
        auth: Any = Depends(require_session),
    ) -> dict[str, Any]:
        await require_guild(guild_id, auth)
        service = get_rss_service()
        try:
            rule = await service.create_rule(guild_id, payload)
        except (TypeError, ValueError) as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(exc),
            ) from None
        return {"rule": rule.to_dict()}

    @router.put("/{rule_id}", summary="更新 RSS/Atom 推播規則")
    async def update_rss_feed(
        guild_id: int,
        rule_id: int,
        payload: dict[str, Any] = Body(...),
        auth: Any = Depends(require_session),
    ) -> dict[str, Any]:
        await require_guild(guild_id, auth)
        service = get_rss_service()
        try:
            rule = await service.update_rule(guild_id, rule_id, payload)
        except (TypeError, ValueError) as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(exc),
            ) from None
        if rule is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="RSS feed rule not found",
            )
        return {"rule": rule.to_dict()}

    @router.delete(
        "/{rule_id}",
        status_code=status.HTTP_204_NO_CONTENT,
        summary="刪除 RSS/Atom 推播規則",
    )
    async def delete_rss_feed(
        guild_id: int,
        rule_id: int,
        auth: Any = Depends(require_session),
    ) -> None:
        await require_guild(guild_id, auth)
        service = get_rss_service()
        deleted = await service.delete_rule(guild_id, rule_id)
        if not deleted:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="RSS feed rule not found",
            )

    @router.post("/preview", summary="預覽抓取 RSS/Atom Feed 內容（不發送、不寫入資料庫）")
    async def preview_rss_feed(
        guild_id: int,
        payload: dict[str, Any] = Body(...),
        auth: Any = Depends(require_session),
    ) -> dict[str, Any]:
        await require_guild(guild_id, auth)
        service = get_rss_service()
        feed_url = payload.get("feed_url")
        raw_max_items = payload.get("max_items", 5)
        try:
            max_items = validate_max_items(raw_max_items)
            items = await service.preview_feed(feed_url, max_items=max_items)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(exc),
            ) from None
        except httpx.HTTPError as exc:
            logger.warning("RSS preview request failed for %s: %s", feed_url, exc)
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Failed to fetch feed: {exc}",
            ) from None
        return {"items": [item.to_dict() for item in items]}

    @router.post("/{rule_id}/trigger", summary="手動立即執行 RSS/Atom 規則並推播至 Discord")
    async def trigger_rss_feed(
        guild_id: int,
        rule_id: int,
        payload: dict[str, Any] | None = Body(default=None),
        auth: Any = Depends(require_session),
    ) -> dict[str, Any]:
        await require_guild(guild_id, auth)
        body = payload or {}
        force = body.get("force", False)
        if not isinstance(force, bool):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="force must be a boolean",
            )

        scheduler = get_rss_scheduler()
        try:
            posted_count, items, rule = await scheduler.trigger_rule(
                guild_id, rule_id, force=force
            )
        except LookupError:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="RSS feed rule not found",
            ) from None
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(exc),
            ) from None
        except (httpx.HTTPError, discord_api.HTTPException) as exc:
            logger.warning(
                "Manual RSS trigger failed for rule %s in guild %s: %s",
                rule_id,
                guild_id,
                exc,
            )
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Failed to fetch or send RSS feed: {exc}",
            ) from None

        return {
            "posted_count": posted_count,
            "items": [item.to_dict() for item in items],
            "rule": rule.to_dict(),
        }

    return router
