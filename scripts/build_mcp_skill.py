#!/usr/bin/env python3
"""Build the self-contained Delpha skill bundle served over MCP."""

import argparse
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import posixpath
from urllib.parse import quote, unquote, urlsplit, urlunsplit

from check_release import LINK, ROOT, check_file
from sync_skills import tree


MAIN = "delpha/SKILL.md"
ROUTING = "delpha-gtm-account-routing/SKILL.md"
ROUTING_REF = "delpha/references/routing.md"
WORKFLOWS = {
    ROUTING: ROUTING_REF,
    "find-email/SKILL.md": "delpha/references/find-email.md",
}
DISCOVERY = " Includes new-logo, territory and CRM-routing decisions. Covers work email recovery."
MCP_CONNECTION = (
    "Use the current Delpha MCP connection and only the tools it exposes. "
    "If a tool is missing, report the limitation. Stay on the current endpoint. "
    "Do not request credentials or submit via REST to bypass a missing tool."
)


def build(output: Path, skills: Path = ROOT / "skills") -> None:
    sources = {}
    entrypoints = {MAIN, *WORKFLOWS}
    for entrypoint in sorted(entrypoints):
        folder = PurePosixPath(entrypoint).parent.name
        directory = skills / folder
        if directory.is_symlink():
            raise ValueError(f"Symlinks are not allowed: {directory}")
        for path, data in tree(directory).items():
            source = (PurePosixPath(folder) / path.as_posix()).as_posix()
            if source not in entrypoints and (
                folder != "delpha" or path.parent.as_posix() != "references" or path.suffix != ".md"
            ):
                raise ValueError(f"Unexpected skill file: {source}")
            sources[source] = data.decode("utf-8").replace("\r\n", "\n")

    destinations = {source: WORKFLOWS.get(source, source) for source in sources}
    if not entrypoints <= sources.keys():
        raise ValueError("All canonical SKILL.md files are required")
    if len(set(destinations.values())) != len(destinations):
        raise ValueError("Multiple source files map to the same bundle path")

    bundle = {}
    for source, body in sorted(sources.items()):
        target = destinations[source]
        problems = check_file(skills, skills / source, body)
        if problems:
            raise ValueError(f"{source}: {', '.join(problems)}")
        if source in entrypoints:
            opening, frontmatter, content = body.split("---\n", 2)
            if source in WORKFLOWS:
                body = content.lstrip("\n")
            else:
                fields = frontmatter.splitlines(keepends=True)
                for index, field in enumerate(fields):
                    if field.startswith("description:"):
                        fields[index] = field.rstrip("\n") + DISCOVERY + "\n"
                body = (
                    opening + "---\n" + "".join(fields) + "---\n\n"
                    + MCP_CONNECTION + "\n\n" + content.lstrip("\n")
                )

        def rewrite_link(match):
            link = match.group(1)
            parts = urlsplit(link)
            if parts.scheme or parts.netloc or not parts.path:
                return match.group(0)
            linked = posixpath.normpath(posixpath.join(posixpath.dirname(source), unquote(parts.path)))
            if linked not in destinations:
                raise ValueError(f"{source}: link outside the skill bundle: {link}")
            relative = posixpath.relpath(destinations[linked], posixpath.dirname(target))
            rewritten = urlunsplit(("", "", quote(relative), parts.query, parts.fragment))
            return match.group(0)[:match.start(1) - match.start()] + rewritten + ")"

        bundle[target] = LINK.sub(rewrite_link, body).encode("utf-8")

    if output.is_symlink() or (output.exists() and (not output.is_dir() or any(output.iterdir()))):
        raise ValueError(f"Bundle output must be an empty directory: {output}")
    output.mkdir(parents=True, exist_ok=True)
    for name, data in sorted(bundle.items()):
        path = output / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    manifest = {name: sha256(data).hexdigest() for name, data in bundle.items()}
    (output / "manifest.json").write_bytes((json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        build(args.output)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
