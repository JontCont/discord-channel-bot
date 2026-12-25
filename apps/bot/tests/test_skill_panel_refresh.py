import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import discord

from cogs.slash.skill_commands import SkillCommands
from models.guild_settings import GuildSettings


def _async_iter(items):
    async def _gen():
        for item in items:
            yield item

    return _gen()


def _make_channel_mock(channel_id: int, name: str, *, is_category: bool = False):
    spec = discord.CategoryChannel if is_category else discord.TextChannel
    channel = Mock(spec=spec)
    channel.id = channel_id
    channel.name = name
    return channel


def _make_role_mock(name: str, members: list | None = None):
    role = Mock(spec=discord.Role)
    role.name = name
    role.members = members if members is not None else []
    return role


class SkillPanelAutoRefreshTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.settings = GuildSettings(
            skills_enabled=True,
            skill_prefix="湯技：",
            skill_panel_channel="🎯｜社群入口",
            skill_panel_direct_join_skills=("遊戲術",),
        )
        self.settings_service = Mock()
        self.settings_service.get = AsyncMock(side_effect=lambda _guild_id: self.settings)

        self.guild = Mock(spec=discord.Guild)
        self.guild.id = 100
        self.panel_channel = _make_channel_mock(500, "🎯｜社群入口")
        self.panel_channel.guild = self.guild
        self.skill_category = _make_channel_mock(600, "湯技：遊戲術 🎮", is_category=True)
        self.skill_category.guild = self.guild
        self.guild.text_channels = [self.panel_channel]
        self.guild.categories = [self.skill_category]
        self.guild.roles = [_make_role_mock("湯技：遊戲術")]

        self.bot = Mock()
        self.bot.user = Mock()
        self.bot.guild_settings_service = self.settings_service
        self.bot.get_guild = Mock(side_effect=lambda gid: self.guild if gid == 100 else None)
        self.bot.add_view = Mock()

        self.cog = SkillCommands(self.bot)

    async def asyncTearDown(self):
        await self.cog.cog_unload()

    async def test_schedule_panel_refresh_debounces_and_cog_unload_cancels(self):
        refreshed = []

        async def fake_refresh(guild, settings=None):
            refreshed.append((guild.id, settings))

        self.cog._refresh_panel = AsyncMock(side_effect=fake_refresh)

        self.cog._schedule_panel_refresh(self.guild, delay=0.05)
        self.cog._schedule_panel_refresh(self.guild, delay=0.05)
        await asyncio.sleep(0.1)

        self.assertEqual(len(refreshed), 1)
        self.assertEqual(refreshed[0][0], 100)

        task = self.cog._schedule_panel_refresh(self.guild, delay=5.0)
        self.assertFalse(task.done())
        await self.cog.cog_unload()
        await asyncio.sleep(0)
        self.assertTrue(task.cancelled())
        self.assertEqual(self.cog._refresh_tasks, {})

    async def test_category_and_panel_channel_events_schedule_refresh(self):
        self.cog._schedule_panel_refresh = Mock()

        # Category create/delete matching prefix
        cat = _make_channel_mock(601, "湯技：繪畫 🎨", is_category=True)
        cat.guild = self.guild
        await self.cog.on_guild_channel_create(cat)
        await self.cog.on_guild_channel_delete(cat)
        self.assertEqual(self.cog._schedule_panel_refresh.call_count, 2)

        # Unrelated category ignored
        other_cat = _make_channel_mock(602, "一般聊天區", is_category=True)
        other_cat.guild = self.guild
        await self.cog.on_guild_channel_create(other_cat)
        self.assertEqual(self.cog._schedule_panel_refresh.call_count, 2)

        # Category rename (emoji edit / prefix gained / prefix removed)
        before_cat = _make_channel_mock(600, "湯技：遊戲術 🎮", is_category=True)
        after_cat = _make_channel_mock(600, "湯技：遊戲術 🕹️", is_category=True)
        after_cat.guild = self.guild
        await self.cog.on_guild_channel_update(before_cat, after_cat)
        self.assertEqual(self.cog._schedule_panel_refresh.call_count, 3)

        # Unchanged name (e.g. permission edit) ignored
        await self.cog.on_guild_channel_update(after_cat, after_cat)
        self.assertEqual(self.cog._schedule_panel_refresh.call_count, 3)

        # Panel channel rename triggers refresh
        before_tc = _make_channel_mock(500, "🎯｜社群入口")
        after_tc = _make_channel_mock(500, "舊入口")
        after_tc.guild = self.guild
        await self.cog.on_guild_channel_update(before_tc, after_tc)
        self.assertEqual(self.cog._schedule_panel_refresh.call_count, 4)

    async def test_role_create_delete_and_rename_schedule_refresh(self):
        self.cog._schedule_panel_refresh = Mock()

        skill_role = _make_role_mock("湯技：遊戲術")
        skill_role.guild = self.guild
        await self.cog.on_guild_role_create(skill_role)
        await self.cog.on_guild_role_delete(skill_role)
        self.assertEqual(self.cog._schedule_panel_refresh.call_count, 2)

        # Unrelated role ignored
        other_role = _make_role_mock("VIP")
        other_role.guild = self.guild
        await self.cog.on_guild_role_create(other_role)
        self.assertEqual(self.cog._schedule_panel_refresh.call_count, 2)

        # Role renamed from direct-join skill name to something else
        before_role = _make_role_mock("遊戲術")
        after_role = _make_role_mock("遊戲同好")
        after_role.guild = self.guild
        await self.cog.on_guild_role_update(before_role, after_role)
        self.assertEqual(self.cog._schedule_panel_refresh.call_count, 3)

        # Same name (e.g. color change) ignored
        await self.cog.on_guild_role_update(skill_role, skill_role)
        self.assertEqual(self.cog._schedule_panel_refresh.call_count, 3)

    async def test_on_raw_message_delete_handles_tracked_untracked_and_unrelated_messages(self):
        self.cog._schedule_panel_refresh = Mock()

        # Untracked ID in panel channel -> refreshes
        await self.cog.on_raw_message_delete(
            SimpleNamespace(guild_id=100, channel_id=500, message_id=9001)
        )
        self.cog._schedule_panel_refresh.assert_called_once_with(self.guild)

        # Tracked ID: unrelated message in same channel -> ignored
        self.cog._panel_message_ids[100] = 9002
        await self.cog.on_raw_message_delete(
            SimpleNamespace(guild_id=100, channel_id=500, message_id=9999)
        )
        self.assertEqual(self.cog._schedule_panel_refresh.call_count, 1)
        self.assertEqual(self.cog._panel_message_ids[100], 9002)

        # Tracked ID: panel message deleted -> clears ID and refreshes
        await self.cog.on_raw_message_delete(
            SimpleNamespace(guild_id=100, channel_id=500, message_id=9002)
        )
        self.assertEqual(self.cog._schedule_panel_refresh.call_count, 2)
        self.assertNotIn(100, self.cog._panel_message_ids)

        # Disabled skills -> ignored
        self.settings = GuildSettings(
            skills_enabled=False,
            skill_prefix="湯技：",
            skill_panel_channel="🎯｜社群入口",
            skill_panel_direct_join_skills=("遊戲術",),
        )
        await self.cog.on_raw_message_delete(
            SimpleNamespace(guild_id=100, channel_id=500, message_id=9003)
        )
        self.assertEqual(self.cog._schedule_panel_refresh.call_count, 2)

    async def test_refresh_panel_tracks_message_id_and_updates_existing_when_skills_empty(self):
        posted_message = Mock(spec=discord.Message)
        posted_message.id = 777
        posted_message.author = self.bot.user
        posted_message.embeds = [discord.Embed(title=self.settings.skill_panel_title)]
        posted_message.components = []
        posted_message.edit = AsyncMock()

        with patch(
            "cogs.slash.skill_commands.upsert_panel",
            new_callable=AsyncMock,
            return_value=posted_message,
        ) as upsert_mock:
            await self.cog._refresh_panel(self.guild, self.settings)

        upsert_mock.assert_awaited_once()
        self.assertEqual(self.cog._panel_message_ids[100], 777)

        # Now clear direct-join skills: existing panel should be edited with empty buttons
        empty_settings = GuildSettings(
            skills_enabled=True,
            skill_prefix="湯技：",
            skill_panel_channel="🎯｜社群入口",
            skill_panel_direct_join_skills=(),
        )
        self.panel_channel.pins = Mock(return_value=_async_iter([posted_message]))
        self.panel_channel.send = AsyncMock()

        await self.cog._refresh_panel(self.guild, empty_settings)

        posted_message.edit.assert_awaited_once()
        edited_view = posted_message.edit.call_args.kwargs["view"]
        self.assertEqual(edited_view.children, [])
        self.panel_channel.send.assert_not_awaited()

    async def test_refresh_panel_skips_send_when_skills_empty_and_no_existing_panel(self):
        empty_settings = GuildSettings(
            skills_enabled=True,
            skill_prefix="湯技：",
            skill_panel_channel="🎯｜社群入口",
            skill_panel_direct_join_skills=(),
        )
        self.panel_channel.pins = Mock(return_value=_async_iter([]))
        self.panel_channel.history = Mock(return_value=_async_iter([]))
        self.panel_channel.send = AsyncMock()

        result = await self.cog._refresh_panel(self.guild, empty_settings)

        self.assertIsNone(result)
        self.panel_channel.send.assert_not_awaited()

    async def test_skill_setup_refreshes_panel(self):
        self.cog._refresh_panel = AsyncMock()
        self.guild.categories = []
        interaction = Mock(spec=discord.Interaction)
        interaction.guild = self.guild
        interaction.response = Mock()
        interaction.response.defer = AsyncMock()
        interaction.followup = Mock()
        interaction.followup.send = AsyncMock()

        await self.cog.skill_setup.callback(self.cog, interaction)

        self.cog._refresh_panel.assert_awaited_once_with(self.guild, self.settings)

    async def test_skill_panel_channel_resolves_by_numeric_id(self):
        self.settings = GuildSettings(
            skills_enabled=True,
            skill_prefix="湯技：",
            skill_panel_channel="500",
            skill_panel_direct_join_skills=("遊戲術",),
        )
        posted_message = Mock(spec=discord.Message)
        posted_message.id = 888

        with patch(
            "cogs.slash.skill_commands.upsert_panel",
            new_callable=AsyncMock,
            return_value=posted_message,
        ) as upsert_mock:
            await self.cog._refresh_panel(self.guild, self.settings)

        upsert_mock.assert_awaited_once()
        self.assertEqual(upsert_mock.call_args.args[1], self.panel_channel)
        self.assertTrue(self.cog._is_relevant_channel_name(self.panel_channel, self.settings))

        self.cog._schedule_panel_refresh = Mock()
        await self.cog.on_raw_message_delete(
            SimpleNamespace(guild_id=100, channel_id=500, message_id=888)
        )
        self.cog._schedule_panel_refresh.assert_called_once_with(self.guild)


if __name__ == "__main__":
    unittest.main()
