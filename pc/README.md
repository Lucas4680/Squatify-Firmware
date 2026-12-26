# Squatify PC app

Draws the speaker's screen, follows the music in real time and connects the
buttons and the knob to Spotify and to the Windows volume.

The PC does the drawing because the visualizer needs a graphics card. It sends
finished pictures to the speaker over the USB cable that also carries the
sound, and the speaker sends back every press and turn.

> **Warning: flashing lights.** On a big drop the screen and the light flash
> quickly. This can trigger seizures in people with photosensitive epilepsy. If
> one of them could see the speaker, set `strobe` to `false` in `config.json`,
> choose "Mega" under "Drops" in the settings and turn "Visuals" down.

## Setting up

1. **Spotify dashboard.** Open your app at
   <https://developer.spotify.com/dashboard>, go to Settings and add this
   redirect URI exactly:

       http://127.0.0.1:8888/callback

   Your account needs Premium. The client secret is not needed.

2. **Client ID.** It goes into `pc/config.json` as `spotify_client_id`.

3. **Install** (in the project folder):

       powershell -ExecutionPolicy Bypass -File pc\setup.ps1

4. **First start**, from the `pc` folder. The browser opens once to sign in:

       .venv\Scripts\python -m squatify

5. **Start with Windows:**

       powershell -ExecutionPolicy Bypass -File pc\setup.ps1 -Startup

Only one program can use the speaker's serial port. Quit the app before you
open the VS Code monitor. If the monitor is open, the app waits for it.
The speaker's log is also saved by the app, see below.

**Updating.** With git: `git pull`. With a downloaded ZIP: copy the new files
over the old folder and replace them all. Your `config.json` stays either way.
Then run step 3 again and flash the speaker as well: the app and the firmware
belong together. (The app still works with older firmware, only less smoothly.)

`python -m squatify --mirror`, while the app is running, shows a big live copy
of the speaker's screen. F11 or a double click fills the monitor, Esc goes
back. Closing it does not affect the speaker. The ultra drop (see below) is
much sharper there than on the speaker, and the window also works while the
speaker is not connected.

`python -m squatify --preview` shows the screen in a window. It also works
without the speaker: arrow keys for tracks and the knob, Enter to press the
knob, Space to play, 1 to 4 for the front buttons.

## Controls

| | Playing | Choosing music | Settings |
|---|---|---|---|
| Top 1, 2, 3 | previous, play/pause, next | same | same |
| Knob, turn | volume | move the selection | change the value |
| Knob, press | choose music | play the selection | next line, done after the last |
| Knob, hold | settings | | done |
| Front 1 | shuffle | previous page | brightness |
| Front 2 | loop: off, all songs, this song | next page | visuals |
| Front 3 | like the song | | light |
| Front 4 | visualizer or vinyl | back | visualizer or vinyl |
| Front 4, hold | settings | | done |

Playlists and followed artists take turns in the list, each with the most
recently played first.

The settings, from top to bottom: brightness, visuals, light, view and drops.

## The drops

When the music builds up and then drops hard enough, something big happens. The
line "Drops" in the settings says what:

- **Ultra** (as delivered). The screen turns out to be a pane of glass. It
  cracks on the beat while the music builds up, and in the silence before the
  drop its pieces hang in the air. Then it bursts, and you are in another
  world, drawn in 3D while you watch. There are 18 of them: a black hole, a
  festival, a city above the clouds, the inside of a breaking wave, a pool
  party, a title made of liquid paint, a million grains of sand that form the
  cover, dancing speakers and more. Every world takes its colours from the
  cover, shows the title or the cover somewhere and moves with the drums. Which
  ones come, in which order and for how long depends on the song.
- **Mega**. Stays on the normal picture and lets it go wild.

The app learns songs. The first time, it notices a drop at its first hit and
takes a guess at how long it is going to last. Once a song has played for at
least 40 seconds, the app remembers its beat and its drops. From then on it
knows a few seconds into the song when each drop comes, how big it is and how
long it lasts: the glass bursts exactly on the beat, and the show goes on for as
long as the drop, up to 64 beats. What it remembers cannot be listened to, does
not contain any titles and stays on this PC, in `%LOCALAPPDATA%\Squatify\songs`.
Those are the 400 most recent songs, about 25 MB at most. Delete the folder to
make it forget.

You can also jump to a drop. In a song that it knows, and when you go back to
see a drop once more, the app knows after three or four seconds where it is, so
start at least that long before the drop. In a song that it does not know it has
to rely on its ears, and misses about one big drop in five.

The ultra drop uses all the time the graphics card has left between two
pictures: a faster card shows the same worlds with cleaner light and softer
edges. It needs OpenGL 4.3, which nearly every card since 2013 has. It gets
ready in the background while the app starts, the first time after an update
that can take a minute. Until then, and whenever something is wrong with it,
the app uses the mega drop.

## If something is off

| What | Where |
|---|---|
| Screen stays black | the lines "From the speaker" in `app.log`: the speaker tests the screen's wiring each time it starts |
| Picture upside down | `turn_screen` in `config.json` |
| Colours look like a negative | `invert_colours` in `config.json` |
| Red and blue swapped | `swap_red_blue` in `config.json` |
| Only about 29 pictures per second | the line "Screen speed" in `app.log`. If it says that the panel cannot be tested, try `fast_screen` in `config.json` |
| Wrong dots or lines in the picture | set `LCD_SPI_HZ_FAST` to 0 in `main/ui_config.h`: slower, but safe |
| A button does nothing, or only sometimes | see below |
| Knob turns the wrong way | `KNOB_REVERSED` in `main/ui_config.h` |
| Two clicks for one step, or two steps per click | `KNOB_COUNTS_PER_CLICK` in `main/ui_config.h` |
| Picture ahead of the sound | `picture_delay_ms` in `config.json` |
| Too much flashing | `strobe` in `config.json`, and "Visuals" in the settings |
| Only mega drops, although "Ultra" is chosen | the last lines of `ultra.log` |
| A game gets jerky during a drop | choose "Mega" under "Drops" while you play |

Restart the app after a change to `config.json`. `main/ui_config.h` needs a
new build and flash.

**Buttons.** To test them, quit the app (Ctrl+C in its window, or end Python in
the Task Manager) and start this from the `pc` folder:

    .venv\Scripts\python -m squatify --buttons

Press every button ten times. Each press gives a line that says how good the
contact was:

| | |
|---|---|
| good | this button is fine |
| bad contact | it touches only for moments, or only weakly. The speaker makes the best of it, but the button should be repaired |
| no line at all | the press does not reach the ESP32 |

A wire from GND shows which part is bad:

1. Hold it against the leg of the button that goes to the ESP32. If nothing
   arrives, it is the wire or a solder joint between the button and the ESP32.
2. Hold it against the other leg, and press the button. If it is good now, the
   button's connection to GND is bad.
3. Otherwise it is the button itself. Flux can creep into it during soldering.
   Unplug the speaker, put a few drops of isopropyl alcohol into the button,
   press it many times and let it dry. If that does not help, replace it.

Of the four legs of a small push button, two and two are always connected: use
two that are diagonally opposite. One goes to the ESP32, the other to GND (or
to 3.3 V, the speaker finds out which).

The app keeps an eye on this too: `app.log` says "Button next works (wired to
GND)" the first time one is pressed, and "Button next has a bad contact" if it
does badly.

Logs are in `%LOCALAPPDATA%\Squatify`: `app.log` for the app, `ultra.log` for
the ultra drop and `speaker.log` for the speaker. Once a minute `app.log` says
how many pictures per second reach the screen and how old they are.

## Files

| | |
|---|---|
| `app.py` | main loop, what each button does |
| `audio.py` | records what Windows plays, finds the hits in it |
| `rhythm.py` | the beat, and where "the one" is |
| `drops.py`, `story.py` | finds drops and tells the parts of a song apart |
| `tone.py`, `kind.py` | chord and melody, and what kind of music it is |
| `memory.py` | remembers songs |
| `visualizer.py`, `shaders.py` | the ring and the record |
| `mega.py` | the mega drop |
| `ultra/` | the ultra drop, see `ultra/__init__.py`. Each file in `ultra/worlds/` is one world |
| `look.py` | colours from the cover |
| `ui.py`, `picker.py` | title, progress, menus, choosing music |
| `paint.py`, `gpu.py` | text, icons and shapes on the graphics card |
| `motion.py` | springs: how things move |
| `spotify.py` | Spotify's Web API |
| `nowplaying.py`, `nowstate.py` | what Windows knows about the song |
| `volume.py` | finds the speaker, sets its volume |
| `link.py`, `packer.py` | USB connection, timing and packing of the pictures |
| `mirror.py` | the big copy of the screen on the monitor |
| `buttons.py` | the button test |

Font: Inter (SIL Open Font License, `squatify/assets/Inter-OFL.txt`).
Icons: Lucide (ISC License).
