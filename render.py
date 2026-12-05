import argparse
from bisect import bisect_right
import math
import os
from pathlib import Path
import subprocess

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

ASSETS = Path(__file__).resolve().parent / "assets"
FPS = 60
SECONDS = 13
WIDTH = 1080
STAGE_TOP = 440
STAGE_HEIGHT = 950
SIZE = (WIDTH, STAGE_HEIGHT)
CENTER = WIDTH // 2

BLACK = (0, 0, 0)
WHITE = (255, 255, 255)
TERMINAL_TEXT = (234, 234, 234)
TERMINAL_EDGE = (64, 66, 68)
TITLE_BAR = (23, 24, 26)
WINDOW_CONTROLS = ((201, 103, 97), (197, 157, 84), (106, 164, 116))
BUDDY_CORAL = (215, 118, 86)
BUDDY_SHADE = (189, 103, 75)

TERMINAL = (84, 812, 996, 1130)
REQUEST = ("Claude, announce our", "Spring 2027 hackathon sponsor.")
BUDDY_POP = 0.89
# One frame per recorded keyboard transient in the announcement audio.
TYPING_CLICK_FRAMES = (72, 76, 79, 83, 86, 90, 93, 97, 100, 104, 107, 111, 114,
                       118, 121, 125, 128, 132, 136, 139, 143, 146, 150, 153, 157)
FIRST_KEY_FRAME = TYPING_CLICK_FRAMES[0]
CHARACTERS_PER_CLICK = 2
ENTER_FRAME = 163
HAND_UP_FRAME = 45
HAND_DOWN_FRAME = 48
CLUB_REVEAL = (7.66, 7.90)
SPONSOR_REVEAL = (8.25, 8.49)
EVENT_REVEAL = (8.84, 9.08)
TITLE_SCALE = 2


def step(time, start, finish):
    return min(1, max(0, (time - start) / (finish - start)))


def ease_out(value):
    return 1 - (1 - value) ** 3


def smooth(value):
    return value * value * (3 - 2 * value)


def screen_y(y):
    return round(y - STAGE_TOP)


def resize_to_width(image, width, sampler=Image.Resampling.LANCZOS):
    return image.resize((width, round(image.height * width / image.width)), sampler)


def white_logo(path):
    with Image.open(path) as source:
        if "A" in source.getbands():
            matte = source.getchannel("A")
        else:
            matte = source.convert("L").point(lambda value: min(255, max(0, round((250 - value) * 255 / 246))))
    matte = matte.crop(matte.getbbox())
    image = Image.new("RGBA", matte.size, (*WHITE, 0))
    image.putalpha(matte)
    return image


def asset_with_opacity(image, amount):
    if amount >= 1:
        return image
    result = image.copy()
    result.putalpha(image.getchannel("A").point(lambda opacity: round(opacity * amount)))
    return result


def place_asset(stage, image, left, top, opacity=1):
    if opacity > 0:
        sprite = asset_with_opacity(image, opacity)
        stage.paste(sprite, (left, screen_y(top)), sprite)


def place_center(stage, image, top, opacity=1):
    place_asset(stage, image, CENTER - image.width // 2, top, opacity)


def draw_window(draw, bounds, growth):
    left, top, right, bottom = bounds
    radius = round(18 * growth)
    bar_bottom = top + min(61, round((bottom - top) * 0.56))
    draw.rounded_rectangle(bounds, radius=radius, fill=BLACK)
    draw.rounded_rectangle((left, top, right, bar_bottom), radius=radius, fill=TITLE_BAR)
    draw.rectangle((left, bar_bottom - radius, right, bar_bottom), fill=TITLE_BAR)
    draw.line((left + 2, bar_bottom, right - 2, bar_bottom), fill=TERMINAL_EDGE, width=2)
    draw.rounded_rectangle(bounds, radius=radius, outline=TERMINAL_EDGE, width=2)

    if bar_bottom - top >= 44:
        center_y = (top + bar_bottom) // 2
        for index, color in enumerate(WINDOW_CONTROLS):
            center_x = left + 28 + 27 * index
            draw.ellipse((center_x - 7, center_y - 7, center_x + 7, center_y + 7), fill=color)


def typing_schedule():
    first_click = 0
    lines = []
    for line in REQUEST:
        next_click = first_click + math.ceil(len(line) / CHARACTERS_PER_CLICK)
        lines.append(TYPING_CLICK_FRAMES[first_click:next_click])
        first_click = next_click
    return tuple(lines)


def draw_terminal(stage, frame, buddy_frames, prompt_font, typing, keyframes):
    time = frame / FPS
    growth = ease_out(step(time, 0.43, 0.98))
    if growth <= 0:
        return
    left, top, right, bottom = TERMINAL
    vertical_center = (top + bottom) / 2
    current_width = 0.86 + 0.14 * growth
    shown_left = round(CENTER + (left - CENTER) * current_width)
    shown_right = round(CENTER + (right - CENTER) * current_width)
    shown_top = screen_y(vertical_center + (top - vertical_center) * growth)
    shown_bottom = screen_y(vertical_center + (bottom - vertical_center) * growth)
    draw = ImageDraw.Draw(stage)
    draw_window(draw, (shown_left, shown_top, shown_right, shown_bottom), growth)

    entrance = step(time, BUDDY_POP, 1.14)
    if entrance > 0:
        sprite = buddy_pose(buddy_frames, frame, keyframes)
        lift = 11 * (1 - ease_out(entrance)) - 5 * math.sin(math.tau * entrance) * (1 - entrance)
        place_asset(stage, sprite, right - 22 - sprite.width,
                    top - sprite.height + 1 + lift, min(1, entrance * 3))

    for index, (line, strokes) in enumerate(zip(REQUEST, typing)):
        if frame < strokes[0]:
            continue
        x = 148
        y = screen_y(909 + 63 * index)
        if index == 0:
            draw.text((111, y + 4), "›", font=prompt_font, fill=(165, 165, 165), anchor="lt")
        typed = line[:CHARACTERS_PER_CLICK * bisect_right(strokes, frame)]
        baseline = y - prompt_font.getbbox(line, anchor="ls")[1]
        draw.text((x, baseline), typed, font=prompt_font, fill=TERMINAL_TEXT, anchor="ls")
        cursor_on_line = index == 1 or frame < typing[1][0]
        if cursor_on_line and frame <= TYPING_CLICK_FRAMES[-1]:
            cursor_x = x + round(prompt_font.getlength(typed)) + 3
            draw.rectangle((cursor_x, y + 2, cursor_x + 11, y + 38), fill=TERMINAL_TEXT)


def read_buddy_video(path):
    width, height = 56, 36
    raw = subprocess.check_output([
        "ffmpeg", "-v", "error", "-i", str(path), "-an",
        "-threads:v", "1", "-c:v", "rawvideo", "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
    ])
    pixels = np.frombuffer(raw, np.uint8).reshape((-1, height, width, 3)).astype(np.int16)
    rows, columns = np.indices((height, width))
    laptop_area = (columns <= 19) | ((columns <= 25) & ((rows < 13) | (rows >= 31)))
    size = (width * 3, height * 3)
    frames = []
    for number, frame in enumerate(pixels):
        red, green, blue = np.moveaxis(frame, -1, 0)
        coral = (red >= 122) & (red - green >= 32) & (red - blue >= 43)
        rgba = np.zeros((height, width, 4), np.uint8)
        rgba[coral] = (*BUDDY_CORAL, 255)
        if 26 <= number <= 78 and np.any(coral):
            right = columns[coral].max()
            shade = coral & (columns >= right - 5) & (red < 201)
            rgba[shade] = (*BUDDY_SHADE, 255)

        # Restore the neutral laptop pixels separately so smoky outlines from
        # the source encode cannot become part of either foreground shape.
        if 7 <= number <= 79:
            neutral = (frame.max(axis=2) - frame.min(axis=2) <= 17)
            laptop = laptop_area & neutral & (red >= 49) & ~coral
            count, labels, components, _ = cv2.connectedComponentsWithStats(laptop.astype(np.uint8), connectivity=8)
            if count > 1:
                laptop = labels == 1 + np.argmax(components[1:, cv2.CC_STAT_AREA])
                grays = np.select((red < 64, red < 96, red < 124), (56, 82, 109), default=139)
                rgba[laptop, :3] = grays[laptop, None]
                rgba[laptop, 3] = 255

        frames.append(Image.fromarray(rgba).resize(size, Image.Resampling.NEAREST))
    return frames


def buddy_pose(frames, frame, keyframes):
    if frame < FIRST_KEY_FRAME:
        laptop_open = step(frame, BUDDY_POP * FPS, FIRST_KEY_FRAME - 1)
        return frames[round(29 * laptop_open)]
    if frame in keyframes:
        return frames[HAND_DOWN_FRAME]

    if frame < ENTER_FRAME:
        return frames[HAND_UP_FRAME]
    if frame < ENTER_FRAME + 32:
        return frames[69 + round(24 * step(frame, ENTER_FRAME, ENTER_FRAME + 32))]
    return frames[94]


def opening(stage, frame, buddy_frames, prompt_font, typing, keyframes):
    time = frame / FPS
    if time < 0.43 or time >= 7.56:
        return stage
    draw_terminal(stage, frame, buddy_frames, prompt_font, typing, keyframes)
    fade = smooth(step(time, 7.20, 7.56))
    if fade > 0:
        stage = Image.blend(stage, Image.new("RGB", SIZE, BLACK), fade)
    return stage


def headline_line(font, text, tracking):
    box = font.getbbox(text)
    mask = Image.new("L", (box[2] - box[0] + 8, box[3] - box[1]))
    draw = ImageDraw.Draw(mask)
    x = 4 - box[0]
    for index, char in enumerate(text):
        draw.text((x, -box[1]), char, font=font, fill=255)
        if index + 1 < len(text):
            following = text[index + 1]
            x += font.getlength(char + following) - font.getlength(following) + tracking
    return mask.crop(mask.getbbox())


def headline_art(font, text, tracking):
    matte = headline_line(font, text, tracking * TITLE_SCALE)
    # Add half a delivery pixel to the thin strokes before downsampling.
    matte = ImageOps.expand(matte, border=2).filter(ImageFilter.MaxFilter(3))
    size = (round(matte.width / TITLE_SCALE), round(matte.height / TITLE_SCALE))
    matte = matte.resize(size, Image.Resampling.LANCZOS)
    matte = matte.crop(matte.getbbox())
    layer = Image.new("RGBA", matte.size, (*WHITE, 0))
    layer.putalpha(matte)
    return layer


def endcard(time, club, title, sponsor_label, sponsor):
    stage = Image.new("RGB", SIZE, BLACK)
    club_opacity = smooth(step(time, *CLUB_REVEAL))
    sponsor_opacity = smooth(step(time, *SPONSOR_REVEAL))
    event_opacity = smooth(step(time, *EVENT_REVEAL))
    place_center(stage, club, 640 - club.height / 2, club_opacity)
    hero_top = 985 - sponsor.height / 2
    place_center(stage, sponsor_label, hero_top - sponsor_label.height - 25, sponsor_opacity)
    place_center(stage, sponsor, hero_top, sponsor_opacity)
    place_center(stage, title, hero_top + sponsor.height + 106, event_opacity)
    return stage


def render(args):
    sans = ImageFont.truetype(str(args.font), 55 * TITLE_SCALE)
    label_font = ImageFont.truetype(str(args.font), 36 * TITLE_SCALE)
    club = resize_to_width(white_logo(args.club), 526)
    sponsor = resize_to_width(white_logo(args.sponsor), 888)
    sponsor_label = headline_art(label_font, "Sponsor", -1.8)
    title = headline_art(sans, "Spring 2027 Hackathon", -1.3)
    buddy_frames = read_buddy_video(args.buddy_video)
    prompt_font = ImageFont.truetype(str(args.terminal_font), 44)
    typing = typing_schedule()
    keyframes = frozenset(frame for line in typing for frame in line)

    black_frame = Image.new("RGB", SIZE, BLACK).tobytes()
    endcard_start = CLUB_REVEAL[0]
    endcard_complete = EVENT_REVEAL[1]
    final_frame = endcard(endcard_complete, club, title, sponsor_label, sponsor).tobytes()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg = ["ffmpeg", "-hide_banner", "-v", "error", "-y",
              "-f", "rawvideo", "-pix_fmt", "rgb24", "-video_size", f"{WIDTH}x{STAGE_HEIGHT}",
              "-framerate", str(FPS), "-i", "-", "-i", str(args.audio), "-i", str(args.cues),
              "-vf", f"pad=1080:1920:0:{STAGE_TOP}:black,scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
              "-filter_complex", "[1:a][2:a]amix=inputs=2:duration=first:normalize=0[audio]",
              "-map", "0:v:0", "-map", "[audio]", "-c:a", "aac", "-b:a", "160k", "-c:v", "libx264", "-crf", "14",
              "-preset", "slow", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
              "-color_range", "tv", "-movflags", "+faststart", str(args.out)]

    with subprocess.Popen(ffmpeg, stdin=subprocess.PIPE) as process:
        with process.stdin as video:
            for frame in range(FPS * SECONDS):
                time = frame / FPS
                if time < 0.43 or 7.56 <= time < endcard_start:
                    video.write(black_frame)
                elif time >= endcard_complete:
                    video.write(final_frame)
                elif time >= endcard_start:
                    video.write(endcard(time, club, title, sponsor_label, sponsor).tobytes())
                else:
                    stage = Image.new("RGB", SIZE, BLACK)
                    stage = opening(stage, frame, buddy_frames, prompt_font, typing, keyframes)
                    video.write(stage.tobytes())
        if process.wait():
            raise RuntimeError("Could not encode the announcement")


def main():
    parser = argparse.ArgumentParser(description="Render the Spring 2027 Hackathon sponsor reveal.")
    windows_dir = os.environ.get("WINDIR")
    consolas = Path(windows_dir) / "Fonts" / "consola.ttf" if windows_dir else None
    parser.add_argument("--terminal-font", type=Path, default=consolas,
                        help="Consolas TTF path. Defaults to the Windows system font.")
    parser.add_argument("--font", type=Path, default=ASSETS / "fonts" / "Poppins-Thin.ttf")
    parser.add_argument("--club", type=Path, default=ASSETS / "ai-club.jpg")
    parser.add_argument("--sponsor", type=Path, default=ASSETS / "anthropic.webp")
    parser.add_argument("--buddy-video", type=Path, default=ASSETS / "buddy-crop.mkv",
                        help="56 × 36 pixel Buddy foreground video.")
    parser.add_argument("--audio", type=Path, default=ASSETS / "announcement-audio.m4a")
    parser.add_argument("--cues", type=Path, default=ASSETS / "interface-cues.flac")
    parser.add_argument("--out", type=Path, default=ASSETS.parent / "build" / "announcement.mp4")
    args = parser.parse_args()
    if args.terminal_font is None or not args.terminal_font.is_file():
        parser.error("provide a valid --terminal-font path")
    render(args)


if __name__ == "__main__":
    main()
