"""Real filesystem links for application path-containment tests."""

import subprocess
from pathlib import Path


def link_path(link: Path, target: Path) -> Path:
    """Use a directory junction if Windows denies symlink creation."""
    try:
        link.symlink_to(target, target_is_directory=target.is_dir())
        return link
    except OSError as error:
        if getattr(error, "winerror", None) != 1314:
            raise

    # Junctions redirect directories only. File fixtures use a dedicated external folder.
    directory = target if target.is_dir() else target.parent
    junction = link if target.is_dir() else link.parent / "redirect"
    subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", str(junction), str(directory)], check=True)
    result = junction if target.is_dir() else junction / target.name
    assert result.resolve() == target.resolve()
    return result
