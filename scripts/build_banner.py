#!/usr/bin/env python3
"""Build the looping four-scene GitHub profile banner from layered artwork."""

from __future__ import annotations

import argparse
import math
from pathlib import Path

from PIL import Image, ImageDraw


ROOT = Path(__file__).resolve().parents[1]
ASSET_DIR = ROOT / "profile" / "layers"
SCENES = ("spring", "festival", "rainy", "winter")
SCENE_BACKGROUND_FILES = {
    "spring": "background-spring.png",
    "festival": "background-festival.png",
    "rainy": "background-rainy.png",
    "winter": "background-winter.png",
}
SCENE_OUTFITS = {
    "spring": "uniform",
    "festival": "yukata",
    "rainy": "raincoat",
    "winter": "winter-coat",
}
SIZE = (1248, 416)
FRAMES_PER_SECOND = 12
LOOP_DURATION_MS = 15_000
FRAME_TIME_QUANTUM_MS = 10
FRAMES_PER_SCENE = 45
FADE_FRAMES = 6
HOLD_FRAMES = FRAMES_PER_SCENE - FADE_FRAMES
BLINK_START_FRAME = 30
BLINK_PATCH_BOX_SOURCE = (536, 231, 728, 300)
assert FRAMES_PER_SCENE * len(SCENES) == FRAMES_PER_SECOND * LOOP_DURATION_MS // 1000
assert FADE_FRAMES % 2 == 0


def load_layers(
    asset_dir: Path,
) -> tuple[
    dict[str, Image.Image],
    dict[str, Image.Image],
    tuple[Image.Image, Image.Image, Image.Image],
    list[Image.Image],
]:
    backgrounds: dict[str, Image.Image] = {}
    for scene, filename in SCENE_BACKGROUND_FILES.items():
        path = asset_dir / filename
        if not path.is_file():
            raise FileNotFoundError(f"Missing scene background: {path}")
        image = Image.open(path).convert("RGBA")
        backgrounds[scene] = image.resize(SIZE, Image.Resampling.LANCZOS)

    character_path = asset_dir / "character-taiga.png"
    if not character_path.is_file():
        raise FileNotFoundError(f"Missing character layer: {character_path}")
    characters = {
        "uniform": Image.open(character_path).convert("RGBA").resize(
            SIZE, Image.Resampling.LANCZOS
        )
    }
    outfit_dir = asset_dir / "outfits"
    for outfit in ("yukata", "raincoat", "winter-coat"):
        path = outfit_dir / f"{outfit}.png"
        if not path.is_file():
            raise FileNotFoundError(f"Missing character outfit: {path}")
        characters[outfit] = Image.open(path).convert("RGBA").resize(
            SIZE, Image.Resampling.LANCZOS
        )

    blink_layers: list[Image.Image] = []
    for name in ("character-taiga-blink-half.png", "character-taiga-blink.png"):
        with Image.open(asset_dir / name) as layer:
            blink_layers.append(
                layer.convert("RGBA").resize(SIZE, Image.Resampling.LANCZOS)
            )
    half_closed, closed = blink_layers

    # The image edits change clothes only. Reuse the existing hand-tuned eye
    # frames as a small face patch so blinking stays crisp and consistent in
    # every outfit rather than asking the image model to redraw the face.
    with Image.open(character_path) as source_character:
        source_width, source_height = source_character.size
    blink_box = (
        round(BLINK_PATCH_BOX_SOURCE[0] * SIZE[0] / source_width),
        round(BLINK_PATCH_BOX_SOURCE[1] * SIZE[1] / source_height),
        round(BLINK_PATCH_BOX_SOURCE[2] * SIZE[0] / source_width),
        round(BLINK_PATCH_BOX_SOURCE[3] * SIZE[1] / source_height),
    )
    blink_layers = [layer.crop(blink_box) for layer in (half_closed, closed)]

    leaves_dir = asset_dir / "leaves"
    leaf_paths = sorted(leaves_dir.glob("leaf-*.png"))
    if len(leaf_paths) < 4:
        raise FileNotFoundError(f"Expected four leaf sprites in {leaves_dir}")
    leaves = [Image.open(path).convert("RGBA") for path in leaf_paths[:4]]
    return backgrounds, characters, (blink_layers[0], blink_layers[1], blink_layers[0]), leaves


def make_scene(
    scene: str,
    local_frame: int,
    backgrounds: dict[str, Image.Image],
    characters: dict[str, Image.Image],
    blink_patch: Image.Image | None,
    leaves: list[Image.Image],
) -> Image.Image:
    frame = make_background(scene, local_frame, backgrounds, leaves)
    character = make_character(scene, characters, blink_patch)
    frame.alpha_composite(character)
    return frame.convert("RGB")


def make_background(
    scene: str,
    local_frame: int,
    backgrounds: dict[str, Image.Image],
    leaves: list[Image.Image],
) -> Image.Image:
    frame = backgrounds[scene].copy()

    if scene == "rainy":
        draw_rain(frame, local_frame)
        draw_autumn_leaves(frame, local_frame, leaves)
    elif scene == "winter":
        draw_snow(frame, local_frame)


    return frame


def make_character(
    scene: str,
    characters: dict[str, Image.Image],
    blink_patch: Image.Image | None,
    opacity: float = 1.0,
) -> Image.Image:
    character = characters[SCENE_OUTFITS[scene]].copy()
    if blink_patch is not None:
        blink_left = round(BLINK_PATCH_BOX_SOURCE[0] * SIZE[0] / 1920)
        blink_top = round(BLINK_PATCH_BOX_SOURCE[1] * SIZE[1] / 640)
        character.alpha_composite(blink_patch, (blink_left, blink_top))
    if opacity < 1.0:
        alpha = character.getchannel("A").point(lambda value: round(value * opacity))
        character.putalpha(alpha)
    return character


def draw_rain(frame: Image.Image, local_frame: int) -> None:
    """Animate a sparse, pixel-sized rain layer behind the character."""
    width, height = frame.size
    rain = Image.new("RGBA", frame.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(rain)
    for index in range(62):
        speed = 2.0 + (index % 4) * 0.45
        x = int((index * 83 + local_frame * (1.5 + (index % 3) * 0.4)) % width)
        y = int((index * 47 + local_frame * speed * 4) % (height + 18)) - 18
        color = (190, 211, 232, 108 if index % 3 else 150)
        draw.line((x, y, x - 4, y + 9), fill=color, width=1)
    frame.alpha_composite(rain)


def draw_autumn_leaves(frame: Image.Image, local_frame: int, leaves: list[Image.Image]) -> None:
    # Use four distinct extracted leaves with separate wind paths; no duplicated sprite trail.
    progress = min(local_frame / (FRAMES_PER_SCENE + FADE_FRAMES - 1), 1.0)
    motions = (
        (0, 590, 46, 250, 105, -28),
        (1, 760, 105, 220, 66, 22),
        (2, 1015, 35, 155, 148, -18),
        (3, 870, 176, 290, 44, 35),
    )
    for index, start_x, start_y, travel_x, travel_y, angle in motions:
        sway = math.sin(local_frame * 0.22 + index * 1.7)
        x = int(start_x + travel_x * progress + sway * 11)
        y = int(start_y + travel_y * progress + math.cos(local_frame * 0.17 + index) * 8)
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
    backgrounds: dict[str, Image.Image],
    characters: dict[str, Image.Image],
    blink_frames: tuple[Image.Image, Image.Image, Image.Image],
    leaves: list[Image.Image],
) -> tuple[list[Image.Image], list[int]]:
    frames: list[Image.Image] = []

    for scene_index, scene in enumerate(SCENES):
        next_scene = SCENES[(scene_index + 1) % len(SCENES)]

        for segment_frame in range(HOLD_FRAMES):
            blink_index = segment_frame - BLINK_START_FRAME
            blink_patch = (
                blink_frames[blink_index]
                if 0 <= blink_index < len(blink_frames)
                else None
            )
            # The first six motion samples are visible during the incoming fade.
            phase_frame = FADE_FRAMES + segment_frame
            frames.append(
                make_scene(scene, phase_frame, backgrounds, characters, blink_patch, leaves)
            )

        for step in range(FADE_FRAMES):
            from_background = make_background(
                scene,
                FRAMES_PER_SCENE + step,
                backgrounds,
                leaves,
            )
            to_background = make_background(next_scene, step, backgrounds, leaves)
            blend = (step + 1) / FADE_FRAMES
            frame = Image.blend(
                from_background.convert("RGB"), to_background.convert("RGB"), blend
            ).convert("RGBA")

            half_fade = FADE_FRAMES // 2
            if step < half_fade:
                transition_scene = scene
                opacity = 1.0 - (step + 1) / half_fade
            else:
                transition_scene = next_scene
                opacity = (step - half_fade + 1) / (FADE_FRAMES - half_fade)
            frame.alpha_composite(
                make_character(transition_scene, characters, None, opacity)
            )
            frames.append(frame.convert("RGB"))

    assert len(frames) == FRAMES_PER_SCENE * len(SCENES)
    durations = distribute_frame_durations(len(frames), LOOP_DURATION_MS)
    return frames, durations


def distribute_frame_durations(frame_count: int, target_ms: int) -> list[int]:
    """Spread exact GIF time units evenly across frames for a smooth loop."""
    if frame_count <= 0:
        raise ValueError("frame_count must be positive")
    if target_ms <= 0 or target_ms % FRAME_TIME_QUANTUM_MS:
        raise ValueError(
            f"target_ms must be a positive multiple of {FRAME_TIME_QUANTUM_MS}"
        )
    total_ticks = target_ms // FRAME_TIME_QUANTUM_MS
    base_ticks, extra_ticks = divmod(total_ticks, frame_count)
    durations: list[int] = []
    accumulator = 0
    for _ in range(frame_count):
        accumulator += extra_ticks
        frame_ticks = base_ticks
        if accumulator >= frame_count:
            frame_ticks += 1
            accumulator -= frame_count
        durations.append(frame_ticks * FRAME_TIME_QUANTUM_MS)
    assert sum(durations) == target_ms
    return durations


def save_contact_sheet(
    output: Path,
    backgrounds: dict[str, Image.Image],
    characters: dict[str, Image.Image],
    leaves: list[Image.Image],
) -> None:
    half_size = (SIZE[0] // 2, SIZE[1] // 2)
    sheet = Image.new("RGB", (half_size[0] * 2, half_size[1] * 2))
    for index, scene in enumerate(SCENES):
        image = make_scene(scene, 0, backgrounds, characters, None, leaves)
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
        # Keep the previous canvas so unchanged pixels can be omitted.
        disposal=1,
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

    backgrounds, characters, blink_frames, leaves = load_layers(args.asset_dir)
    frames, durations = build_frames(backgrounds, characters, blink_frames, leaves)
    save_gif(frames, durations, args.output, width=args.width, colors=args.colors)
    if args.contact_sheet:
        save_contact_sheet(args.contact_sheet, backgrounds, characters, leaves)
    height = round(args.width * SIZE[1] / SIZE[0])
    print(
        f"Wrote {args.output} ({len(frames)} frames, {args.width}x{height}, "
        f"{sum(durations) / 1000:.2f}s per loop)"
    )
    if args.contact_sheet:
        print(f"Wrote {args.contact_sheet}")


if __name__ == "__main__":
    main()
