import importlib.util
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "update_release", ROOT / ".github/scripts/update-release.py"
)
updater = importlib.util.module_from_spec(spec)
spec.loader.exec_module(updater)


class ReleaseUpdateTests(unittest.TestCase):
    def setUp(self):
        self.recipe = (
            "version: '2026.49.1'\n"
            "    source-tag: '2026.49.1'\n"
            '      test "$(git rev-parse HEAD)" = ' + 'a' * 40 + '\n'
            "# Preserve unrelated packaging exactly.\n"
        )
        self.release = {"tag_name": "2026.50.1", "draft": False, "prerelease": False}

    def test_updates_all_pins_and_preserves_other_content(self):
        result, previous, changed = updater.update_recipe(self.recipe, self.release, 'b' * 40)
        self.assertEqual(result, self.recipe.replace('2026.49.1', '2026.50.1').replace('a' * 40, 'b' * 40))
        self.assertEqual(previous, '2026.49.1')
        self.assertTrue(changed)
        self.assertEqual(updater.update_recipe(result, self.release, 'b' * 40), (result, '2026.50.1', False))

    def test_downgrade_and_moved_tag_fail(self):
        for tag in ('2026.48.9', '2026.49.1'):
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                updater.update_recipe(self.recipe, {"tag_name": tag}, 'b' * 40)

    def test_numeric_version_comparison(self):
        recipe = self.recipe.replace('2026.49.1', '2026.9.1')
        self.assertTrue(updater.update_recipe(recipe, self.release, 'b' * 40)[2])

    def test_unexpected_recipe_fails_without_partial_update(self):
        for recipe in (self.recipe.replace('source-tag:', 'source-branch:'),
                       self.recipe.replace("source-tag: '2026.49.1'", "source-tag: '2026.49.0'"),
                       self.recipe + "version: '2026.49.1'\n"):
            with self.subTest(recipe=recipe), self.assertRaises(ValueError):
                updater.update_recipe(recipe, self.release, 'b' * 40)

    def test_invalid_release_metadata_fails(self):
        for release in ({"tag_name": "$(echo bad)"},
                        {**self.release, "draft": True},
                        {**self.release, "prerelease": True}):
            with self.subTest(release=release), self.assertRaises(ValueError):
                updater.update_recipe(self.recipe, release, 'b' * 40)
        with self.assertRaises(ValueError):
            updater.update_recipe(self.recipe, self.release, 'not-a-commit')


if __name__ == '__main__':
    unittest.main()
