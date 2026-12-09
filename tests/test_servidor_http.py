"""Servidor local: protección de origen, límites y rutas, con datos ficticios."""
from pathlib import Path
import base64
import http.client
import json
import threading

import pytest

from configuracion import load_config
import puente_memoria
from puente_memoria import create_server, decode_archive, expect_keys, BODY_LIMITS, DEFAULT_BODY_LIMIT


@pytest.fixture(scope='module')
def server(tmp_path_factory):
    root = tmp_path_factory.mktemp('mi-grado-http')
    raw = {'version': 1, 'timezone': 'Europe/Madrid',
           'vaults': {'degree': 'Grado demo', 'hub': 'Centro demo', 'projects': 'Proyectos demo'},
           'runtime': 'technical', 'panel_file': 'panel.json'}
    path = root / 'config.json'
    path.write_text(json.dumps(raw), encoding='utf-8')
    config = load_config(path)
    config['demo'] = True
    guide = root / 'guia.md'
    guide.write_text('# Guía «ficticia»\n<b>negrita</b>\n', encoding='utf-8')
    config['documents'] = {'/guia.md': guide}
    instance = create_server(config, 0)
    worker = threading.Thread(target=instance.serve_forever, daemon=True)
    worker.start()
    yield instance
    instance.shutdown()
    instance.server_close()
    worker.join(timeout=3)


def call(server, method, route, body=None, headers=None, host=None):
    """Petición HTTP con control total de Host, Origin y longitud."""
    port = server.server_port
    connection = http.client.HTTPConnection('127.0.0.1', port, timeout=10)
    try:
        connection.putrequest(method, route, skip_host=True, skip_accept_encoding=True)
        connection.putheader('Host', host or f'127.0.0.1:{port}')
        for name, value in (headers or {}).items():
            connection.putheader(name, value)
        data = body if isinstance(body, bytes) else json.dumps(body).encode() if body is not None else b''
        if 'Content-Length' not in (headers or {}):
            connection.putheader('Content-Length', str(len(data)))
        connection.endheaders(data or None)
        response = connection.getresponse()
        payload = response.read()
        return response.status, dict(response.getheaders()), payload
    finally:
        connection.close()


def local_post(server, route, body, **extra):
    origin = f'http://127.0.0.1:{server.server_port}'
    headers = {'Content-Type': 'application/json', 'Origin': origin, **extra}
    return call(server, 'POST', route, body, headers)


# --- Protección de origen ---------------------------------------------------

@pytest.mark.parametrize('host', ['evil.example:80', 'attacker.invalid', '127.0.0.1:1', 'localhost'])
def test_get_rejects_foreign_host_dns_rebinding(server, host):
    status, _, body = call(server, 'GET', '/api/state', host=host)
    assert status == 403
    assert json.loads(body)['error'] == 'Origen local requerido'


def test_get_accepts_localhost_name(server):
    status, _, body = call(server, 'GET', '/api/health', host=f'localhost:{server.server_port}')
    assert status == 200
    assert json.loads(body)['service'] == 'mi-grado-memoria'


@pytest.mark.parametrize('origin', [None, 'null', 'https://example.invalid', 'http://127.0.0.1:1', 'https://127.0.0.1'])
def test_post_requires_exact_local_origin(server, origin):
    headers = {'Content-Type': 'application/json'}
    if origin:
        headers['Origin'] = origin
    status, _, _ = call(server, 'POST', '/api/local-ai/models', {}, headers)
    assert status == 403


def test_rejected_post_does_not_save(server):
    before = server.app.state()['captures']
    capture = {'id': 'captura-rechazada-01', 'subject': 'logica', 'title': 'No debería guardarse',
               'details': 'Origen ajeno.'}
    status, _, _ = call(server, 'POST', '/api/captures', capture,
                        {'Content-Type': 'application/json', 'Origin': 'https://example.invalid'})
    assert status == 403
    assert server.app.state()['captures'] == before


# --- Validación de la petición ----------------------------------------------

def test_post_requires_json_content_type(server):
    status, _, _ = local_post(server, '/api/local-ai/models', {}, **{'Content-Type': 'text/plain'})
    assert status == 415


def test_unknown_routes_are_404(server):
    assert call(server, 'GET', '/config.local.json')[0] == 404
    assert call(server, 'GET', '/../config.local.json')[0] == 404
    assert local_post(server, '/api/no-existe', {})[0] == 404


@pytest.mark.parametrize('length', ['0', '-5', 'abc'])
def test_invalid_content_length_is_rejected(server, length):
    status, _, body = local_post(server, '/api/local-ai/models', b'{}', **{'Content-Length': length})
    assert status == 400
    assert json.loads(body)['error'] == 'Tamaño no admitido'


def test_body_over_route_limit_is_rejected_before_reading(server):
    too_big = str(DEFAULT_BODY_LIMIT + 1)
    status, _, body = local_post(server, '/api/settings', b'{}', **{'Content-Length': too_big})
    assert status == 400
    assert 'Tamaño' in json.loads(body)['error']


def test_route_limits_are_larger_for_backups():
    assert BODY_LIMITS['/api/backup/restore'] > BODY_LIMITS['/api/captures'] > DEFAULT_BODY_LIMIT


def test_malformed_json_is_400(server):
    status, _, _ = local_post(server, '/api/local-ai/models', b'{no es json')
    assert status == 400


@pytest.mark.parametrize('route,body,message', [
    ('/api/local-ai/models', {'extra': 1}, 'no admite parámetros'),
    ('/api/notebook/web/prepare', {'x': 1}, 'no admite otros parámetros'),
    ('/api/notebook/web/preview', {}, 'Selecciona el JSON'),
    ('/api/notebook/web/apply', {'token': 'x'}, 'Revisa y elige'),
    ('/api/notebook/web/download', [], 'Selecciona el traslado'),
    ('/api/calendar/preview', {'content': 'x', 'otro': 1}, 'calendario'),
    ('/api/backup/preview', {'archive': 5}, 'Selecciona una copia'),
    ('/api/backup/preview', {'archive': '***'}, 'codificada'),
    ('/api/backup/restore', {'archive': 'UEs='}, 'Selecciona una copia'),
    ('/api/backup/open', {'token': 'inventado'}, 'Restaura primero'),
])
def test_operations_validate_their_parameters(server, route, body, message):
    status, _, payload = local_post(server, route, body)
    assert status == 400
    assert message in json.loads(payload)['error']


def test_backup_preview_rejects_non_zip(server):
    archive = base64.b64encode(b'esto no es un zip').decode()
    status, _, payload = local_post(server, '/api/backup/preview', {'archive': archive})
    assert status == 400
    assert json.loads(payload)['error']


# --- Respuestas ---------------------------------------------------------------

def test_security_headers_on_every_response(server):
    for status, headers, _ in (call(server, 'GET', '/api/health'), call(server, 'GET', '/no-existe')):
        assert headers['X-Content-Type-Options'] == 'nosniff'
        assert headers['Cache-Control'] == 'no-store'
        assert headers['Referrer-Policy'] == 'no-referrer'


def test_markdown_reader_escapes_title_and_body(server):
    status, headers, body = call(server, 'GET', '/guia.html')
    assert status == 200
    assert headers['Content-Type'].startswith('text/html')
    assert b'<b>' not in body
    assert '&lt;b&gt;negrita&lt;/b&gt;'.encode() in body
    assert 'Guía «ficticia»</title>'.encode() in body


def test_raw_markdown_is_plain_text(server):
    status, headers, body = call(server, 'GET', '/guia.md')
    assert status == 200
    assert headers['Content-Type'].startswith('text/plain')


def test_state_contains_panel_and_canonical_notes(server):
    status, _, body = call(server, 'GET', '/api/state')
    state = json.loads(body)
    assert status == 200
    assert state['version'] == 2
    assert len(state['canonical']) == 3
    assert all(Path(note['path']).name.endswith('.md') for note in state['canonical'])


def test_state_reuses_panel_when_nothing_changed(server):
    server.app.state()
    panel = server.app.panel
    server.app.state()
    assert server.app.panel is panel


def test_unexpected_error_is_500_and_logged(server, monkeypatch, capsys):
    def broken():
        raise RuntimeError('detalle interno')
    monkeypatch.setattr(server.app, 'state', broken)
    status, _, body = call(server, 'GET', '/api/state')
    assert status == 500
    assert 'detalle interno' not in body.decode()
    assert 'detalle interno' in capsys.readouterr().err


def test_unexpected_post_error_is_409(server, monkeypatch):
    def broken(app, raw):
        raise RuntimeError('disco lleno')
    monkeypatch.setitem(puente_memoria.POST_ROUTES, '/api/local-ai/models', broken)
    status, _, body = local_post(server, '/api/local-ai/models', {})
    assert status == 409
    assert json.loads(body)['error'].startswith('No se ha confirmado el guardado')


# --- Utilidades -------------------------------------------------------------

def test_expect_keys():
    assert expect_keys({'a': 1}, {'a'}, 'x') == {'a': 1}
    for value in (None, [], {'a': 1, 'b': 2}, {}):
        with pytest.raises(ValueError, match='mensaje'):
            expect_keys(value, {'a'}, 'mensaje')


def test_decode_archive_limits(monkeypatch):
    monkeypatch.setattr(puente_memoria, 'MAX_BYTES', 4)
    assert decode_archive({'archive': base64.b64encode(b'1234').decode()}, {'archive'}) == b'1234'
    with pytest.raises(ValueError, match='32 MB'):
        decode_archive({'archive': base64.b64encode(b'12345').decode()}, {'archive'})
