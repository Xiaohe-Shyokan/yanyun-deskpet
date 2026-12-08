"""Build the x64 desktop bundle and its Windows setup executable."""

import argparse
import json
import subprocess
import sys
import sysconfig
import tomllib
from pathlib import Path

from PIL import Image

SETUP_DIR = Path(__file__).resolve().parent
PROJECT_DIR = SETUP_DIR.parents[1]
PLACEHOLDER_DIR = PROJECT_DIR / "src" / "yanyun_deskpet" / "assets" / "placeholder"
APP_NAME = "YanyunDeskpet"


def write_icon(icon_path: Path) -> None:
    manifest = json.loads((PLACEHOLDER_DIR / "pet.json").read_text(encoding="utf-8"))
    frame = manifest["frame"]
    with Image.open(PLACEHOLDER_DIR / manifest["spritesheetPath"]) as sprite:
        icon = sprite.crop((0, 0, frame["width"], frame["height"]))
        icon.save(icon_path, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (128, 128)])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iscc", required=True, type=Path, help="Path to the Inno Setup ISCC.exe")
    args = parser.parse_args()
    if sysconfig.get_platform() != "win-amd64":
        parser.error("The installer must be built with x64 Windows Python.")
    compiler = args.iscc.resolve()
    if not compiler.is_file():
        parser.error(f"Inno Setup compiler not found: {compiler}")

    build_dir = PROJECT_DIR / "build" / "windows"
    output_dir = PROJECT_DIR / "dist" / "windows"
    build_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)
    icon_path = build_dir / f"{APP_NAME}.ico"
    write_icon(icon_path)

    bundle_root = build_dir / "bundle"
    metadata = tomllib.loads((PROJECT_DIR / "pyproject.toml").read_text(encoding="utf-8"))
    version = metadata["project"]["version"]
    python_license = Path(sys.base_prefix) / "LICENSE.txt"
    subprocess.run(
        [
            sys.executable, "-m", "PyInstaller",
            "--onedir", "--windowed", "--clean", "--noconfirm", "--noupx",
            "--name", APP_NAME,
            "--paths", str(PROJECT_DIR / "src"),
            "--distpath", str(bundle_root),
            "--workpath", str(build_dir / "pyinstaller"),
            "--specpath", str(build_dir),
            "--icon", str(icon_path),
            "--add-data", f"{PLACEHOLDER_DIR}:yanyun_deskpet/assets/placeholder",
            "--add-data", f"{PROJECT_DIR / 'LICENSES' / 'PetGen-MIT.txt'}:LICENSES",
            "--add-data", f"{python_license}:LICENSES/Python",
            "--copy-metadata", "Pillow",
            "--copy-metadata", "PySide6-Essentials",
            "--copy-metadata", "shiboken6",
            str(SETUP_DIR / "launch.py"),
        ],
        cwd=PROJECT_DIR,
        check=True,
    )
    subprocess.run(
        [
            str(compiler),
            "/Q",
            f"/DAppVersion={version}",
            f"/DBundleDir={bundle_root / APP_NAME}",
            f"/DAppIcon={icon_path}",
            f"/O{output_dir}",
            str(SETUP_DIR / "setup.iss"),
        ],
        cwd=SETUP_DIR,
        check=True,
    )
    print(output_dir / f"{APP_NAME}-Setup-x64-{version}.exe")


if __name__ == "__main__":
    main()
