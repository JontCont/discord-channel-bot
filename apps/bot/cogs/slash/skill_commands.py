import asyncio
import logging

import discord
from discord import app_commands
from discord.ext import commands

from models.guild_settings import GuildSettings
from repository.skill_invite_repository import SkillInviteRepository
from service.panel_service import find_panel_message, resolve_text_channel, upsert_panel
from service.skill_service import SkillService

logger = logging.getLogger(__name__)


class SkillToggleButton(discord.ui.Button):
    """A single skill toggle button."""

    def __init__(
        self,
        bot: commands.Bot,
        service: SkillService,
        skill_name: str,
        emoji: str | None = None,
    ):
        super().__init__(
            label=skill_name,
            emoji=emoji,
            style=discord.ButtonStyle.secondary,
            custom_id=f"skill_toggle:{skill_name}",
        )
        self._bot = bot
        self._service = service
        self.skill_name = skill_name
        self._emoji_str = emoji

    async def callback(self, interaction: discord.Interaction):
        settings = await self._bot.guild_settings_service.get(interaction.guild_id)
        if not getattr(settings, "skills_enabled", True):
            await interaction.response.send_message(
                "🚫 此伺服器目前未啟用湯技系統。", ephemeral=True
            )
            return
        role = self._service.find_role(
            interaction.guild,
            self.skill_name,
            settings.skill_prefix,
            self._emoji_str,
        )
        if not role:
            await interaction.response.send_message(
                f"❌ 找不到角色 **{self.skill_name}**。", ephemeral=True
            )
            return

        if role in interaction.user.roles:
            try:
                await interaction.user.remove_roles(role, reason="Skill panel toggle")
                await interaction.response.send_message(
                    f"👋 你已離開湯技 **{self.skill_name}**", ephemeral=True
                )
            except discord.Forbidden:
                await interaction.response.send_message(
                    "❌ 機器人權限不足或身分組順位過低，無法調整該身分組。", ephemeral=True
                )
        elif self.skill_name in settings.skill_panel_direct_join_skills:
            try:
                await interaction.user.add_roles(role, reason="Skill panel toggle")
                await interaction.response.send_message(
                    f"✅ 你已加入湯技 **{self.skill_name}**", ephemeral=True
                )
            except discord.Forbidden:
                await interaction.response.send_message(
                    "❌ 機器人權限不足或身分組順位過低，無法調整該身分組。", ephemeral=True
                )
        else:
            await interaction.response.send_message(
                (
                    f"🔐 **{self.skill_name}** 現在採邀請碼加入。\n"
                    "請使用 `/skill join` 並輸入邀請碼。"
                ),
                ephemeral=True,
            )


class SkillPanelView(discord.ui.View):
    """Persistent view containing skill toggle buttons."""

    def __init__(
        self,
        bot: commands.Bot,
        service: SkillService,
        skills: list[tuple[str, str | None]],
    ):
        super().__init__(timeout=None)
        for skill_name, emoji in skills:
            self.add_item(
                SkillToggleButton(
                    bot,
                    service,
                    skill_name,
                    emoji,
                )
            )


class SkillCommands(commands.GroupCog, name="skill"):
    """湯技管理模組 — 建立/刪除/加入/離開湯技身分組與專屬頻道（論壇、聊天、語音）"""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.skill_service = SkillService(SkillInviteRepository())
        self._refresh_tasks: dict[int, asyncio.Task] = {}
        self._panel_message_ids: dict[int, int] = {}
        super().__init__()

    async def cog_unload(self):
        for task in list(self._refresh_tasks.values()):
            if not task.done():
                task.cancel()
        self._refresh_tasks.clear()

    def _get_skills(
        self, guild: discord.Guild, settings: GuildSettings
    ) -> list[tuple[str, str | None]]:
        return self.skill_service.get_skills(guild, settings.skill_prefix)

    def _get_panel_skills(
        self, guild: discord.Guild, settings: GuildSettings
    ) -> list[tuple[str, str | None]]:
        return self.skill_service.filter_panel_skills(
            self._get_skills(guild, settings),
            settings.skill_panel_direct_join_skills,
        )

    def _build_panel_embed(
        self,
        skills: list[tuple[str, str | None]],
        guild: discord.Guild,
        settings: GuildSettings,
    ) -> discord.Embed:
        return self.skill_service.build_panel_embed(
            skills,
            guild,
            settings.skill_prefix,
            settings.skill_panel_direct_join_skills,
            settings=settings,
        )

    def _skill_overwrites(self, guild: discord.Guild, role: discord.Role) -> dict:
        return self.skill_service.skill_overwrites(guild, role)

    async def _apply_skill_permissions(
        self,
        category: discord.CategoryChannel,
        role: discord.Role,
        reason: str,
    ):
        await self.skill_service.apply_skill_permissions(category, role, reason)

    async def _refresh_panel(
        self, guild: discord.Guild, settings: GuildSettings | None = None
    ) -> discord.Message | None:
        """Update or create the skill panel in #湯技 channel."""
        pending = self._refresh_tasks.get(guild.id)
        if (
            pending is not None
            and not pending.done()
            and pending is not asyncio.current_task()
        ):
            pending.cancel()
            self._refresh_tasks.pop(guild.id, None)

        settings = settings or await self.bot.guild_settings_service.get(guild.id)
        channel = resolve_text_channel(guild, settings.skill_panel_channel)
        if not channel:
            return None

        tracked_id = self._panel_message_ids.get(guild.id)
        skills_enabled = getattr(settings, "skills_enabled", True)
        skills = self._get_panel_skills(guild, settings) if skills_enabled else []
        if not skills_enabled or not skills:
            existing = await find_panel_message(
                self.bot,
                channel,
                embed_title=settings.skill_panel_title,
                previous_titles=("🎯 選擇你的湯技",),
                component_prefix="skill_toggle:",
                message_id=tracked_id,
            )
            if existing is None:
                return None
            embed = self._build_panel_embed([], guild, settings)
            view = SkillPanelView(self.bot, self.skill_service, [])
            await existing.edit(embed=embed, view=view)
            self._panel_message_ids[guild.id] = existing.id
            return existing

        embed = self._build_panel_embed(skills, guild, settings)
        view = SkillPanelView(self.bot, self.skill_service, skills)
        self.bot.add_view(view)

        message = await upsert_panel(
            self.bot,
            channel,
            embed,
            view,
            previous_titles=("🎯 選擇你的湯技",),
            component_prefix="skill_toggle:",
            message_id=tracked_id,
        )
        self._panel_message_ids[guild.id] = message.id
        return message

    def _schedule_panel_refresh(
        self, guild: discord.Guild, delay: float = 2.0
    ) -> asyncio.Task:
        """Debounce per-guild skill panel refreshes."""
        existing = self._refresh_tasks.get(guild.id)
        if existing is not None and not existing.done():
            existing.cancel()

        async def _run() -> None:
            try:
                if delay > 0:
                    await asyncio.sleep(delay)
                settings = await self.bot.guild_settings_service.get(guild.id)
                await self._refresh_panel(guild, settings)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception(
                    "Failed to auto-refresh skill panel for guild %s", guild.id
                )
            finally:
                if self._refresh_tasks.get(guild.id) is asyncio.current_task():
                    self._refresh_tasks.pop(guild.id, None)

        task = asyncio.create_task(_run())
        self._refresh_tasks[guild.id] = task
        return task

    @staticmethod
    def _is_relevant_channel_name(
        channel: discord.abc.GuildChannel, settings: GuildSettings
    ) -> bool:
        if isinstance(channel, discord.CategoryChannel):
            return channel.name.startswith(settings.skill_prefix)
        if isinstance(channel, discord.TextChannel):
            resolved = resolve_text_channel(
                getattr(channel, "guild", None), settings.skill_panel_channel
            )
            if resolved is not None:
                return getattr(channel, "id", None) == getattr(resolved, "id", None)
            return channel.name == settings.skill_panel_channel.strip()
        return False

    def _is_skill_role_name(
        self, role_name: str, guild: discord.Guild, settings: GuildSettings
    ) -> bool:
        normalized = role_name.strip()
        if not normalized:
            return False
        if normalized.startswith(settings.skill_prefix):
            return True
        known_names = {
            name.casefold() for name in settings.skill_panel_direct_join_skills
        }
        for skill_name, emoji in self._get_skills(guild, settings):
            known_names.add(skill_name.casefold())
            if emoji:
                known_names.add(f"{skill_name} {emoji}".casefold())
        return normalized.casefold() in known_names

    @commands.Cog.listener()
    async def on_ready(self):
        """Auto-post/update skill panel in #湯技 on startup."""
        for guild in self.bot.guilds:
            settings = await self.bot.guild_settings_service.get(guild.id)
            if getattr(settings, "skills_enabled", True):
                skills = self._get_panel_skills(guild, settings)
                if skills:
                    self.bot.add_view(
                        SkillPanelView(self.bot, self.skill_service, skills)
                    )
            await self._refresh_panel(guild, settings)

    @commands.Cog.listener()
    async def on_guild_channel_create(self, channel: discord.abc.GuildChannel):
        guild = getattr(channel, "guild", None)
        if guild is None:
            return
        settings = await self.bot.guild_settings_service.get(guild.id)
        if not getattr(settings, "skills_enabled", True):
            return
        if self._is_relevant_channel_name(channel, settings):
            self._schedule_panel_refresh(guild)

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel: discord.abc.GuildChannel):
        guild = getattr(channel, "guild", None)
        if guild is None:
            return
        settings = await self.bot.guild_settings_service.get(guild.id)
        if not getattr(settings, "skills_enabled", True):
            return
        if self._is_relevant_channel_name(channel, settings):
            self._schedule_panel_refresh(guild)

    @commands.Cog.listener()
    async def on_guild_channel_update(
        self,
        before: discord.abc.GuildChannel,
        after: discord.abc.GuildChannel,
    ):
        guild = getattr(after, "guild", None) or getattr(before, "guild", None)
        if guild is None or before.name == after.name:
            return
        settings = await self.bot.guild_settings_service.get(guild.id)
        if not getattr(settings, "skills_enabled", True):
            return
        if self._is_relevant_channel_name(before, settings) or self._is_relevant_channel_name(
            after, settings
        ):
            self._schedule_panel_refresh(guild)

    @commands.Cog.listener()
    async def on_guild_role_create(self, role: discord.Role):
        settings = await self.bot.guild_settings_service.get(role.guild.id)
        if not getattr(settings, "skills_enabled", True):
            return
        if self._is_skill_role_name(role.name, role.guild, settings):
            self._schedule_panel_refresh(role.guild)

    @commands.Cog.listener()
    async def on_guild_role_delete(self, role: discord.Role):
        settings = await self.bot.guild_settings_service.get(role.guild.id)
        if not getattr(settings, "skills_enabled", True):
            return
        if self._is_skill_role_name(role.name, role.guild, settings):
            self._schedule_panel_refresh(role.guild)

    @commands.Cog.listener()
    async def on_guild_role_update(
        self, before: discord.Role, after: discord.Role
    ):
        if before.name == after.name:
            return
        settings = await self.bot.guild_settings_service.get(after.guild.id)
        if not getattr(settings, "skills_enabled", True):
            return
        if self._is_skill_role_name(
            before.name, after.guild, settings
        ) or self._is_skill_role_name(after.name, after.guild, settings):
            self._schedule_panel_refresh(after.guild)

    @commands.Cog.listener()
    async def on_raw_message_delete(self, payload: discord.RawMessageDeleteEvent):
        if payload.guild_id is None:
            return
        guild = self.bot.get_guild(payload.guild_id)
        if guild is None:
            return
        settings = await self.bot.guild_settings_service.get(guild.id)
        if not getattr(settings, "skills_enabled", True):
            return
        channel = resolve_text_channel(guild, settings.skill_panel_channel)
        if channel is None or payload.channel_id != channel.id:
            return
        tracked_id = self._panel_message_ids.get(guild.id)
        if tracked_id is not None and payload.message_id != tracked_id:
            return
        self._panel_message_ids.pop(guild.id, None)
        self._schedule_panel_refresh(guild)

    # ── helpers ──────────────────────────────────────────────

    @staticmethod
    def _skill_category_name(
        name: str, skill_prefix: str, emoji: str | None = None
    ) -> str:
        return SkillService.skill_category_name(name, skill_prefix, emoji)

    @staticmethod
    def _find_category(
        guild: discord.Guild, name: str, skill_prefix: str
    ) -> discord.CategoryChannel | None:
        return SkillService.find_category(guild, name, skill_prefix)

    @staticmethod
    def _find_role(
        guild: discord.Guild, name: str, skill_prefix: str
    ) -> discord.Role | None:
        return SkillService.find_role(guild, name, skill_prefix)

    @staticmethod
    def _auto_skill_role_color(name: str) -> discord.Colour:
        palette = [
            discord.Colour.blue(),
            discord.Colour.green(),
            discord.Colour.purple(),
            discord.Colour.orange(),
            discord.Colour.teal(),
            discord.Colour.magenta(),
            discord.Colour.gold(),
        ]
        index = sum(ord(ch) for ch in name.strip().lower()) % len(palette)
        return palette[index]

    async def _skill_autocomplete(
        self, interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        """Autocomplete for skill names based on existing categories."""
        settings = await self.bot.guild_settings_service.get(interaction.guild_id)
        choices = []
        for cat in interaction.guild.categories:
            if cat.name.startswith(settings.skill_prefix):
                skill_name = cat.name.removeprefix(settings.skill_prefix).split(" ")[0]
                if current.lower() in skill_name.lower():
                    choices.append(app_commands.Choice(name=skill_name, value=skill_name))
        return choices[:25]

    # ── /skill create ────────────────────────────────────────

    @app_commands.command(
        name="create",
        description="建立新湯技（包含專屬身分組、分類、論壇/聊天/語音頻道及邀請碼）",
    )
    @app_commands.describe(
        name="湯技名稱（例如：遊戲術、墨繪術）",
        emoji="湯技專屬 emoji 圖示（選填）",
    )
    @app_commands.checks.has_permissions(manage_roles=True)
    async def skill_create(
        self,
        interaction: discord.Interaction,
        name: str,
        emoji: str | None = None,
    ):
        await interaction.response.defer(ephemeral=True)
        guild = interaction.guild
        settings = await self.bot.guild_settings_service.get(guild.id)

        # Check if skill already exists
        if self._find_category(guild, name, settings.skill_prefix):
            await interaction.followup.send(f"❌ 湯技 **{name}** 已經存在。")
            return

        # 1. Create role
        role_name = name.strip()
        if not role_name.startswith(settings.skill_prefix):
            role_name = f"{settings.skill_prefix}{role_name}"
        role = await guild.create_role(
            name=role_name,
            colour=self._auto_skill_role_color(name),
            mentionable=True,
            reason=f"Skill create by {interaction.user}",
        )

        # 2. Create category with permission overrides
        overwrites = self._skill_overwrites(guild, role)
        category_name = self._skill_category_name(
            name, settings.skill_prefix, emoji
        )
        category = await guild.create_category(
            name=category_name,
            overwrites=overwrites,
            reason=f"Skill create by {interaction.user}",
        )

        # 3. Create discussion + chat channels
        await category.create_forum(f"{name}-討論")
        await category.create_text_channel(f"{name}-聊天")

        # 4. Create voice trigger channel
        await category.create_voice_channel(settings.auto_voice_trigger)

        invite_code = self.skill_service.set_invite_code(guild.id, name)

        dm_status_text = "✅ 已將邀請碼私訊給你。"
        dm_failed = False
        try:
            await interaction.user.send(
                f"你建立的湯技 **{name}** 邀請碼為：`{invite_code}`\n"
                f"伺服器：**{guild.name}**\n"
                "可使用 `/skill info` 查看或重新產生邀請碼。"
            )
        except (discord.Forbidden, discord.HTTPException):
            dm_failed = True
            dm_status_text = "⚠️ 無法私訊你邀請碼（請確認已開啟私訊）。"

        create_msg = (
            f"✅ 湯技 **{name}** 已建立！\n"
            f"　• 角色：{role.mention}\n"
            f"　• 分類：{category_name}\n"
            f"　• 頻道：{name}-討論（論壇）、#{name}-聊天\n"
            f"　• 語音：{settings.auto_voice_trigger}\n"
            f"　• 邀請碼通知：{dm_status_text}"
        )
        if dm_failed:
            create_msg += f"\n　• 備援顯示邀請碼：`{invite_code}`"

        await interaction.followup.send(create_msg, ephemeral=True)
        await self._refresh_panel(guild, settings)

    # ── /skill delete ────────────────────────────────────────

    @app_commands.command(
        name="delete",
        description="刪除指定湯技（包含身分組、分類、所有相關頻道與邀請碼）",
    )
    @app_commands.describe(name="要刪除的湯技名稱")
    @app_commands.checks.has_permissions(manage_roles=True)
    @app_commands.autocomplete(name=_skill_autocomplete)
    async def skill_delete(self, interaction: discord.Interaction, name: str):
        await interaction.response.defer(ephemeral=True)
        guild = interaction.guild
        settings = await self.bot.guild_settings_service.get(guild.id)

        category = self._find_category(guild, name, settings.skill_prefix)
        if not category:
            await interaction.followup.send(f"❌ 找不到湯技 **{name}**。")
            return

        # Delete all channels in category
        for channel in category.channels:
            await channel.delete(reason=f"Skill delete by {interaction.user}")
        await category.delete(reason=f"Skill delete by {interaction.user}")

        # Delete role
        role = self._find_role(guild, name, settings.skill_prefix)
        if role:
            await role.delete(reason=f"Skill delete by {interaction.user}")

        self.skill_service.delete_invite_code(guild.id, name)

        await interaction.followup.send(f"✅ 湯技 **{name}** 已刪除（角色 + 分類 + 所有頻道）。")
        await self._refresh_panel(guild, settings)

    # ── /skill join ──────────────────────────────────────────

    @app_commands.command(
        name="join",
        description="輸入邀請碼加入指定湯技身分組與專屬頻道",
    )
    @app_commands.describe(code="湯技 8 碼專屬邀請碼")
    async def skill_join(self, interaction: discord.Interaction, code: str):
        guild = interaction.guild
        settings = await self.bot.guild_settings_service.get(guild.id)
        matched = self.skill_service.find_skill_by_code(
            guild, code, settings.skill_prefix
        )

        if not matched:
            await interaction.response.send_message(
                "❌ 邀請碼無效，請向管理員確認最新邀請碼。", ephemeral=True
            )
            return

        name, role = matched

        if role in interaction.user.roles:
            await interaction.response.send_message(
                f"⚠️ 你已經擁有 **{name}** 角色了。", ephemeral=True
            )
            return

        await interaction.user.add_roles(role, reason="Skill join")
        await interaction.response.send_message(
            f"✅ 你已加入湯技 **{name}**！", ephemeral=True
        )

    # ── /skill info ──────────────────────────────────────────

    @app_commands.command(
        name="info",
        description="查看湯技詳細資訊（邀請碼、身分組、分類）並可選擇重新產生邀請碼",
    )
    @app_commands.describe(
        name="湯技名稱",
        regenerate_invite="是否立即重新產生並更換邀請碼（預設 False）",
    )
    @app_commands.checks.has_permissions(manage_roles=True)
    @app_commands.autocomplete(name=_skill_autocomplete)
    async def skill_info(
        self,
        interaction: discord.Interaction,
        name: str,
        regenerate_invite: bool = False,
    ):
        await interaction.response.defer(ephemeral=True)
        guild = interaction.guild
        settings = await self.bot.guild_settings_service.get(guild.id)

        category = self._find_category(guild, name, settings.skill_prefix)
        role = self._find_role(guild, name, settings.skill_prefix)

        if not category and not role:
            await interaction.followup.send(f"❌ 找不到湯技 **{name}**。", ephemeral=True)
            return

        skill_name = name.strip()
        if regenerate_invite:
            invite_code = self.skill_service.set_invite_code(guild.id, skill_name)
        else:
            invite_code = self.skill_service.ensure_invite_code(guild.id, skill_name)

        role_mention = role.mention if role else "（找不到對應角色）"
        role_name = role.name if role else "（找不到對應角色）"
        category_name = (
            category.name if category else f"{settings.skill_prefix}{skill_name}"
        )
        regen_text = "（已重新產生）" if regenerate_invite else ""

        await interaction.followup.send(
            f"📌 湯技 **{skill_name}** 詳情\n"
            f"　• 邀請碼：`{invite_code}` {regen_text}\n"
            f"　• 權限角色：{role_mention}\n"
            f"　• 角色名稱：`{role_name}`\n"
            f"　• 分類：`{category_name}`",
            ephemeral=True,
        )

    # ── /skill regen ────────────────────────────────────────

    @app_commands.command(
        name="regen",
        description="為指定湯技重新產生新的邀請碼（舊邀請碼將立即作廢）",
    )
    @app_commands.describe(name="湯技名稱")
    @app_commands.checks.has_permissions(manage_roles=True)
    @app_commands.autocomplete(name=_skill_autocomplete)
    async def skill_regen(self, interaction: discord.Interaction, name: str):
        await interaction.response.defer(ephemeral=True)
        guild = interaction.guild
        settings = await self.bot.guild_settings_service.get(guild.id)

        role = self._find_role(guild, name, settings.skill_prefix)
        if not role:
            await interaction.followup.send(f"❌ 找不到湯技角色 **{name}**。")
            return

        new_code = self.skill_service.set_invite_code(guild.id, name)
        await interaction.followup.send(
            f"✅ **{name}** 邀請碼已重新產生：`{new_code}`"
        )

    # ── /skill leave ─────────────────────────────────────────

    @app_commands.command(
        name="leave",
        description="離開指定湯技身分組並移除專屬頻道存取權",
    )
    @app_commands.describe(name="要離開的湯技名稱")
    @app_commands.autocomplete(name=_skill_autocomplete)
    async def skill_leave(self, interaction: discord.Interaction, name: str):
        guild = interaction.guild
        settings = await self.bot.guild_settings_service.get(guild.id)
        role = self._find_role(guild, name, settings.skill_prefix)

        if not role:
            await interaction.response.send_message(
                f"❌ 找不到湯技角色 **{name}**。", ephemeral=True
            )
            return

        if role not in interaction.user.roles:
            await interaction.response.send_message(
                f"⚠️ 你沒有 **{name}** 角色。", ephemeral=True
            )
            return

        await interaction.user.remove_roles(role, reason="Skill leave")
        await interaction.response.send_message(
            f"✅ 你已離開湯技 **{name}**。", ephemeral=True
        )

    # ── /skill list ──────────────────────────────────────────

    @app_commands.command(
        name="list",
        description="列出伺服器中所有的湯技身分組與目前成員人數",
    )
    async def skill_list(self, interaction: discord.Interaction):
        guild = interaction.guild
        settings = await self.bot.guild_settings_service.get(guild.id)
        skills = []

        for skill_name, emoji in self._get_skills(guild, settings):
            role = self.skill_service.find_role(
                guild, skill_name, settings.skill_prefix, emoji
            )
            member_count = len(role.members) if role else 0
            prefix = f"{emoji} " if emoji else ""
            skills.append(f"• {prefix}**{skill_name}** — {member_count} 位成員")

        if not skills:
            await interaction.response.send_message("目前沒有任何湯技。", ephemeral=True)
            return

        embed = discord.Embed(
            title="🎯 湯技列表",
            description="\n".join(skills),
            color=discord.Color.blue(),
        )
        await interaction.response.send_message(embed=embed)

    # ── /skill setup ─────────────────────────────────────────

    @app_commands.command(
        name="setup",
        description="檢查既有湯技並自動補齊缺失的頻道（論壇/聊天/語音觸發）與同步身分組權限",
    )
    @app_commands.checks.has_permissions(manage_roles=True)
    async def skill_setup(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        guild = interaction.guild
        settings = await self.bot.guild_settings_service.get(guild.id)
        results = []

        for cat in guild.categories:
            if not cat.name.startswith(settings.skill_prefix):
                continue

            skill_display = cat.name.removeprefix(settings.skill_prefix)
            parts = skill_display.strip().split(" ", 1)
            skill_name = parts[0].strip()
            skill_emoji = parts[1].strip() if len(parts) > 1 else None
            added = []

            role = self.skill_service.find_role(
                guild, skill_name, settings.skill_prefix, skill_emoji
            )
            if role:
                await self._apply_skill_permissions(
                    cat,
                    role,
                    reason=f"Skill setup permission sync by {interaction.user}",
                )
                if not self.skill_service.get_invite_code(guild.id, skill_name):
                    new_code = self.skill_service.set_invite_code(guild.id, skill_name)
                    results.append(
                        f"**{skill_display}**：補發邀請碼 `{new_code}`"
                    )
            else:
                results.append(
                    f"**{skill_display}**：找不到對應角色，略過權限同步"
                )

            # Check and create missing discussion/chat channels
            existing_names = [ch.name for ch in cat.channels]
            discussion_name = f"{skill_name}-討論"
            discussion_channel = discord.utils.get(cat.channels, name=discussion_name)
            if not discussion_channel:
                await cat.create_forum(discussion_name)
                added.append(f"{discussion_name}（論壇）")
            elif isinstance(discussion_channel, discord.TextChannel):
                legacy_name = f"{discussion_name}-舊文字"
                if legacy_name in existing_names:
                    legacy_name = f"{discussion_name}-legacy"
                await discussion_channel.edit(
                    name=legacy_name,
                    reason=f"Skill setup migrate forum by {interaction.user}",
                )
                await cat.create_forum(discussion_name)
                added.append(f"{discussion_name}（論壇，已保留舊頻道 #{legacy_name}）")
            if f"{skill_name}-聊天" not in existing_names:
                await cat.create_text_channel(f"{skill_name}-聊天")
                added.append(f"#{skill_name}-聊天")

            # Check and create missing voice trigger
            has_voice_trigger = any(
                ch.name == settings.auto_voice_trigger for ch in cat.voice_channels
            )
            if not has_voice_trigger:
                await cat.create_voice_channel(settings.auto_voice_trigger)
                added.append(settings.auto_voice_trigger)

            if added:
                results.append(f"**{skill_display}**：{', '.join(added)}")

        if results:
            await interaction.followup.send(
                "✅ 已補建以下頻道：\n" + "\n".join(f"　{r}" for r in results)
            )
        else:
            await interaction.followup.send("✅ 所有湯技的頻道都已齊全，無需補建。")
        await self._refresh_panel(guild, settings)

    # ── /skill panel ─────────────────────────────────────────

    @app_commands.command(
        name="panel",
        description="在當前頻道發送湯技互動選單面板（可點擊按鈕加入或離開湯技）",
    )
    @app_commands.checks.has_permissions(manage_roles=True)
    async def skill_panel(self, interaction: discord.Interaction):
        guild = interaction.guild
        settings = await self.bot.guild_settings_service.get(guild.id)
        skills = self._get_panel_skills(guild, settings)

        if not skills:
            await interaction.response.send_message(
                "❌ 面板設定中沒有可用的湯技，請先在 Web 後台設定面板顯示清單。",
                ephemeral=True,
            )
            return

        embed = self._build_panel_embed(skills, guild, settings)
        view = SkillPanelView(self.bot, self.skill_service, skills)
        await interaction.channel.send(embed=embed, view=view)
        await interaction.response.send_message("✅ 湯技面板已發送！", ephemeral=True)

    # ── Error handlers ───────────────────────────────────────

    @skill_create.error
    @skill_delete.error
    @skill_info.error
    @skill_regen.error
    @skill_setup.error
    @skill_panel.error
    async def permission_error(
        self, interaction: discord.Interaction, error: app_commands.AppCommandError
    ):
        if isinstance(error, app_commands.MissingPermissions):
            if interaction.response.is_done():
                await interaction.followup.send("🚫 你需要「管理角色」權限才能使用此指令。", ephemeral=True)
            else:
                await interaction.response.send_message("🚫 你需要「管理角色」權限才能使用此指令。", ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(SkillCommands(bot))

