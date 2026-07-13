#!/usr/bin/env python3
"""Download novel and save to desktop.

This script downloads a novel using lncrawl and automatically
moves the output files to a new folder on the desktop.
"""

from __future__ import annotations

from datetime import datetime
import os
from pathlib import Path
import shutil
import subprocess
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


def download_novel(url: str, output_folder: Path, format: str = "txt") -> bool:
    """Download novel using lncrawl.

    Args:
        url: Novel URL
        output_folder: Folder to save the novel
        format: Output format (txt, epub, etc.)

    Returns:
        True if successful, False otherwise
    """
    print(f"Downloading novel from: {url}")
    print(f"Output format: {format}")
    print(f"Target folder: {output_folder}")
    print()

    # Build the lncrawl command
    cmd = [sys.executable, "-m", "lncrawl", "crawl", url, "--all", "-f", format, "--noin"]

    print(f"Running: {' '.join(cmd)}")
    print()

    # Run the download
    try:
        result = subprocess.run(cmd, capture_output=False, text=True, check=True)

        if result.returncode == 0:
            print("\n✅ Download completed successfully!")
            return True
        else:
            print(f"\n❌ Download failed with return code: {result.returncode}")
            return False

    except subprocess.CalledProcessError as e:
        print(f"\n❌ Download failed: {e}")
        return False
    except KeyboardInterrupt:
        print("\n⚠️  Download interrupted by user")
        return False


def move_output_files(output_folder: Path) -> bool:
    """Move downloaded files to the output folder.

    Args:
        output_folder: Target folder on desktop

    Returns:
        True if files were moved, False otherwise
    """
    # Default LNCrawl output directory
    lncrawl_dir = Path.home() / "AppData" / "Roaming" / "LNCrawl" / "novels"

    if not lncrawl_dir.exists():
        print(f"❌ LNCrawl directory not found: {lncrawl_dir}")
        return False

    # Find the most recent novel session
    sessions = sorted(lncrawl_dir.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True)

    if not sessions:
        print("❌ No novel sessions found")
        return False

    latest_session = sessions[0]
    artifacts_dir = latest_session / "artifacts"

    if not artifacts_dir.exists():
        print(f"❌ Artifacts directory not found: {artifacts_dir}")
        return False

    # Find all artifact files
    artifact_files = list(artifacts_dir.glob("*"))
    if not artifact_files:
        print("❌ No artifact files found")
        return False

    print(f"\nMoving {len(artifact_files)} files to: {output_folder}")

    # Move files
    for file in artifact_files:
        dest = output_folder / file.name
        print(f"  Moving: {file.name}")
        shutil.copy2(file, dest)

    print("\n✅ Files moved successfully!")
    print(f"📁 Output folder: {output_folder}")

    return True


def main():
    if len(sys.argv) < 2:
        print("Usage: python download_to_desktop.py <novel_url> [format]")
        print("\nExamples:")
        print('  python download_to_desktop.py "https://www.69shuba.com/book/30186.htm"')
        print('  python download_to_desktop.py "https://www.69shuba.com/book/30186.htm" epub')
        sys.exit(1)

    url = sys.argv[1]
    format = sys.argv[2] if len(sys.argv) > 2 else "txt"

    # Extract novel title from URL (we'll get it from lncrawl output)
    # For now, use a default name
    novel_title = "Novel"

    print("=" * 60)
    print("Novel Downloader - Desktop Edition")
    print("=" * 60)
    print()

    # Create output folder on desktop
    output_folder = create_novel_folder(novel_title)
    print(f"📁 Created folder: {output_folder}")
    print()

    # Download the novel
    success = download_novel(url, output_folder, format)

    if success:
        # Move files to desktop folder
        move_output_files(output_folder)

        print("\n" + "=" * 60)
        print("Download Summary:")
        print(f"  📚 Novel: {novel_title}")
        print(f"  📁 Location: {output_folder}")
        print(f"  📄 Format: {format}")
        print("=" * 60)
    else:
        print("\n❌ Download failed. Please check the error messages above.")
        sys.exit(1)


if __name__ == "__main__":
    main()
