import discord
from discord.ext import commands, tasks
import yt_dlp
import os
import shutil
import asyncio
import threading
import queue
import re
import collections
import sys
import glob

# Set your bot's command prefix and intents
intents = discord.Intents.default()
intents.message_content = True
intents.voice_states = True
bot = commands.Bot(command_prefix='!', intents=intents)

# Set the download directory
DOWNLOAD_DIR = "downloads"
if not os.path.exists(DOWNLOAD_DIR):
    os.makedirs(DOWNLOAD_DIR)

# ytdl options to get info without downloading
info_ytdl_options = {
    'quiet': True,
    'no_warnings': True,
}

# ytdl options for search and download, using video ID for file name
download_ytdl_options = {
        'format': 'bestaudio/best',
        'extractaudio': True,
        'audioformat': 'mp3',
        'outtmpl': 'downloads/%(extractor)s-%(id)s-%(title)s.%(ext)s',
        'restrictfilenames': True,
        'noplaylist': True,
        'nocheckcertificate': True,
        'ignoreerrors': False,
        'logtostderr': False,
        'quiet': True,
        'verbose': True,
        'no_warnings': True,
        'default_search': 'auto',
        'source_address': '0.0.0.0',
        'keepvideo': False,
        'postprocessors': [{
            'key': 'FFmpegExtractAudio',
            'preferredcodec': 'mp3',
            'preferredquality': '192',
        }],
        # Use iOS client to avoid 403 errors
        'extractor_args': {
            'youtube': {
                'player_client': ['ios', 'android', 'web'],
                'player_skip': ['webpage', 'configs'],
            }
        },
    }

# Queues for managing downloads and playback
download_queue = queue.Queue()
play_queue = collections.deque() # Use a deque for an efficient playlist queue

# Global variables for bot state
current_text_channel = None
is_playing = False
current_player = None

# Thread for handling downloads
def download_worker():
    while True:
        ctx, url = download_queue.get()
        try:
            # Use the video ID to ensure a unique, valid filename
            with yt_dlp.YoutubeDL(info_ytdl_options) as ydl:
                info = ydl.extract_info(url, download=False)
                video_id = info['id']
                song_title = info['title']

            # Perform the download and conversion
            with yt_dlp.YoutubeDL(download_ytdl_options) as ydl:
                ydl.download([url])

            # yt-dlp output template may include extractor/title, so resolve the
            # actual post-processed mp3 path instead of assuming "{id}.mp3".
            filepath = os.path.join(DOWNLOAD_DIR, f"{video_id}.mp3")
            if not os.path.exists(filepath):
                candidates = glob.glob(os.path.join(DOWNLOAD_DIR, f"*{video_id}*.mp3"))
                if candidates:
                    filepath = max(candidates, key=os.path.getmtime)
                else:
                    raise FileNotFoundError(
                        f"Downloaded audio file not found for video id {video_id}"
                    )

            # Put the song in the play queue
            play_queue.append({'ctx': ctx, 'filepath': filepath, 'title': song_title})
            asyncio.run_coroutine_threadsafe(
                ctx.send(f"✅ Download complete! Added **{song_title}** to the queue."), bot.loop)

            # If the bot is not playing, start playback
            if not is_playing:
                asyncio.run_coroutine_threadsafe(play_next_song(), bot.loop)

        except Exception as e:
            asyncio.run_coroutine_threadsafe(ctx.send(f"❌ Error during download: {e}"), bot.loop)
        finally:
            download_queue.task_done()

# Start the download thread
threading.Thread(target=download_worker, daemon=True).start()

# A callback function that runs after a song finishes
def after_song_finished(error):
    global is_playing
    is_playing = False
    if error:
        print(f"Player error: {error}")
    
    # Remove the song that just finished
    if play_queue:
        play_queue.popleft()
    
    # Run the play_next_song coroutine
    coro = play_next_song()
    fut = asyncio.run_coroutine_threadsafe(coro, bot.loop)
    try:
        fut.result()
    except Exception as e:
        print(f"Error in after_song_finished callback: {e}")

async def play_next_song():
    global is_playing, current_player
    if is_playing or not play_queue:
        return

    is_playing = True
    song = play_queue[0]
    ctx = song['ctx']
    filepath = song['filepath']
    song_title = song['title']
    
    voice_client = ctx.voice_client

    # Choose a target voice channel from the command author.
    # If we don't have one, we cannot safely start playback.
    target_channel = ctx.author.voice.channel if ctx.author.voice else None
    if target_channel is None:
        is_playing = False
        return await ctx.send("You must be in a voice channel to play music!")

    try:
        if voice_client is None or not voice_client.is_connected():
            voice_client = await target_channel.connect(timeout=15.0, reconnect=False)
        elif voice_client.channel != target_channel:
            await voice_client.move_to(target_channel)
    except Exception as e:
        is_playing = False
        err_text = str(e)
        if "4017" in err_text:
            return await ctx.send(
                "❌ This voice channel appears to require E2EE (DAVE), which this bot client "
                "cannot join. Please use a standard voice channel or disable E2EE for the channel."
            )
        return await ctx.send(f"❌ Could not connect to voice channel: {e}")

    try:
        audio_source = discord.FFmpegPCMAudio(source=filepath)
        voice_client.play(audio_source, after=after_song_finished)
        current_player = voice_client
        await ctx.send(f'▶️ Now playing: **{song_title}**')
    except Exception as e:
        await ctx.send(f"❌ An error occurred during playback: {e}")
        is_playing = False
        play_queue.popleft() # Remove the problematic song from queue
        await play_next_song() # Try to play the next song

@bot.event
async def on_ready():
    print(f'Logged in as {bot.user.name}')
    print('Ready to receive commands!')

@bot.command(name='play')
async def play_song(ctx, *, query: str):
    """
    Adds a song to the playlist.
    """
    global current_text_channel
    current_text_channel = ctx.channel

    await ctx.send(f'Searching for **{query}**... 🎶')

    try:
        if query.startswith('http://') or query.startswith('https://'):
            url = query
        else:
            with yt_dlp.YoutubeDL(info_ytdl_options) as ydl:
                info = ydl.extract_info(f"ytsearch:{query}", download=False)['entries'][0]
                url = info['webpage_url']

        with yt_dlp.YoutubeDL(info_ytdl_options) as ydl:
            info = ydl.extract_info(url, download=False)
            song_title = info.get('title', 'unknown title')
            video_id = info.get('id')

        cached_candidates = glob.glob(os.path.join(DOWNLOAD_DIR, f"*{video_id}*.mp3"))
        if cached_candidates:
            filepath = max(cached_candidates, key=os.path.getmtime)
            await ctx.send(f'The song **{song_title}** is already downloaded. Adding to queue! 💾')
            play_queue.append({'ctx': ctx, 'filepath': filepath, 'title': song_title})
            if not is_playing:
                await play_next_song()
        else:
            await ctx.send(f'Downloading **{song_title}**... This may take a moment.')
            download_queue.put((ctx, url))

    except IndexError:
        await ctx.send('Could not find any results for that query.')
    except Exception as e:
        await ctx.send(f'❌ An error occurred: {e}')

@bot.command(name='skip')
async def skip_song(ctx):
    """
    Skips the current song in the playlist.
    """
    global current_player
    if not current_player or not current_player.is_playing():
        return await ctx.send("There is no song currently playing to skip.")
    
    current_player.stop()
    await ctx.send("⏩ Skipped to the next song.")

@bot.command(name='stop')
async def stop_playing(ctx):
    """Stops the current playback and disconnects the bot."""
    global is_playing, play_queue
    voice_client = ctx.voice_client
    
    if voice_client and voice_client.is_playing():
        voice_client.stop()
    if voice_client:
        await voice_client.disconnect()
        play_queue.clear()
        is_playing = False
    await ctx.send('⏹️ Stopped playback and disconnected.')

@bot.command(name='leave')
async def leave_channel(ctx):
    """Makes the bot leave the voice channel."""
    voice_client = ctx.voice_client
    if voice_client:
        await voice_client.disconnect()
        await ctx.send('👋 Left the voice channel.')
    else:
        await ctx.send('I am not in a voice channel.')

@bot.command(name='restart')
async def restart_bot(ctx):
    """Restarts the bot."""
    await ctx.send('🔄 Restarting...')
    os.execv(sys.executable, ['python'] + sys.argv)

@bot.command(name='clear')
async def clear_cache(ctx):
    """Deletes all downloaded songs."""
    try:
        if os.path.exists(DOWNLOAD_DIR):
            shutil.rmtree(DOWNLOAD_DIR)
            os.makedirs(DOWNLOAD_DIR)
            await ctx.send('🗑️ All downloaded songs have been cleared.')
        else:
            await ctx.send('No songs to clear.')
    except Exception as e:
        await ctx.send(f'❌ An error occurred while clearing the cache: {e}')

@bot.command(name='list')
async def list_songs(ctx):
    """Lists all downloaded songs."""
    files = os.listdir(DOWNLOAD_DIR)
    if not files:
        await ctx.send("No songs have been downloaded yet.")
        return
    
    # You might want to get the actual titles instead of file names here
    songs_list = "\n".join(files)
    await ctx.send(f"Here are the downloaded songs:\n```\n{songs_list}\n```")

@bot.command(name='queue')
async def list_queue(ctx):
    """Shows the current song queue."""
    if not play_queue:
        await ctx.send("The playlist is empty.")
        return
    
    queue_list = "\n".join([f"{i+1}. {song['title']}" for i, song in enumerate(play_queue)])
    await ctx.send(f"Current Playlist:\n```\n{queue_list}\n```")

@bot.command(name='voice_debug')
async def voice_debug(ctx):
    """Shows voice-channel diagnostics for the command author and bot."""
    if not ctx.guild:
        return await ctx.send("This command can only be used in a server.")

    if not ctx.author.voice or not ctx.author.voice.channel:
        return await ctx.send("You are not in a voice channel.")

    ch = ctx.author.voice.channel
    me = ctx.guild.me
    perms = ch.permissions_for(me)
    details = [
        f"channel: {ch.name}",
        f"type: {ch.type}",
        f"user_limit: {ch.user_limit}",
        f"bitrate: {ch.bitrate}",
        f"connect: {perms.connect}",
        f"speak: {perms.speak}",
        f"view_channel: {perms.view_channel}",
        f"use_voice_activation: {perms.use_voice_activation}",
        f"priority_speaker: {perms.priority_speaker}",
    ]
    await ctx.send("Voice debug:\n```" + "\n".join(details) + "```")


token = os.getenv("DISCORD_TOKEN")
if not token:
    raise RuntimeError(
        "DISCORD_TOKEN is not set. Configure it in the systemd EnvironmentFile "
        "or export it before starting the bot."
    )

bot.run(token)