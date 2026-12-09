import { describe, expect, it } from 'vitest';
import { GradeBook as C, SUBJECT, sampleBook } from './load.mjs';

const withSettings = (extra) => { const b = sampleBook(); b.settings = { ...b.settings, ...extra }; return b; };

describe('validate: forma del cuaderno', () => {
  it('acepta un cuaderno nuevo y lo normaliza a la versión 5', () => {
    const book = C.validate(sampleBook());
    expect(book.version).toBe(5);
    expect(book.connections).toEqual({ obsidian: null, ai: null });
  });

  it.each([
    [null], [{}], [{ kind: 'otro', version: 5 }], [{ kind: 'mi-grado-notebook', version: 6 }],
  ])('rechaza lo que no es un cuaderno: %j', (raw) => {
    expect(() => C.validate(raw)).toThrow(/cuaderno web de Mi grado/);
  });

  it.each([
    ['subjects', [null]],
    ['subjects', ['texto']],
    ['tasks', [null]],
    ['schedule', [42]],
    ['sessions', [[]]],
    ['requests', [null]],
  ])('un registro %s que no es un objeto da un mensaje en español', (key, value) => {
    const book = { ...sampleBook(), [key]: value };
    expect(() => C.validate(book)).toThrow('Hay un registro con un formato no válido.');
  });

  it('una referencia que no es un objeto da un mensaje en español', () => {
    const book = sampleBook();
    book.subjects[0].references = [null];
    expect(() => C.validate(book)).toThrow('Hay un registro con un formato no válido.');
  });

  it('migra un cuaderno v1 con identificador no válido sin romperse', () => {
    const v1 = { ...sampleBook(), version: 1, subjects: [{ id: 5, name: 'Datos', note: 'Apuntes' }] };
    expect(() => C.validate(v1)).toThrow('Identificador no válido.');
  });

  it('migra los apuntes de la versión 1 a un tema', () => {
    const v1 = { ...sampleBook(), version: 1, subjects: [{ id: SUBJECT, name: 'Datos', note: 'Apuntes antiguos' }] };
    const book = C.validate(v1);
    expect(book.subjects[0].topics).toHaveLength(1);
    expect(book.subjects[0].topics[0].content).toBe('Apuntes antiguos');
  });

  it.each(['../x', 'ab', 'Mayúsculas-123', 'a'.repeat(81), 'con espacio 1'])('rechaza el id %j', (id) => {
    const book = sampleBook();
    book.subjects[0].id = id;
    expect(() => C.validate(book)).toThrow('Identificador no válido.');
  });

  it('rechaza ids repetidos', () => {
    const book = sampleBook();
    book.subjects.push({ ...book.subjects[0] });
    expect(() => C.validate(book)).toThrow('Hay identificadores repetidos.');
  });

  it('rechaza tareas de asignaturas desconocidas', () => {
    const book = sampleBook();
    book.tasks.push({ id: 'task-huerfana1', subjectId: 'subject-otra001', title: 'X', day: '' });
    expect(() => C.validate(book)).toThrow('asignatura desconocida');
  });

  it('el tamaño máximo es 4 MB', () => {
    const book = sampleBook();
    book.subjects[0].topics = Array.from({ length: 50 }, (_, i) => ({
      id: `topic-grande${String(i).padStart(3, '0')}`, title: 'T', content: 'x'.repeat(99_000), filename: '', archived: false, origin: null,
    }));
    expect(() => C.validate(book)).toThrow(/4 MB/);
  });
});

describe('validate: campos', () => {
  it.each(['2026-02-30', '2026-13-01', '26-01-01', '2026-1-1'])('rechaza el día %s', (day) => {
    const book = sampleBook();
    book.tasks.push({ id: 'task-dia00001', subjectId: SUBJECT, title: 'X', day });
    expect(() => C.validate(book)).toThrow('Día no válido.');
  });

  it('acepta una tarea sin día', () => {
    const book = sampleBook();
    book.tasks.push({ id: 'task-sindia01', subjectId: SUBJECT, title: 'X', day: '' });
    expect(C.validate(book).tasks[0].day).toBe('');
  });

  it.each([3, 481, 2.5, -1, null, '30'])('rechaza %j minutos', (minutes) => {
    const book = sampleBook();
    book.tasks.push({ id: 'task-minutos1', subjectId: SUBJECT, title: 'X', day: '', minutes });
    expect(() => C.validate(book)).toThrow(/minutos/);
  });

  it.each([
    [{ day: 0, start: '10:00', end: '11:00' }],
    [{ day: 8, start: '10:00', end: '11:00' }],
    [{ day: 1, start: '11:00', end: '10:00' }],
    [{ day: 1, start: '10:00', end: '10:00' }],
  ])('rechaza el horario %j', (slot) => {
    const book = sampleBook();
    book.schedule.push({ id: 'class-lunes01', subjectId: SUBJECT, room: '', ...slot });
    expect(() => C.validate(book)).toThrow('Horario no válido.');
  });

  it('rechaza una hora mal escrita', () => {
    const book = sampleBook();
    book.schedule.push({ id: 'class-lunes01', subjectId: SUBJECT, room: '', day: 1, start: '9:00', end: '10:00' });
    expect(() => C.validate(book)).toThrow('Hora no válida.');
  });

  it.each([
    ['ugr.es', 'dirección web completa'],
    ['javascript:alert(1)', 'sin credenciales'],
    ['https://usuario:clave@ugr.es', 'sin credenciales'],
    ['ftp://ugr.es', 'sin credenciales'],
  ])('rechaza el campus %s', (campus, message) => {
    expect(() => C.validate(withSettings({ campus }))).toThrow(message);
  });

  it('normaliza una dirección de campus válida', () => {
    expect(C.validate(withSettings({ campus: 'https://prado.ugr.es' })).settings.campus).toBe('https://prado.ugr.es/');
  });

  it('un proveedor desconocido vuelve a chatgpt', () => {
    expect(C.validate(withSettings({ provider: 'otro' })).settings.provider).toBe('chatgpt');
  });

  it.each(['/etc/passwd', 'C:/notas.md', '../fuera.md', 'a/./b.md', '.obsidian/x.md', 'a<b.md', 'a\u0001.md'])(
    'rechaza la ruta local %j', (location) => {
      expect(() => C.reference({ id: 'ref-local0001', title: 'Apuntes', kind: 'local-file', location })).toThrow(/ruta relativa/);
    });

  it('convierte barras de Windows en rutas locales', () => {
    const ref = C.reference({ id: 'ref-local0001', title: 'Apuntes', kind: 'local-file', location: 'Tema 1\\notas.md' });
    expect(ref.location).toBe('Tema 1/notas.md');
  });

  it('una referencia de descripción no guarda ubicación', () => {
    const ref = C.reference({ id: 'ref-desc00001', title: 'Libro', kind: 'description', location: 'algo' });
    expect(ref.location).toBe('');
  });

  it('descarta una prueba de conexión que no corresponde a la configuración', () => {
    const book = { ...withSettings({ vault: 'Grado' }), version: 5,
      connections: { obsidian: { challenge: 'check-abcdef', binding: 'Otra', checkedAt: null }, ai: null } };
    expect(C.validate(book).connections.obsidian).toBeNull();
  });
});

describe('parse', () => {
  it('JSON roto da un mensaje en español', () => {
    expect(() => C.parse('{')).toThrow('El archivo no es un JSON válido.');
  });

  it('rechaza archivos de más de 4 MB y valores que no son texto', () => {
    expect(() => C.parse('x'.repeat(C.MAX + 1))).toThrow(/4 MB/);
    expect(() => C.parse(null)).toThrow(/4 MB/);
  });

  it('ida y vuelta conserva el cuaderno', () => {
    const book = C.validate(sampleBook());
    expect(C.parse(JSON.stringify(book))).toEqual(book);
  });
});

describe('respuestas de la IA', () => {
  const request = (book) => {
    book.requests.push({ id: 'req-sesion0001', subjectId: SUBJECT, createdAt: '2026-12-09T10:00:00.000Z', goal: 'Repasar medias',
      topicIds: ['topic-medias01'], referenceIds: [], minutes: 30, exercise: '', checkpoint: '' });
    return C.validate(book);
  };
  const answer = (book, extra = {}) => ({ kind: 'mi-grado-result', version: 1, notebookId: book.id, sessionId: 'req-sesion0001',
    subjectId: SUBJECT, attempt: 'Calculé la media', help: 'Ninguna', result: 'Correcto', nextStep: 'Mediana', ...extra });

  it('aplica una respuesta y detecta el duplicado idéntico', () => {
    const book = request(sampleBook());
    const first = C.applyResponse(answer(book), book);
    expect(first.duplicate).toBe(false);
    expect(first.book.sessions).toHaveLength(1);
    expect(first.book.sessions[0].source).toBe('ai-reviewed');
    expect(C.applyResponse(answer(book), first.book).duplicate).toBe(true);
  });

  it('no sobrescribe una sesión guardada con otro contenido', () => {
    const book = request(sampleBook());
    const { book: saved } = C.applyResponse(answer(book), book);
    expect(() => C.applyResponse(answer(book, { result: 'Distinto' }), saved)).toThrow(/otro contenido/);
  });

  it.each([
    [{ notebookId: 'book-otro' }, /no pertenece/],
    [{ kind: 'otro' }, /no pertenece/],
    [{ sessionId: 'req-inventada1' }, /No existe la sesión/],
    [{ attempt: 5 }, /Texto ausente/],
  ])('rechaza respuestas ajenas o mal formadas: %j', (extra, message) => {
    const book = request(sampleBook());
    expect(() => C.applyResponse(answer(book, extra), book)).toThrow(message);
  });
});

describe('temas', () => {
  it('addTopic no modifica el cuaderno original', () => {
    const book = C.validate(sampleBook());
    const before = JSON.stringify(book);
    const next = C.addTopic(book, SUBJECT, 'Varianza', 'Dispersión de los datos.');
    expect(JSON.stringify(book)).toBe(before);
    expect(next.subjects[0].topics.map((t) => t.title)).toContain('Varianza');
  });

  it('textHash ignora la diferencia entre CRLF y LF', async () => {
    expect(await C.textHash('a\r\nb')).toBe(await C.textHash('a\nb'));
    expect(await C.textHash('a\nb')).toMatch(/^[a-f0-9]{64}$/);
  });
});

describe('utilidades', () => {
  it('localDay usa la fecha local con ceros', () => {
    expect(C.localDay(new Date(2026, 0, 5, 23, 30))).toBe('2026-01-05');
  });

  it('uid genera identificadores válidos y distintos', () => {
    const a = C.uid('task'), b = C.uid('task');
    expect(a).not.toBe(b);
    expect(() => C.validate({ ...sampleBook(), id: C.uid('book') })).not.toThrow();
  });

  it('overview cuenta pendientes y atrasadas solo de asignaturas activas', () => {
    const book = sampleBook();
    book.tasks.push(
      { id: 'task-atrasada1', subjectId: SUBJECT, title: 'A', day: '2026-12-01' },
      { id: 'task-futura001', subjectId: SUBJECT, title: 'B', day: '2026-12-20' },
      { id: 'task-hecha0001', subjectId: SUBJECT, title: 'C', day: '2026-12-01', done: true },
    );
    const summary = C.overview(C.validate(book), '2026-12-09');
    expect(summary.pending).toHaveLength(2);
    expect(summary.overdue.map((t) => t.id)).toEqual(['task-atrasada1']);
  });
});
