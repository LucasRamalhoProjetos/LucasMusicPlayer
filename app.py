import os
import subprocess
from flask import Flask, render_template, send_from_directory
from flask_socketio import SocketIO
from collections import defaultdict
from urllib.parse import unquote
from flask_socketio import emit

app = Flask(__name__)
app.config['SECRET_KEY'] = 'lucas123'
socketio = SocketIO(app, cors_allowed_origins="*", async_mode='eventlet')

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
VIDEO_ROOT = os.path.join(BASE_DIR, "video_library")
FFMPEG_PATH = os.path.join(BASE_DIR, "ffmpeg-7.1.1", "bin", "ffmpeg.exe")

playlist_queue = []
playlist_current_index = -1
playlist_current_video = None

def emit_full_playlist():
    socketio.emit('sync_full_playlist', {
        'playlist': playlist_queue,
        'currentIndex': playlist_current_index,
        'currentVideo': playlist_current_video
    })

@socketio.on('update_playlist')
def handle_update_playlist(data):
    global playlist_queue, playlist_current_index
    playlist_queue = data
    if not playlist_queue:
        playlist_current_index = -1
        set_current_video(None)
    socketio.emit('sync_update_playlist', playlist_queue)
    emit_full_playlist()

@socketio.on('request_playlist')
def handle_request_playlist():
    emit_full_playlist()

def set_current_video(video):
    global playlist_current_video
    playlist_current_video = video
    socketio.emit('sync_video', video)

@socketio.on('play_video')
def handle_play_video(data):
    global playlist_current_video, playlist_current_index
    playlist_current_video = data
    playlist_current_index = next(
        (idx for idx, v in enumerate(playlist_queue)
         if v.get('folder') == data.get('folder') and v.get('name') == data.get('name')),
        -1
    )
    socketio.emit('sync_video', data)
    emit_full_playlist()

@socketio.on('sync_time')
def handle_sync_time(data):
    socketio.emit('sync_time', data, broadcast=True, include_self=False)

@socketio.on('play_next')
def handle_play_next():
    global playlist_current_index, playlist_current_video
    if playlist_queue and playlist_current_index + 1 < len(playlist_queue):
        playlist_current_index += 1
        playlist_current_video = playlist_queue[playlist_current_index]
        socketio.emit('sync_video', playlist_current_video)
        emit_full_playlist()
    socketio.emit('sync_play_next')

@socketio.on('play_previous')
def handle_play_previous():
    global playlist_current_index, playlist_current_video
    if playlist_queue and playlist_current_index > 0:
        playlist_current_index -= 1
        playlist_current_video = playlist_queue[playlist_current_index]
        socketio.emit('sync_video', playlist_current_video)
        emit_full_playlist()
    socketio.emit('sync_play_previous')

@socketio.on('toggle_play_pause')
def handle_toggle_play_pause():
    socketio.emit('sync_toggle_play_pause')

@socketio.on('change_volume')
def handle_change_volume(volume):
    socketio.emit('sync_change_volume', volume)

def generate_thumbnail(folder, filename):
    folder_path = os.path.join(VIDEO_ROOT, folder)
    video_path = os.path.join(folder_path, filename)
    cover_dir = os.path.join('static', 'covers', folder)
    os.makedirs(cover_dir, exist_ok=True)
    thumb_filename = os.path.splitext(filename)[0] + ".jpg"
    thumb_path = os.path.join(cover_dir, thumb_filename)

    if not os.path.exists(thumb_path):
        try:
            subprocess.run([
                FFMPEG_PATH, "-i", video_path,
                "-ss", "00:00:05.000", "-vframes", "1", "-q:v", "2",
                thumb_path
            ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        except Exception as e:
            print(f"Erro ao gerar thumbnail para {filename}: {e}")

    return '/' + thumb_path.replace('\\', '/')

def get_video_library():
    library = defaultdict(list)
    playlists = defaultdict(list)
    for root, dirs, files in os.walk(VIDEO_ROOT):
        rel_folder = os.path.relpath(root, VIDEO_ROOT).replace('\\', '/')
        if rel_folder == '.':
            rel_folder = ''
        for f in files:
            if f.lower().endswith(('.mp4', '.mkv', '.avi', '.mov')):
                thumb = generate_thumbnail(rel_folder, f)
                video_data = {
                    'name': f,
                    'thumb': thumb,
                    'folder': rel_folder
                }
                library[rel_folder].append(video_data)
                estilo = rel_folder.split('/')[0] if rel_folder else ''
                if estilo:
                    playlists[estilo].append(video_data)
                if '/' in rel_folder:
                    cantor = rel_folder.split('/')[-1]
                    playlists[cantor].append(video_data)
                playlists[rel_folder].append(video_data)
    return dict(library), dict(playlists)

@app.route('/')
def index():
    library, _ = get_video_library()
    return render_template('index.html', library=library)

@app.route('/folder/<path:folder_name>')
def view_folder(folder_name):
    library, _ = get_video_library()
    videos = library.get(folder_name, [])
    return render_template('folder.html', folder=folder_name, videos=videos, library=library)

@app.route('/video/<path:folder>/<path:filename>')
def serve_video(folder, filename):
    safe_folder = os.path.normpath(unquote(folder))
    safe_filename = os.path.basename(unquote(filename))
    full_path = os.path.abspath(os.path.join(VIDEO_ROOT, safe_folder))
    if not full_path.startswith(os.path.abspath(VIDEO_ROOT)):
        print(f"Caminho inválido: {full_path}")
        return "Caminho inválido", 400
    video_path = os.path.join(full_path, safe_filename)
    if not os.path.exists(video_path):
        print(f"Arquivo não encontrado: {video_path}")
        return "Arquivo não encontrado", 404
    print(f"Servindo vídeo: {video_path}")
    return send_from_directory(full_path, safe_filename)

if __name__ == '__main__':
    socketio.run(app, host='0.0.0.0', port=5000, debug=True)
@app.route('/folder/<path:folder_name>')
def view_folder(folder_name):
    library, _ = get_video_library()
    videos = library.get(folder_name)
    if videos is None:
        videos = []
    return render_template('folder.html', folder=folder_name, videos=videos, library=library)

@app.route('/video/<path:folder>/<path:filename>')
def serve_video(folder, filename):
    # Decodifica possíveis caracteres especiais e espaços
    safe_folder = os.path.normpath(unquote(folder))
    safe_filename = os.path.basename(unquote(filename))
    full_path = os.path.abspath(os.path.join(VIDEO_ROOT, safe_folder))

    # Garante que o caminho está dentro da pasta base (evita path traversal)
    if not full_path.startswith(os.path.abspath(VIDEO_ROOT)):
        print(f"Caminho inválido: {full_path}")
        return "Caminho inválido", 400

    video_path = os.path.join(full_path, safe_filename)
    if not os.path.exists(video_path):
        print(f"Arquivo não encontrado: {video_path}")
        return "Arquivo não encontrado", 404

    print(f"Servindo vídeo: {video_path}")
    return send_from_directory(full_path, safe_filename)

@socketio.on("send_message")
def handle_send_message(data):
    print("Mensagem recebida:", data)
    socketio.emit("receive_message", data)


if __name__ == '__main__':
    socketio.run(app, host='0.0.0.0', port=5000, debug=False)
