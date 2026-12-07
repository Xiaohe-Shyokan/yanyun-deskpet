import argparse
import sys
from pathlib import Path

from .packages.petgen_manifest import FrameAtlas, ManifestError, load_manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="yanyun-deskpet", description="启动燕云桌宠占位版。",
    )
    parser.parse_args(argv)

    asset_dir = Path(__file__).parent / "assets" / "placeholder"
    try:
        manifest = load_manifest(asset_dir)
        atlas = FrameAtlas.load(manifest.sprite_path, manifest.frame)
    except ManifestError as error:
        print(f"桌宠素材加载失败：{error}", file=sys.stderr)
        return 1

    from .runtime.app import run

    return run(manifest, atlas)


if __name__ == "__main__":
    raise SystemExit(main())
