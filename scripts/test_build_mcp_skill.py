from hashlib import sha256
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from urllib.parse import unquote, urlsplit

from build_mcp_skill import MAIN, MCP_CONNECTION, ROUTING_REF, build
from check_release import LINK, ROOT


class BundleTests(unittest.TestCase):
    def test_bundle_is_self_contained_and_deterministic(self):
        with TemporaryDirectory() as directory:
            output = Path(directory) / "bundle"
            build(output)
            manifest_bytes = (output / "manifest.json").read_bytes()
            manifest = json.loads(manifest_bytes)
            references = ROOT.glob("skills/delpha/references/*.md")
            email_ref = "delpha/references/find-email.md"
            expected = {MAIN, ROUTING_REF, email_ref, *(f"delpha/references/{path.name}" for path in references)}
            self.assertEqual(set(manifest), expected)
            self.assertEqual(
                {path.relative_to(output).as_posix() for path in output.rglob("*") if path.is_file()},
                expected | {"manifest.json"},
            )
            source_links = sum(
                1
                for path in ROOT.glob("skills/*/**/*.md")
                for link in LINK.findall(path.read_text(encoding="utf-8"))
                if (parts := urlsplit(link)).path and not parts.scheme and not parts.netloc
            )
            bundle_links = 0
            for name, digest in manifest.items():
                source = output / name
                data = source.read_bytes()
                self.assertEqual(digest, sha256(data).hexdigest())
                for link in LINK.findall(data.decode("utf-8")):
                    parts = urlsplit(link)
                    if parts.scheme or parts.netloc or not parts.path:
                        continue
                    bundle_links += 1
                    target = (source.parent / unquote(parts.path)).resolve()
                    self.assertIn(target.relative_to(output.resolve()).as_posix(), manifest)

            self.assertEqual(bundle_links, source_links)
            main = (output / MAIN).read_text(encoding="utf-8")
            routing = (output / ROUTING_REF).read_text(encoding="utf-8")
            self.assertTrue(main.startswith("---\nname: delpha\n"))
            self.assertIn("new-logo, territory and CRM-routing decisions", main.split("---\n", 2)[1])
            self.assertTrue(main.split("---\n", 2)[2].lstrip().startswith(MCP_CONNECTION))
            self.assertIn("[account-routing workflow](references/routing.md)", main)
            self.assertIn("](references/find-email.md)", main)
            email = (ROOT / "skills/find-email/SKILL.md").read_text(encoding="utf-8")
            self.assertEqual((output / email_ref).read_text(encoding="utf-8"), email.split("---\n", 2)[2].lstrip())
            self.assertTrue(routing.startswith("# Commercial-parent account routing\n"))
            self.assertIn("](account-matching.md)", routing)
            self.assertIn(
                "](routing.md)",
                (output / "delpha/references/ultimate-parent.md").read_text(encoding="utf-8"),
            )
            second = Path(directory) / "second"
            build(second)
            self.assertEqual((second / "manifest.json").read_bytes(), manifest_bytes)

    def test_rejects_link_outside_bundle(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            skills = root / "skills"
            shutil.copytree(ROOT / "skills", skills)
            path = skills / MAIN
            with path.open("a", encoding="utf-8") as skill:
                skill.write("\n[Skills index](../README.md)\n")
            with self.assertRaisesRegex(ValueError, "link outside the skill bundle"):
                build(root / "output", skills)
            self.assertFalse((root / "output").exists())

    def test_preserves_nonempty_output(self):
        with TemporaryDirectory() as directory:
            output = Path(directory)
            marker = output / "keep"
            marker.touch()
            with self.assertRaisesRegex(ValueError, "must be an empty directory"):
                build(output)
            self.assertEqual(list(output.iterdir()), [marker])


if __name__ == "__main__":
    unittest.main()
