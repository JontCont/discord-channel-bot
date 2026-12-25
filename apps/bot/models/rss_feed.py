"""
RSS Feed Domain Models.

官方依據: PEP 557 (Data Classes).
定義 RSS/Atom 訂閱規則與解析項目資料模型，純資料載體不混入驗證或 I/O。
"""
from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class RssFeedItem:
    """單筆解析後的 RSS / Atom 文章項目。"""

    title: str
    link: str
    summary: str = ""
    published: str = ""
    image_url: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """序列化為可 JSON 輸出的字典。"""
        return asdict(self)


@dataclass(frozen=True, slots=True)
class RssFeedRule:
    """單一伺服器的 RSS / Atom 推播規則設定。"""

    id: int
    guild_id: int
    name: str
    feed_url: str
    channel_id: str
    enabled: bool = True
    schedule_type: str = "daily"
    schedule_time: str = "08:00"
    interval_minutes: int = 60
    max_items: int = 5
    embed_title: str = ""
    embed_color: str = "#5865F2"
    embed_layout: str = "cards"
    embed_image_mode: str = "thumbnail"
    embed_summary_length: int = 150
    embed_show_footer: bool = True
    last_checked_at: str | None = None
    last_posted_at: str | None = None
    created_at: str = ""
    updated_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        """序列化為可 JSON 輸出的字典（Snowflake ID 一律以字串輸出）。"""
        data = asdict(self)
        data["guild_id"] = str(self.guild_id)
        data["channel_id"] = str(self.channel_id)
        return data
