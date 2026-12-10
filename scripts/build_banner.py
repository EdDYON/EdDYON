#!/usr/bin/env python3
"""Build the looping four-season GitHub profile banner from layered artwork."""

from __future__ import annotations

import argparse
import math
from pathlib import Path

from PIL import Image, ImageDraw


ROOT = Path(__file__).resolve().parents[1]
ASSET_DIR = ROOT / "profile" / "layers"
SCENES = ("spring", "summer", "autumn", "winter")
SIZE = (1248, 416)
HOLD_FRAMES = 5
FADE_FRAMES = 4
FRAME_DURATION_MS = 130
LOOP_DURATION_MS = 15_000
GIF_TIME_QUANTUM_MS = 10


def load_layers(asset_dir: Path) -> tuple[dict[str, Image.Image], Image.Image, list[Image.Image]]:
    backgrounds: dict[str, Image.Image] = {}
    for season in SCENES:
        path = asset_dir / f"background-{season}.png"
        if not path.is_file():
            raise FileNotFoundError(f"Missing seasonal background: {path}")
        image = Image.open(path).convert("RGBA")
        backgrounds[season] = image.resize(SIZE, Image.Resampling.LANCZOS)

    character_path = asset_dir / "character-taiga.png"
    if not character_path.is_file():
        raise FileNotFoundError(f"Missing character layer: {character_path}")
    character = Image.open(character_path).convert("RGBA").resize(
        SIZE, Image.Resampling.LANCZOS
    )

    leaves_dir = asset_dir / "leaves"
    leaf_paths = sorted(leaves_dir.glob("leaf-*.png"))
    if len(leaf_paths) < 4:
        raise FileNotFoundError(f"Expected four leaf sprites in {leaves_dir}")
    leaves = [Image.open(path).convert("RGBA") for path in leaf_paths[:4]]
    return backgrounds, character, leaves


def make_scene(
    season: str,
    local_frame: int,
    backgrounds: dict[str, Image.Image],
    character: Image.Image,
    leaves: list[Image.Image],
) -> Image.Image:
    frame = backgrounds[season].copy()
    frame.alpha_composite(character)

    if season == "autumn":
        draw_autumn_leaves(frame, local_frame, leaves)
    elif season == "winter":
        draw_snow(frame, local_frame)

    return frame.convert("RGB")


def draw_autumn_leaves(frame: Image.Image, local_frame: int, leaves: list[Image.Image]) -> None:
    # Use four distinct extracted leaves with separate wind paths; no duplicated sprite trail.
    progress = local_frame / (HOLD_FRAMES + FADE_FRAMES)
    motions = (
        (0, 590, 46, 250, 105, -28),
        (1, 760, 105, 220, 66, 22),
        (2, 1015, 35, 155, 148, -18),
        (3, 870, 176, 290, 44, 35),
    )
    for index, start_x, start_y, travel_x, travel_y, angle in motions:
        sway = math.sin(local_frame * 0.82 + index * 1.7)
        x = int(start_x + travel_x * progress + sway * 11)
        y = int(start_y + travel_y * progress + math.cos(local_frame * 0.65 + index) * 8)
        sprite = leaves[index]
        scale = 0.42
        sprite = sprite.resize(
            (max(1, round(sprite.width * scale)), max(1, round(sprite.height * scale))),
            Image.Resampling.LANCZOS,
        )
        rotated = sprite.rotate(
            angle + sway * 16, resample=Image.Resampling.NEAREST, expand=True
        )
        frame.alpha_composite(rotated, (x, y))


def draw_snow(frame: Image.Image, local_frame: int) -> None:
    # Sparse pixel-sized snowfall keeps the scene readable and animates independently.
    draw = ImageDraw.Draw(frame)
    width, height = frame.size
    colors = ((235, 241, 249), (214, 227, 243), (250, 246, 239))
    for i in range(25):
        speed = 1.2 + (i % 4) * 0.35
        y = int((i * 37 + local_frame * speed * 5) % (height + 6)) - 3
        x = int((i * 71 + local_frame * (0.7 + (i % 3) * 0.27) + math.sin(i + local_frame) * 8) % width)
        size = 1 + (i % 5 == 0)
        draw.rectangle((x, y, x + size, y + size), fill=colors[i % len(colors)])


def build_frames(
    backgrounds: dict[str, Image.Image], character: Image.Image, leaves: list[Image.Image]
) -> tuple[list[Image.Image], list[int]]:
    frames: list[Image.Image] = []
    durations: list[int] = []

    for index, season in enumerate(SCENES):
        next_season = SCENES[(index + 1) % len(SCENES)]

        if season in ("spring", "summer"):
            # Static daylight plates need one longer hold, not duplicate GIF frames.
            frames.append(make_scene(season, 0, backgrounds, character, leaves))
            durations.append(HOLD_FRAMES * FRAME_DURATION_MS)
        else:
            for local_frame in range(HOLD_FRAMES):
                frames.append(make_scene(season, local_frame, backgrounds, character, leaves))
                durations.append(FRAME_DURATION_MS)

        for step in range(FADE_FRAMES):
            from_frame = make_scene(
                season, HOLD_FRAMES + step, backgrounds, character, leaves
            )
            to_frame = make_scene(next_season, step, backgrounds, character, leaves)
            blend = (step + 1) / (FADE_FRAMES + 1)
            frames.append(Image.blend(from_frame, to_frame, blend))
            durations.append(FRAME_DURATION_MS)

    assert len(frames) == len(durations)
    return frames, durations


def fit_loop_duration(durations: list[int], target_ms: int) -> list[int]:
    """Scale frame delays to an exact loop duration in GIF's 10 ms time units."""
    if target_ms <= 0 or target_ms % GIF_TIME_QUANTUM_MS:
        raise ValueError(f"target_ms must be a positive multiple of {GIF_TIME_QUANTUM_MS}")

    source_ticks = [max(1, duration // GIF_TIME_QUANTUM_MS) for duration in durations]
    source_total = sum(source_ticks)
    target_ticks = target_ms // GIF_TIME_QUANTUM_MS

    scaled = [divmod(ticks * target_ticks, source_total) for ticks in source_ticks]
    output_ticks = [base for base, _ in scaled]
    remainder = target_ticks - sum(output_ticks)
    order = sorted(
        range(len(durations)),
        key=lambda index: (scaled[index][1], -index),
        reverse=True,
    )
    for index in order[:remainder]:
        output_ticks[index] += 1

    return [ticks * GIF_TIME_QUANTUM_MS for ticks in output_ticks]


def save_contact_sheet(
    output: Path,
    backgrounds: dict[str, Image.Image],
    character: Image.Image,
    leaves: list[Image.Image],
) -> None:
    sheet = Image.new("RGB", (SIZE[0], SIZE[1]))
    half_size = (SIZE[0] // 2, SIZE[1] // 2)
    for index, season in enumerate(SCENES):
        image = make_scene(season, 0, backgrounds, character, leaves)
        image = image.resize(half_size, Image.Resampling.LANCZOS)
        sheet.paste(image, ((index % 2) * half_size[0], (index // 2) * half_size[1]))
    output.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(output, optimize=True)


def save_gif(
    frames: list[Image.Image],
    durations: list[int],
    output: Path,
    *,
    width: int,
    colors: int,
) -> None:
    # A shared palette avoids color flicker as scenes crossfade.
    height = round(width * SIZE[1] / SIZE[0])
    output_size = (width, height)
    output_frames = [
        frame.resize(output_size, Image.Resampling.LANCZOS)
        if frame.size != output_size
        else frame
        for frame in frames
    ]
    sample = Image.new("RGB", (width * 2, height * 2))
    sample_indices = [0, len(frames) // 3, (2 * len(frames)) // 3, len(frames) - 1]
    for index, frame_index in enumerate(sample_indices):
        sample.paste(output_frames[frame_index], ((index % 2) * width, (index // 2) * height))
    palette = sample.quantize(
        colors=colors, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE
    )
    indexed = [
        frame.quantize(palette=palette, dither=Image.Dither.NONE) for frame in output_frames
    ]

    output.parent.mkdir(parents=True, exist_ok=True)
    indexed[0].save(
        output,
        save_all=True,
        append_images=indexed[1:],
        duration=durations,
        loop=0,
        optimize=True,
        disposal=2,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--asset-dir", type=Path, default=ASSET_DIR)
    parser.add_argument(
        "--output", type=Path, default=ROOT / "profile" / "taiga-pixel-banner.gif"
    )
    parser.add_argument("--contact-sheet", type=Path)
    parser.add_argument("--width", type=int, default=960)
    parser.add_argument("--colors", type=int, default=128)
    args = parser.parse_args()
    if args.width < 320:
        parser.error("--width must be at least 320 pixels")
    if not 32 <= args.colors <= 256:
        parser.error("--colors must be between 32 and 256")

    backgrounds, character, leaves = load_layers(args.asset_dir)
    frames, durations = build_frames(backgrounds, character, leaves)
    durations = fit_loop_duration(durations, LOOP_DURATION_MS)
    save_gif(frames, durations, args.output, width=args.width, colors=args.colors)
    if args.contact_sheet:
        save_contact_sheet(args.contact_sheet, backgrounds, character, leaves)
    height = round(args.width * SIZE[1] / SIZE[0])
    print(
        f"Wrote {args.output} ({len(frames)} frames, {args.width}x{height}, "
        f"{sum(durations) / 1000:.2f}s per loop)"
    )
    if args.contact_sheet:
        print(f"Wrote {args.contact_sheet}")


if __name__ == "__main__":
    main()
