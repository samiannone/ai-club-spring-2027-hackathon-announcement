# AI Club Spring 2027 Hackathon

A 13-second Anthropic sponsor announcement for AI Club at CU Boulder. The MP4 is portrait 1080 × 1920 at 60 fps. The terminal prompt is set in Consolas, and Buddy’s keystrokes and the text reveal follow the recorded typing clicks.

[Watch or download the final MP4](./announcement.mp4)

## Rebuild the video

Install Python 3.12 and FFmpeg with `libx264` on your `PATH`. Run these commands from the repository root.

```sh
python -m pip install -r requirements.txt
python render.py
```

The renderer uses Windows Consolas by default. To supply the font yourself, pass `--terminal-font /path/to/consola.ttf`. Use `--out` to choose the export path. The default is `build/announcement.mp4`.

`assets/` contains the supplied logos, a lossless crop of the Buddy animation, the source soundtrack, and the interface cues. The end-card typeface is Poppins Thin under the [SIL Open Font License](./assets/fonts/Poppins-OFL.txt).
