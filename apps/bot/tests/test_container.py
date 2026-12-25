import tempfile
import unittest
from pathlib import Path

from core.container import ServiceContainer


class ServiceContainerLifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def test_create_init_and_close_succeed_for_all_dependencies(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            container = ServiceContainer.create(
                settings_db_path=str(root / "settings.db"),
                leveling_db_path=str(root / "leveling.db"),
                introduction_db_path=str(root / "introductions.db"),
                skill_invite_db_path=str(root / "skill_invites.json"),
                room_registry_path=str(root / "room_registry.json"),
                rss_feed_db_path=str(root / "rss_feeds.db"),
            )

            await container.init()
            try:
                settings = await container.guild_settings_service.get(1)
                self.assertTrue(settings.rss_feeds_enabled)
                rules = await container.rss_feed_service.list_rules(1)
                self.assertEqual(rules, [])
                self.assertIsNone(container.skill_invite_repo.get(1, "鍛造術"))
                self.assertEqual(container.room_registry.entries(), ())
            finally:
                await container.close()


if __name__ == "__main__":
    unittest.main()
