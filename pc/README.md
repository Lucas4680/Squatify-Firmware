# Squatify PC app

Draws the speaker's screen, follows the music in real time and connects the
buttons and the knob to Spotify and to the Windows volume.

The PC does the drawing because the visualizer needs a graphics card. It sends
finished pictures to the speaker over the USB cable that also carries the
sound, and the speaker sends back every press and turn.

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

`python -m squatify --preview` shows the screen in a window. It also works
without the speaker: arrow keys for tracks and the knob, Enter to press the
knob, Space to play, 1 to 4 for the front buttons.

## Controls

| | Playing | Choosing music | Settings |
|---|---|---|---|
| Top 1, 2, 3 | previous, play/pause, next | same | same |
| Knob, turn | volume | move the selection | change the value |
| Knob, press | choose music | play the selection | done |
| Front 1 | shuffle | previous page | brightness |
| Front 2 | loop: off, all songs, this song | next page | visuals |
| Front 3 | like the song | | light |
| Front 4 | settings | back | done |

Playlists and followed artists take turns in the list, each with the most
recently played first.

## If something is off

| What | Where |
|---|---|
| Screen stays black | the lines "From the speaker" in `app.log`: the speaker tests the screen's wiring each time it starts |
| Picture upside down | `screen_flip` in `config.json` |
| Colours look like a negative | `screen_invert` in `config.json` |
| Red and blue swapped | `screen_swap_red_blue` in `config.json` |
| Knob turns the wrong way | `KNOB_REVERSED` in `main/ui_config.h` |
| Two clicks for one step, or two steps per click | `KNOB_COUNTS_PER_CLICK` in `main/ui_config.h` |
| All buttons react the wrong way round | `BUTTON_PRESSED_LEVEL` in `main/ui_config.h` |
| Picture ahead of the sound | `picture_delay_ms` in `config.json` |

Restart the app after a change to `config.json`. `main/ui_config.h` needs a
new build and flash.

Logs are in `%LOCALAPPDATA%\Squatify`: `app.log` for the app and `speaker.log`
for the speaker. Once a minute `app.log` says how many pictures per second
reach the screen and how old they are.

## Files

| | |
|---|---|
| `app.py` | main loop, what each button does |
| `audio.py` | records what Windows plays, finds beats |
| `visualizer.py`, `shaders.py` | the big visualizer |
| `look.py` | colours from the cover |
| `ui.py` | text, menus, picker, spectrum |
| `spotify.py` | Spotify's Web API |
| `nowplaying.py`, `nowstate.py` | what Windows knows about the song |
| `volume.py` | finds the speaker, sets its volume |
| `link.py` | USB connection, timing of the pictures |

Font: Inter (SIL Open Font License, `squatify/assets/Inter-OFL.txt`).
Icons: Lucide (ISC License).
