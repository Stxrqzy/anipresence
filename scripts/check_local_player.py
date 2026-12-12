"""Exercise the native readers with a disposable silent playback fixture."""
import argparse
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.core import local_players


def check(player, executable):
    with tempfile.TemporaryDirectory(prefix="anipresence-local-") as profile:
        # The players sniff RIFF audio independently of the filename.
        path = Path(profile) / "Local Fixture - 12.50.mkv"
        with wave.open(str(path), "wb") as audio:
            audio.setnchannels(1)
            audio.setsampwidth(1)
            audio.setframerate(8000)
            audio.writeframes(b"\x80"*8000*60)
        if player == "mpv":
            local_players.MPV_PIPE += "-" + secrets.token_hex(8)
            args = ["--no-config", "--ao=null", "--vo=null", "--input-ipc-server="+local_players.MPV_PIPE]
            read = local_players.mpv
        else:
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            password = secrets.token_hex(16)
            local_players.VLC_STATUS = local_players.VLC_STATUS.replace(":8080", f":{port}")
            args = ["--ignore-config", "--no-one-instance", "--no-media-library", "--no-qt-privacy-ask",
                    "--no-qt-updates-notif", "-I", "dummy",
                    "--aout=dummy", "--extraintf=http", "--http-host=127.0.0.1",
                    f"--http-port={port}", "--http-password="+password]
            read = lambda: local_players.vlc(password)
        process = subprocess.Popen([str(executable), *args, str(path)], cwd=profile,
                                   env=dict(os.environ, APPDATA=profile, LOCALAPPDATA=profile,
                                            VLC_PLUGIN_PATH=str(executable.parent / "plugins")),
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            deadline = time.monotonic()+20
            first = None
            while process.poll() is None and time.monotonic() < deadline:
                try:
                    item = read()
                except OSError:
                    item = None
                if item:
                    assert item.cleaned_title == "Local Fixture" and item.episode == "12.50"
                    assert not item.url and profile not in repr(item)
                    assert 59 <= item.video.duration <= 61
                    if first is None:
                        first = item.video.current_time
                    elif item.video.current_time >= first+2 and not item.video.paused:
                        print(json.dumps(dict(player=player, elapsed=item.video.current_time-first,
                                              title=item.cleaned_title, episode=item.episode)))
                        return
                time.sleep(.25)
            raise AssertionError(f"{player}: no advancing position (exit={process.poll()}, first={first})")
        finally:
            if process.poll() is None:
                process.terminate()
            process.wait(timeout=10)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("player", choices=("mpv", "vlc"))
    parser.add_argument("executable", type=Path)
    args = parser.parse_args()
    check(args.player, args.executable.resolve(strict=True))
