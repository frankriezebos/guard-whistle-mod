# Guard Whistle

A Windows companion for any train simulator game like Train Simulator Classic or Train Sim World. It works in any game or application. Hold **B** to play a guard whistle while the game is focused. The application does not modify the game; the sound plays through Windows, not from a location in the simulated world.

- You can use the default whistle sound or upload your own mp3 of wav file.
- You can enable a timer overlay for TSC Quick Drive / Free Roam mode.
- You can enable auto whistle when using the door timer
- You change the seconds of the timer
- You can change the hotkey
- When using the default whistle split sound, you can hold the assigned key to extend your whistle sound.

![App](https://github.com/frankriezebos/guard-whistle-mod/blob/main/app.png "App")

## In action

[![Video](https://img.youtube.com/vi/nmnIq5AcPMU/0.jpg)](https://www.youtube.com/watch?v=nmnIq5AcPMU)

## How to install?

1. Download the latest version of this app over here: [Releases](https://github.com/frankriezebos/guard-whistle-mod/releases)
2. Install Python 3 for Windows with tkinter from [python.org](https://www.python.org/downloads/), if it is not already installed.
3. Open a terminal in this folder and run `py -3 -m pip install -r requirements.txt` (or `python -m pip install -r requirements.txt` if `py` is unavailable).
4. Double-click `Start Guard Whistle.bat`. Keep the window open while playing; it can be minimized.

## How to only play the whistle in the game?

1. Open the game first, for example Train Simulator Classic or Train Sim World
2. Press alt+tab
3. Run Start Guard Whistle.bat
4. Choose the game in the application list

## How does it work?

1. With the three split clips in this folder, select **Use split whistle** if it is not already selected. The whistle starts with `whistle-start.mp3`, `whistle-center.mp3` while held, and finishes with `whistle-end.mp3` when released. Hold **Hold to test** to check playback. A short press still plays the complete start and end. Presses released while the previous whistle is finishing are not replayed later.
2. To use one recording instead, choose **Choose MP3 or WAV** or **Use built-in**. A single sound plays once per press. Choose **Use split whistle** to return to the three-clip mode.
3. Choose another key or disable the global key in the window if needed. To restrict the whistle to one program, select its window name under **Application**. Open the program first and use **Refresh** if it is not listed. The default, **All applications**, preserves the original global behavior.
4. Optionally enable **TSC door timer**. Pressing **T** while Train Simulator Classic is foreground starts or restarts a 30-second timer. A visual overlay says **SOUND WHISTLE NOW** from 23 up to 26 seconds elapsed. It does not play the whistle automatically.

The timer is an estimate triggered by T, not a reading of the actual doors. Every T press restarts it, even if the doors are closing or the train has a different door cycle. It recognizes the standard 32-bit, 64-bit and DX12 Train Simulator Classic executables. The overlay does not inject into the game and may not appear in exclusive fullscreen; use windowed or borderless mode if necessary.

The listener does **not** block the key, so the active application also receives it. If B controls something in your train, choose an unused key. The dropdown shows window names, but selection matches the full executable path and applies to all windows of that program. A selected program in a different location must be selected again. If Windows cannot identify the foreground application, the scoped whistle and timer do not activate. Windows and the game must allow normal desktop keyboard hooks; elevated applications may require running this companion at the same privilege level. Some games or exclusive input modes may not deliver keys to a Windows hook.

The whistle icon appears on the running app; the batch launcher itself retains its standard Windows icon.

If Windows misses a key-release event, the companion also checks the key's current state and stops the loop when it detects the release.

## Privacy and security

The Windows keyboard hook receives keyboard events but tracks only the configured whistle key and, when the timer is enabled, T. It does not log or send keystrokes. Window titles are read for the dropdown but are not saved. Application paths and preferences are stored locally in `%LOCALAPPDATA%\GuardWhistle\settings.json`. The companion does not modify game files or automatically access the network; clicking the attribution link opens your browser. Installing dependencies uses the network.

Audio files are limited to 64 MB and 120 seconds, and decoded to bounded temporary PCM audio. The native audio decoder is not sandboxed: only open audio files you trust and have permission to use. No software can guarantee absolute security. Close the window to stop the listener.

## Sound attribution

The default split whistle is derived from [Referee Whistle Blow Gymnasium](https://pixabay.com/sound-effects/film-special-effects-referee-whistle-blow-gymnasium-6320/) by SpliceSound (Freesound), via Pixabay.

Additional whistle sound sourced from the [BBC Sound Effects library](https://sound-effects.bbcrewind.co.uk/search?q=07045055). bbc.co.uk – © copyright 2026 BBC.

## Last notes

- This app is vibecoded with love by Frank Riezebos using GitHub Copilot and Kiro for the Train Sim community :)
- Open source repository on GitHub
- Python coding language
