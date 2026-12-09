"""Servicio solo local; captura declaraciones sin inferir aprendizaje."""
from rutas import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
import argparse
import base64
import hashlib
import html
import json
import subprocess
import sys
import threading
import traceback

from configuracion import ROOT, add_options, load_config, read_panel, subject_source
from generar_panel import build, note_url
import memoria
import persistencia_capturas as storage
from conexiones import read_settings, save_settings, calendar_preview, import_calendar, local_models, local_chat
from gestion import management_state, save_subject, save_task, save_schedule, save_reference
from copias import export_backup, preview_backup, restore_backup, MAX_BYTES
from cuaderno_web import export_notebook, imported_topics
from intercambio_web import prepare_exchange, preview_exchange, apply_exchange, download_exchange

GENERAL_SUBJECT = 'General / disponibilidad'

# Archivos de la aplicación cuyo cambio obliga a regenerar el panel.
APP_FILES = ('panel-template.html', 'team-ui.js', 'panel-extra.js', 'modelos.json', 'extension_panel.py',
             'apoyo-diseno.css', 'conexiones-ui.js', 'gestion-ui.js', 'intercambio-ui.js', 'materiales-ui.js',
             'identidad.css', 'assets/mi-grado.svg', 'interfaz.js', 'flujo-estudio.js')

MIB = 1024 * 1024
DEFAULT_BODY_LIMIT = 200_000
BODY_LIMITS = {'/api/captures': 300_000,
               '/api/notebook/web/preview': 5 * MIB,
               '/api/backup/preview': 45 * MIB,
               '/api/backup/restore': 45 * MIB}
# Cuerpo máximo que se consume antes de responder 403 (evita un reset TCP en Windows).
REJECTED_BODY_DRAIN = 200_000


def file_stamp(file):
    """Identidad barata de un archivo: ruta, fecha de modificación y tamaño."""
    info = file.stat()
    return (str(file), info.st_mtime_ns, info.st_size)


def sha256_file(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


class Application:
    def __init__(self, config):
        self.config = config
        self.lock = threading.RLock()
        self.panel = build(config)
        self.last_signature = None
        self.restorations = {}
        self.refresh_subjects(self.panel['subjects'])
        cfg = {'timezone': 'Europe/Madrid',
               'vaults': [str(v) for v in config['vaults'].values()],
               'central': str(config['vaults']['hub']),
               'files': [], 'folders': [str(config['captures']), str(config['vaults']['hub'] / 'Notas diarias')],
               'forbidden': ['.obsidian', '.git', '.venv', 'sources'],
               'state': str(config['runtime'] / 'capture-state.json'),
               'history': str(config['runtime'] / 'capture-history'),
               'backups': str(config['runtime'] / 'capture-backups')}
        self.capture_config = config.get('memory_config') or config['runtime'] / 'capture-config.json'
        if config.get('memory_config'):
            existing = memoria.Memory(self.capture_config)
            # Reutilizar el protocolo anterior sin sustituir su alcance ni puntos.
            if (not existing.allowed(config['captures'] / 'scope-check.md')
                    or not existing.allowed(config['vaults']['hub'] / 'Notas diarias' / 'scope-check.md')):
                raise ValueError('La configuración de memoria no autoriza capturas y diario en estos destinos')
        elif not self.capture_config.exists() or memoria.read_json(self.capture_config) != cfg:
            memoria.atomic_json(self.capture_config, cfg)

    @staticmethod
    def refresh_subjects(subjects):
        """Las capturas solo aceptan asignaturas configuradas y «general»."""
        storage.SUBJECTS = {s['id']: s['name'] for s in subjects}
        storage.SUBJECTS['general'] = GENERAL_SUBJECT

    def store(self):
        c = self.config
        self.refresh_subjects(read_panel(c)['subjects'])
        return storage.CaptureStore(memoria, self.capture_config, c['vaults']['degree'], c['vaults']['hub'], c['captures'])

    def save(self, raw):
        with self.lock:
            return self.store().save(raw)

    def goal_file(self):
        return Path(self.config.get('goals_file') or self.config['vaults']['hub'] / '30 Áreas/Objetivos/Objetivos.md')

    def signature(self, today):
        """Huella de todo lo que puede cambiar el panel; si coincide, no se regenera."""
        config = self.config
        entries = [file_stamp(file)
                   for vault in config['vaults'].values() for file in sorted(vault.rglob('*.md'))
                   if '.obsidian' not in file.parts and file.resolve().is_relative_to(vault)]
        watched = [config['panel_file'], *(ROOT / name for name in APP_FILES),
                   config['runtime'] / 'conexiones.json',
                   config['runtime'] / 'equipo.local.json', config['runtime'] / 'equipo.example.json']
        entries.extend(file_stamp(file) for file in watched if file.exists())
        entries.append(('today', today))
        # Las fichas y objetivos pueden restaurarse conservando tamaño y fecha.
        # Su SHA protege la vigencia; no se lee el cuerpo de las otras áreas.
        subjects = read_panel(config)['subjects']
        for subject in subjects:
            file = subject_source(config, subject)
            if file.exists():
                entries.append(('canonical-sha', str(file), sha256_file(file)))
        try:
            entries.extend(('web-topic-sha', json.dumps(record, sort_keys=True, ensure_ascii=False))
                           for record, _ in imported_topics(config, subjects))
        except (ValueError, KeyError, OSError, TypeError) as error:
            entries.append(('web-topic-issue', str(error)))
        goals = self.goal_file()
        if goals.exists():
            entries.append(('goal-sha', sha256_file(goals)))
        return hashlib.sha256(json.dumps(entries).encode()).hexdigest()

    def canonical_notes(self):
        degree = self.config['vaults']['degree']
        notes = []
        for subject in self.panel['subjects']:
            file = subject_source(self.config, subject)
            if file.exists():
                notes.append({'id': subject['id'], 'path': file.as_posix(),
                              'text': file.read_text(encoding='utf-8-sig'),
                              'modified': file.stat().st_mtime_ns,
                              'url': note_url(degree, file.relative_to(degree).as_posix())})
        return notes

    def state(self):
        with self.lock:
            now = memoria.madrid_time()
            signature = self.signature(now[:10])
            if signature != self.last_signature:
                self.panel = build(self.config, now)
                self.last_signature = signature
            captures, capture_issues, journal_issues = self.store().read_all()
            return {'version': 2, 'panel': self.panel, 'captures': captures, 'canonical': self.canonical_notes(),
                    'notes': self.panel['notes'], 'memory': self.panel['memory'],
                    'panelRevision': self.panel['revision'], 'captureIssues': capture_issues,
                    'journalIssues': journal_issues, 'issues': capture_issues + journal_issues,
                    'snapshotDate': self.panel.get('checked'), 'today': now[:10], 'time': now,
                    'daily': self.config.get('daily', 'no configurada')}


# --- Operaciones POST -------------------------------------------------------
# Cada operación recibe la aplicación y el JSON ya leído y devuelve el cuerpo de
# la respuesta. ValueError y KeyError se responden con 400.

def expect_keys(raw, keys, message):
    if not isinstance(raw, dict) or set(raw) != set(keys):
        raise ValueError(message)
    return raw


def decode_archive(raw, keys):
    expect_keys(raw, keys, 'Selecciona una copia de Mi grado.')
    if not isinstance(raw['archive'], str):
        raise ValueError('Selecciona una copia de Mi grado.')
    try:
        data = base64.b64decode(raw['archive'], validate=True)
    except ValueError:
        raise ValueError('La copia no está codificada correctamente.') from None
    if len(data) > MAX_BYTES:
        raise ValueError('La copia supera 32 MB.')
    return data


def locked(operation):
    """Ejecuta una operación sobre la configuración con el cerrojo de la aplicación."""
    def run(app, raw):
        with app.lock:
            return operation(app.config, raw)
    return run


def post_captures(app, raw):
    return {'capture': app.save(raw)}


def post_web_prepare(app, raw):
    if raw != {}:
        raise ValueError('La preparación no admite otros parámetros.')
    return prepare_exchange(app)


def post_web_preview(app, raw):
    expect_keys(raw, {'book'}, 'Selecciona el JSON del cuaderno web.')
    return preview_exchange(app, raw['book'])


def post_web_apply(app, raw):
    expect_keys(raw, {'token', 'choices'}, 'Revisa y elige los cambios antes de guardarlos.')
    return apply_exchange(app, raw['token'], raw['choices'])


def post_web_download(app, raw):
    expect_keys(raw, {'exchangeId'}, 'Selecciona el traslado que has revisado.')
    return download_exchange(app, raw['exchangeId'])


def post_backup_preview(app, raw):
    return preview_backup(decode_archive(raw, {'archive'}))


def post_backup_restore(app, raw):
    data = decode_archive(raw, {'archive', 'sha'})
    with app.lock:
        result = restore_backup(data, raw['sha'])
        token = hashlib.sha256(result['config'].encode()).hexdigest()
        app.restorations[token] = result['config']
        result['token'] = token
    return result


def post_backup_open(app, raw):
    if not isinstance(raw, dict) or set(raw) != {'token'} or raw['token'] not in app.restorations:
        raise ValueError('Restaura primero el cuaderno en esta sesión.')
    path = app.restorations[raw['token']]
    frozen = getattr(sys, 'frozen', False)
    command = [sys.executable] + ([] if frozen else [str(ROOT / 'escritorio.py')]) + ['--config', path]
    subprocess.Popen(command, cwd=ROOT, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    return {'opened': True}


def post_calendar_preview(app, raw):
    expect_keys(raw, {'content'}, 'Selecciona un calendario .ics.')
    with app.lock:
        return calendar_preview(app.config, raw['content'])


def post_calendar_import(app, raw):
    with app.lock:
        return import_calendar(app.config, raw, app.save)


def post_local_models(app, raw):
    if raw != {}:
        raise ValueError('La consulta de modelos no admite parámetros.')
    return local_models()


def post_local_chat(app, raw):
    return local_chat(raw)


POST_ROUTES = {
    '/api/captures': post_captures,
    '/api/settings': locked(save_settings),
    '/api/calendar/preview': post_calendar_preview,
    '/api/calendar/import': post_calendar_import,
    '/api/local-ai/models': post_local_models,
    '/api/local-ai/chat': post_local_chat,
    '/api/manage/subject': locked(save_subject),
    '/api/manage/task': locked(save_task),
    '/api/manage/schedule': locked(save_schedule),
    '/api/manage/reference': locked(save_reference),
    '/api/backup/preview': post_backup_preview,
    '/api/backup/restore': post_backup_restore,
    '/api/backup/open': post_backup_open,
    '/api/notebook/web/prepare': post_web_prepare,
    '/api/notebook/web/preview': post_web_preview,
    '/api/notebook/web/apply': post_web_apply,
    '/api/notebook/web/download': post_web_download,
}


def reader_page(file):
    """Documento Markdown configurado, mostrado como texto escapado."""
    text = file.read_text(encoding='utf-8-sig')
    title = next((line.lstrip('# ').strip() for line in text.splitlines() if line.startswith('# ')), file.stem)
    page = ('<!doctype html><html lang="es"><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>' + html.escape(title) + '</title>'
            '<style>body{max-width:1000px;margin:32px auto;padding:0 24px;font:16px/1.6 system-ui}'
            'pre{white-space:pre-wrap;overflow-wrap:anywhere;font:15px/1.6 ui-monospace,monospace}</style>'
            '<a href="/panel.html#asignaturas">Volver a mis asignaturas</a>'
            '<h1>' + html.escape(title) + '</h1><pre>' + html.escape(text) + '</pre></html>')
    return page.encode('utf-8')


def report_unexpected(method, route):
    """Deja constancia técnica en la consola sin enviar el detalle al navegador."""
    if sys.stderr is not None:
        print(f'[mi-grado] {method} {route} falló:', file=sys.stderr)
        traceback.print_exc(file=sys.stderr)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def local_hosts(self):
        port = self.server.server_port
        return f'127.0.0.1:{port}', f'localhost:{port}'

    def safe_host(self):
        # Protección contra DNS rebinding: solo nombres locales con este puerto.
        return self.headers.get('Host') in self.local_hosts()

    def safe_origin(self):
        return self.headers.get('Origin') in tuple('http://' + host for host in self.local_hosts())

    def output(self, code, data, content='application/json; charset=utf-8'):
        body = json.dumps(data, ensure_ascii=False).encode() if isinstance(data, (dict, list)) else data
        self.send_response(code)
        self.send_header('Content-Type', content)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.end_headers()
        self.wfile.write(body)

    def content_length(self):
        try:
            return int(self.headers.get('Content-Length', '0'))
        except ValueError:
            return -1

    def drain_rejected_body(self):
        # Consumir cuerpos pequeños ya enviados evita un reset TCP antes del 403
        # en Windows; no se interpretan ni guardan datos de un origen rechazado.
        length = self.content_length()
        if 0 < length <= REJECTED_BODY_DRAIN:
            try:
                self.connection.settimeout(2)
                self.rfile.read(length)
            except OSError:
                pass

    def get_response(self, app, route):
        if route == '/api/health':
            instance = hashlib.sha256(str(app.config['path']).encode()).hexdigest()[:16]
            return 200, {'service': 'mi-grado-memoria', 'version': 2, 'demo': app.config['demo'], 'instance': instance}
        if route == '/api/state':
            return 200, app.state()
        if route == '/api/settings':
            return 200, read_settings(app.config)
        if route == '/api/manage':
            with app.lock:
                return 200, management_state(app.config)
        if route == '/api/backup/download':
            return 200, export_backup(app), 'application/zip'
        if route == '/api/notebook/web':
            return 200, export_notebook(app)
        if route in ('/', '/panel.html'):
            return 200, (app.config['runtime'] / 'panel.html').read_bytes(), 'text/html; charset=utf-8'
        documents = app.config.get('documents', {})
        if route in documents:
            return 200, documents[route].read_bytes(), 'text/plain; charset=utf-8'
        readers = {name.removesuffix('.md') + '.html': file for name, file in documents.items()}
        if route in readers:
            return 200, reader_page(readers[route]), 'text/html; charset=utf-8'
        return 404, {'error': 'Ruta no disponible'}

    def do_GET(self):
        if not self.safe_host():
            return self.output(403, {'error': 'Origen local requerido'})
        route = urlsplit(self.path).path
        try:
            return self.output(*self.get_response(self.server.app, route))
        except ValueError as error:
            return self.output(400, {'error': str(error)})
        except Exception:
            report_unexpected('GET', route)
            return self.output(500, {'error': 'No se pudo consultar la fuente local; revisar configuración y archivos'})

    def do_POST(self):
        if not self.safe_host() or not self.safe_origin():
            self.drain_rejected_body()
            return self.output(403, {'error': 'Origen local requerido'})
        if self.headers.get('Content-Type', '').split(';')[0] != 'application/json':
            return self.output(415, {'error': 'Se requiere JSON'})
        route = urlsplit(self.path).path
        operation = POST_ROUTES.get(route)
        if operation is None:
            return self.output(404, {'error': 'Ruta no disponible'})
        try:
            size = self.content_length()
            if not 0 < size <= BODY_LIMITS.get(route, DEFAULT_BODY_LIMIT):
                raise ValueError('Tamaño no admitido')
            raw = json.loads(self.rfile.read(size))
            return self.output(200, operation(self.server.app, raw))
        except (ValueError, KeyError) as error:
            return self.output(400, {'error': str(error)})
        except Exception as error:
            report_unexpected('POST', route)
            return self.output(409, {'error': 'No se ha confirmado el guardado: ' + str(error)})


def create_server(config, port=8770):
    server = ThreadingHTTPServer(('127.0.0.1', port), Handler)
    try:
        server.app = Application(config)
    except Exception:
        server.server_close()
        raise
    return server


def main():
    parser = add_options(argparse.ArgumentParser(description=__doc__))
    parser.add_argument('--capture', type=Path, help='JSON de una declaración explícita')
    parser.add_argument('--refresh', action='store_true')
    parser.add_argument('--port', type=int, default=8770)
    args = parser.parse_args()
    config = load_config(args.config, args.demo)
    if args.capture or args.refresh:
        app = Application(config)
        result = app.save(memoria.read_json(args.capture)) if args.capture else {'status': 'generated', 'demo': config['demo']}
        print(json.dumps(result, ensure_ascii=False))
        return
    with create_server(config, args.port) as server:
        print(f'Panel local: http://127.0.0.1:{server.server_port}/panel.html', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    main()
