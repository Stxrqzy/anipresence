# AniPresence 4.4.1 · Appearance and performance

**[Download the Windows installer](https://github.com/Stxrqzy/anipresence/releases/download/v4.4.1/AniPresence-Setup-4.4.1.exe)** · [User guide](https://github.com/Stxrqzy/anipresence/blob/v4.4.1/docs/v4/GUIDE.md)

## Set up a day and night theme

Open **Settings → Appearance & fonts** and choose **Scheduled**. Set the local times when light and dark mode should begin. The default is light at 07:00 and dark at 19:00.

Preview an accent before applying it, resize text from 90% to 120%, or adjust corners and panel opacity. Move a slider all the way left to use the saved theme's value.

![Appearance settings with scheduled themes, text size and sliders](https://raw.githubusercontent.com/Stxrqzy/anipresence/v4.4.1/docs/v4/appearance-settings.png)

## Add an animated wallpaper

Under **Atmospheric artwork → Customize…**, choose a GIF or animated WebP for **Wallpaper** and save the theme. Animations can be up to 8 MB and 2.1 megapixels. They pause in the background. Turn off **Smooth transitions** to keep a still image. Theme exports include the first frame.

## Performance

- The main window opens as the splash fades. Resizing reuses the banner artwork until you finish dragging.
- Wheel scrolling responds immediately to direction changes. Trackpad movement follows the pixel distance reported by Windows.
- Library and anime details show placeholders while data loads. Filtering reads the selected filters once per search. Playback reuses the accent sampled from an unchanged cover.
- After five seconds minimized or hidden, AniPresence trims decoded images and releases poster frames. It also cleans up older downloaded covers automatically.

## Installation

Exit AniPresence from the tray, back up `%APPDATA%\AniPresence` privately and run Setup. Bridge 2.2.3 is unchanged. The Chromium ZIP and Firefox XPI are unsigned development packages.

**Windows installer SHA-256**
```text
499c40deb8e8b90997c606bd91bf50bb1ce8ff178ed5d8ad5b27c508a28be515
```
