#!/usr/bin/env python3
"""Move downloaded novel files to desktop.

This script moves the most recently downloaded novel
from the LNCrawl output directory to a new folder on the desktop.
"""

from __future__ import annotations

from datetime import datetime
import os
from pathlib import Path
import shutil
import sys


def get_desktop_path() -> Path:
    """Get the desktop path on Windows."""
    # Try common desktop locations
    desktop_paths = [
        Path.home() / "Desktop",
        Path.home() / "OneDrive" / "Desktop",
        Path(os.environ.get("USERPROFILE", "")) / "Desktop",
        Path(os.environ.get("USERPROFILE", "")) / "OneDrive" / "Desktop",
    ]

    for path in desktop_paths:
        if path.exists():
            return path

    # Fallback to home directory
    return Path.home()


def create_novel_folder(novel_title: str) -> Path:
    """Create a folder on the desktop for the novel."""
    desktop = get_desktop_path()

    # Clean title for folder name
    clean_title = novel_title
    # Remove invalid characters
    invalid_chars = '<>:"/\\|?*'
    for char in invalid_chars:
        clean_title = clean_title.replace(char, "_")

    # Add timestamp to avoid conflicts
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    folder_name = f"{clean_title}_{timestamp}"

    folder_path = desktop / folder_name
    folder_path.mkdir(parents=True, exist_ok=True)

    return folder_path


def find_latest_novel() -> tuple[Path, str]:
    """Find the most recently downloaded novel.

    Returns:
        Tuple of (artifacts_path, novel_title)
    """
    # Default LNCrawl output directory
    lncrawl_dir = Path.home() / "AppData" / "Roaming" / "LNCrawl" / "novels"

    if not lncrawl_dir.exists():
        raise FileNotFoundError(f"LNCrawl directory not found: {lncrawl_dir}")

    # Find the most recent novel session
    sessions = sorted(lncrawl_dir.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True)

    if not sessions:
        raise FileNotFoundError("No novel sessions found")

    latest_session = sessions[0]
    artifacts_dir = latest_session / "artifacts"

    if not artifacts_dir.exists():
        raise FileNotFoundError(f"Artifacts directory not found: {artifacts_dir}")

    # Try to extract novel title from the session
    novel_title = "Novel"
    meta_file = latest_session / "meta.txt"
    if meta_file.exists():
        try:
            with open(meta_file, "r", encoding="utf-8") as f:
                for line in f:
                    if line.startswith("title:"):
                        novel_title = line.split(":", 1)[1].strip()
                        break
        except Exception:
            pass

    return artifacts_dir, novel_title


def move_files(source_dir: Path, target_dir: Path) -> int:
    """Move files from source to target directory.

    Args:
        source_dir: Source directory
        target_dir: Target directory

    Returns:
        Number of files moved
    """
    # Find all artifact files
    artifact_files = list(source_dir.glob("*"))
    if not artifact_files:
        print("❌ No artifact files found")
        return 0

    print(f"\nMoving {len(artifact_files)} files to: {target_dir}")

    # Move files
    moved_count = 0
    for file in artifact_files:
        dest = target_dir / file.name
        print(f"  Moving: {file.name}")
        shutil.copy2(file, dest)
        moved_count += 1

    return moved_count


def main():
    print("=" * 60)
    print("Move Novel to Desktop")
    print("=" * 60)
    print()

    try:
        # Find the latest novel
        artifacts_dir, novel_title = find_latest_novel()
        print(f"📚 Found novel: {novel_title}")
        print(f"📁 Source: {artifacts_dir}")

        # Create output folder on desktop
        output_folder = create_novel_folder(novel_title)
        print(f"📁 Target: {output_folder}")
        print()

        # Move files
        moved_count = move_files(artifacts_dir, output_folder)

        if moved_count > 0:
            print(f"\n✅ Successfully moved {moved_count} files!")
            print(f"📁 Output folder: {output_folder}")

            # List the files
            print("\n📄 Files:")
            for file in output_folder.iterdir():
                size = file.stat().st_size
                if size > 1024 * 1024:
                    size_str = f"{size / 1024 / 1024:.2f} MB"
                elif size > 1024:
                    size_str = f"{size / 1024:.2f} KB"
                else:
                    size_str = f"{size} bytes"
                print(f"  - {file.name} ({size_str})")
        else:
            print("\n❌ No files were moved")

    except FileNotFoundError as e:
        print(f"❌ Error: {e}")
        sys.exit(1)
    except Exception as e:
        print(f"❌ Unexpected error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
