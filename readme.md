# Discord Music Bot

A Discord bot that plays audio from YouTube in voice channels. Built with `discord.py` and `yt-dlp`, runs as a systemd service on a Raspberry Pi.

## Features

- Play songs by name or YouTube URL
- Download queue with background processing
- Local cache — re-uses already downloaded songs
- Playlist queue with skip support

## Setup

### Requirements

- Python 3.10+
- `ffmpeg` installed on the system
- A Discord bot token

### Installation

```bash
git clone <repo-url>
cd test-discord-bot
python -m venv venv
source venv/bin/activate
pip install discord.py yt-dlp
```

### Configuration

Create a `.env` file (never commit this):

```
DISCORD_TOKEN=your_token_here
```

### Running

```bash
DISCORD_TOKEN=your_token python my-bot.py
```

Or with the env file:

```bash
set -a && source discord-bot.env && set +a && python my-bot.py
```

### Running as a systemd service

Create `/etc/systemd/system/discord-bot.service`:

```ini
[Unit]
Description=Python Discord Music Bot
After=network.target

[Service]
User=<your-user>
WorkingDirectory=/path/to/test-discord-bot
EnvironmentFile=/path/to/discord-bot.env
ExecStart=/path/to/venv/bin/python my-bot.py
Restart=always

[Install]
WantedBy=multi-user.target
```

Then enable and start:

```bash
sudo systemctl daemon-reload
sudo systemctl enable discord-bot
sudo systemctl start discord-bot
```

## Commands

| Command | Description |
|---|---|
| `!play <name or URL>` | Search YouTube and add song to queue |
| `!skip` | Skip the current song |
| `!stop` | Stop playback and disconnect |
| `!leave` | Leave the voice channel |
| `!queue` | Show the current playlist |
| `!list` | List downloaded songs in cache |
| `!clear` | Delete all cached downloads |
| `!restart` | Restart the bot process |
| `!voice_debug` | Show voice channel diagnostics |
