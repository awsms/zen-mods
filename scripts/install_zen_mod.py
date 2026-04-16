#!/usr/bin/env python3

import argparse
import json
import os
import shutil
import sys
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Install a local Zen mod into a Zen profile by symlinking the mod "
            "folder and updating zen-themes.json."
        )
    )
    parser.add_argument(
        "profile",
        help="Path to the Zen profile directory, e.g. ~/.zen/<profile>",
    )
    parser.add_argument(
        "mod",
        help="Path to the local mod directory or its theme.json file",
    )
    parser.add_argument(
        "--id",
        dest="mod_id",
        help="Mod UUID to register when theme.json is missing",
    )
    parser.add_argument(
        "--name",
        help="Display name to register when theme.json is missing",
    )
    parser.add_argument(
        "--author",
        default="",
        help="Author to register when theme.json is missing",
    )
    parser.add_argument(
        "--description",
        default="",
        help="Description to register when theme.json is missing",
    )
    parser.add_argument(
        "--version",
        default="1.0.0",
        help="Version to register when theme.json is missing",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Replace an existing installed mod directory or symlink for the same UUID",
    )
    return parser.parse_args()


def fail(message: str) -> "NoReturn":
    print(f"error: {message}", file=sys.stderr)
    raise SystemExit(1)


def resolve_mod_dir(mod_arg: str) -> Path:
    mod_path = Path(mod_arg).expanduser().resolve()
    if not mod_path.exists():
        fail(f"mod path does not exist: {mod_path}")

    if mod_path.is_file():
        if mod_path.name != "theme.json":
            fail(f"expected a mod directory or theme.json, got file: {mod_path}")
        mod_dir = mod_path.parent
    else:
        mod_dir = mod_path

    chrome_css = mod_dir / "chrome.css"
    if not chrome_css.is_file():
        fail(f"missing chrome.css in mod directory: {mod_dir}")

    return mod_dir


def load_theme_manifest(mod_dir: Path) -> dict | None:
    theme_json = mod_dir / "theme.json"
    if not theme_json.is_file():
        return None

    try:
        data = json.loads(theme_json.read_text())
    except json.JSONDecodeError as exc:
        fail(f"invalid JSON in {theme_json}: {exc}")

    if not isinstance(data, dict):
        fail(f"theme.json must contain an object: {theme_json}")

    mod_id = data.get("id")
    if not isinstance(mod_id, str) or not mod_id.strip():
        fail(f"theme.json is missing a valid string id: {theme_json}")

    name = data.get("name")
    if not isinstance(name, str) or not name.strip():
        fail(f"theme.json is missing a valid string name: {theme_json}")

    return data


def infer_metadata(args: argparse.Namespace, mod_dir: Path, theme: dict | None) -> dict:
    if theme is not None:
        return theme

    if not args.mod_id:
        fail("theme.json is missing, so --id is required")

    name = args.name or mod_dir.name
    if not name.strip():
        fail("theme.json is missing, so provide a non-empty --name")

    return {
        "id": args.mod_id,
        "name": name,
        "description": args.description,
        "author": args.author,
        "version": args.version,
    }


def ensure_profile(profile_arg: str) -> Path:
    profile_dir = Path(profile_arg).expanduser().resolve()
    if not profile_dir.is_dir():
        fail(f"profile directory does not exist: {profile_dir}")
    return profile_dir


def ensure_symlink(source_mod_dir: Path, dest_mod_dir: Path, force: bool) -> None:
    dest_parent = dest_mod_dir.parent
    dest_parent.mkdir(parents=True, exist_ok=True)

    if dest_mod_dir.exists() or dest_mod_dir.is_symlink():
        if dest_mod_dir.is_symlink():
            current_target = Path(os.readlink(dest_mod_dir))
            resolved_target = (dest_mod_dir.parent / current_target).resolve()
            if resolved_target == source_mod_dir:
                return
            if not force:
                fail(
                    f"{dest_mod_dir} already points to {resolved_target}. "
                    "Use --force to replace it."
                )
            dest_mod_dir.unlink()
        else:
            if not force:
                fail(
                    f"{dest_mod_dir} already exists and is not a symlink. "
                    "Use --force to replace it."
                )
            shutil.rmtree(dest_mod_dir)

    dest_mod_dir.symlink_to(source_mod_dir, target_is_directory=True)


def load_existing_mods(mods_file: Path) -> dict:
    if not mods_file.exists():
        return {}

    try:
        data = json.loads(mods_file.read_text())
    except json.JSONDecodeError as exc:
        fail(f"invalid JSON in {mods_file}: {exc}")

    if not isinstance(data, dict):
        fail(f"{mods_file} must contain a JSON object")

    return data


def build_mod_entry(theme: dict, mod_dir: Path) -> dict:
    entry = {
        "id": theme["id"],
        "name": theme["name"],
        "description": theme.get("description", ""),
        "author": theme.get("author", ""),
        "version": str(theme.get("version", "0.0.0")),
        "enabled": True,
    }

    if (mod_dir / "preferences.json").is_file():
        entry["preferences"] = True

    for optional_key in ("homepage", "image", "tags", "createdAt", "updatedAt"):
        value = theme.get(optional_key)
        if value is not None:
            entry[optional_key] = value

    return entry


def write_mods_file(mods_file: Path, mods: dict) -> None:
    mods_file.write_text(json.dumps(mods, indent=2, sort_keys=True) + "\n")


def main() -> int:
    args = parse_args()

    profile_dir = ensure_profile(args.profile)
    source_mod_dir = resolve_mod_dir(args.mod)
    theme = infer_metadata(args, source_mod_dir, load_theme_manifest(source_mod_dir))

    mods_root = profile_dir / "chrome" / "zen-themes"
    dest_mod_dir = mods_root / theme["id"]
    mods_file = profile_dir / "zen-themes.json"

    ensure_symlink(source_mod_dir, dest_mod_dir, args.force)

    mods = load_existing_mods(mods_file)
    mods[theme["id"]] = build_mod_entry(theme, source_mod_dir)
    write_mods_file(mods_file, mods)

    print(f"Installed {theme['name']} ({theme['id']})")
    print(f"Profile: {profile_dir}")
    print(f"Symlink: {source_mod_dir} -> {dest_mod_dir}")
    print(f"Updated: {mods_file}")
    print("Restart Zen to rebuild zen-themes.css.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
