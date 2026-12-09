"""IA local: respuestas inesperadas de Ollama dan errores claros, sin red."""
import pytest

import conexiones
from conexiones import local_chat, local_models

MODEL = {'name': 'modelo-local:1b', 'size': 1000}
SHOW = {'model_info': {'general.architecture': 'demo'}}


def fake_ollama(monkeypatch, tags=None, show=None, chat=None):
    sent = []

    def request(route, payload=None, timeout=5):
        sent.append((route, payload))
        return {'tags': tags, 'show': show, 'chat': chat}[route]
    monkeypatch.setattr(conexiones, 'ollama_request', request)
    return sent


def question(**extra):
    return {'model': MODEL['name'], 'context': 'Contexto ficticio', 'question': '¿Qué repaso?', **extra}


def test_models_filters_cloud_remote_and_malformed_entries(monkeypatch):
    fake_ollama(monkeypatch, tags={'models': [
        MODEL,
        {'name': 'gpt-oss:cloud', 'size': 10},
        {'name': 'remoto', 'size': 10, 'remote_host': 'https://example.invalid'},
        {'name': 'sin-tamano'},
        {'name': 'tamano-texto', 'size': '10'},
        {'name': 'booleano', 'size': True},
        'no-es-un-objeto',
        None,
        {'name': 'x' * 161, 'size': 10},
    ]})
    assert local_models()['models'] == [MODEL['name']]


@pytest.mark.parametrize('tags', [None, [], {'models': 'texto'}, {}])
def test_models_rejects_invalid_list(monkeypatch, tags):
    fake_ollama(monkeypatch, tags=tags)
    with pytest.raises(ValueError, match='lista de modelos'):
        local_models()


def test_chat_sends_context_and_returns_text(monkeypatch):
    sent = fake_ollama(monkeypatch, tags={'models': [MODEL]}, show=SHOW,
                       chat={'message': {'content': 'Repasa la condición.'}})
    result = local_chat(question())
    assert result['text'] == 'Repasa la condición.'
    assert result['saved'] is False
    route, payload = sent[-1]
    assert route == 'chat' and payload['stream'] is False
    assert 'Contexto ficticio' in payload['messages'][1]['content']


@pytest.mark.parametrize('raw,message', [
    (None, 'Elige un modelo'),
    ({'model': 'a', 'context': 'b'}, 'Elige un modelo'),
    (question(question=5), 'debe contener texto'),
    (question(question='   '), 'hasta 8000'),
    (question(question='x' * 8001), 'hasta 8000'),
    (question(context='x' * 40001), 'hasta 40000'),
    (question(model='otro'), 'no está descargado'),
])
def test_chat_validates_input(monkeypatch, raw, message):
    fake_ollama(monkeypatch, tags={'models': [MODEL]}, show=SHOW, chat={})
    with pytest.raises(ValueError, match=message):
        local_chat(raw)


@pytest.mark.parametrize('show', [None, [], 'texto', {}, {'model_info': {'a': 1}, 'remote_host': 'x'}])
def test_chat_requires_proof_of_local_model(monkeypatch, show):
    fake_ollama(monkeypatch, tags={'models': [MODEL]}, show=show, chat={})
    with pytest.raises(ValueError, match='no confirma ejecución local'):
        local_chat(question())


@pytest.mark.parametrize('chat', [None, [], {}, {'message': 'texto'}, {'message': {'content': ''}},
                                  {'message': {'content': 7}}])
def test_chat_rejects_malformed_answer(monkeypatch, chat):
    fake_ollama(monkeypatch, tags={'models': [MODEL]}, show=SHOW, chat=chat)
    with pytest.raises(ValueError, match='no devolvió una respuesta de texto'):
        local_chat(question())


def test_request_refuses_redirects():
    handler = conexiones.NoRedirect()
    with pytest.raises(ValueError, match='redirigir'):
        handler.redirect_request(None, None, 302, 'Found', {}, 'https://example.invalid')
