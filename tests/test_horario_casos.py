"""Horario: casos límite de la tabla editable."""
import pytest

from horario import DAYS, load_schedule

HEADER = '| Día | Inicio | Fin | Asignatura | Tipo | Aula |\n|---|---|---|---|---|---|\n'


@pytest.fixture
def degree(tmp_path):
    (tmp_path / '00 Dashboard').mkdir()
    return tmp_path


def write(degree, body):
    note = degree / '00 Dashboard/Horario de clase.md'
    note.write_text(body, encoding='utf-8')
    return note


def test_metadata_lines_and_sorting(degree):
    write(degree, 'Grupo: B\nPeriodo: Primer cuatrimestre\nFuente: https://example.invalid\n' + HEADER +
          '| Miércoles | 09:00 | 11:00 | Datos | Teoría | 1 |\n'
          '| Lunes | 12:00 | 13:00 | Lógica | Prácticas | 2 |\n'
          '| Lunes | 08:30 | 10:30 | Sistemas | Teoría | 3 |\n')
    result = load_schedule(degree)
    assert result['group'] == 'B'
    assert result['period'] == 'Primer cuatrimestre'
    assert result['note'] == ''
    assert [(c['day'], c['start']) for c in result['classes']] == [
        ('Lunes', '08:30'), ('Lunes', '12:00'), ('Miércoles', '09:00')]
    assert result['issues'] == []
    assert result['url'].startswith('obsidian://open?vault=')


@pytest.mark.parametrize('row', [
    '| Lunes | 10:00 | 10:00 | Igual | Teoría | 1 |',      # fin igual que inicio
    '| Lunes | 11:00 | 10:00 | Al revés | Teoría | 1 |',    # fin antes que inicio
    '| Lunes | 9:00 | 10:00 | Sin cero | Teoría | 1 |',      # formato HH:mm
    '| Lunes | 24:00 | 25:00 | Fuera | Teoría | 1 |',
    '| Funday | 10:00 | 11:00 | Día raro | Teoría | 1 |',
    '| Lunes | 10:00 | 11:00 |  | Teoría | 1 |',            # sin asignatura
    '| Lunes | 10:00 | 11:00 | Corta | Teoría |',           # columnas de menos
    '| Lunes | 10:00 | 11:00 | Larga | Teoría | 1 | extra |',
])
def test_invalid_rows_are_reported_not_invented(degree, row):
    write(degree, HEADER + row + '\n')
    result = load_schedule(degree)
    assert result['classes'] == []
    assert len(result['issues']) == 1


def test_bom_and_text_outside_table_are_ignored(degree):
    note = degree / '00 Dashboard/Horario de clase.md'
    note.write_bytes('﻿# Horario\n\nTexto libre | con barra\n'.encode() + HEADER.encode() +
                     '| Viernes | 15:00 | 17:00 | Datos | Teoría | 4 |\n'.encode())
    result = load_schedule(degree)
    assert [c['day'] for c in result['classes']] == ['Viernes']


def test_sha_changes_with_content(degree):
    write(degree, HEADER)
    first = load_schedule(degree)['sha']
    write(degree, HEADER + '| Martes | 10:00 | 11:00 | Datos | Teoría | 1 |\n')
    assert load_schedule(degree)['sha'] != first


def test_days_are_monday_first():
    assert DAYS[0] == 'Lunes' and DAYS[-1] == 'Domingo' and len(DAYS) == 7
