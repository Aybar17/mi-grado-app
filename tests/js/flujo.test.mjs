import { describe, expect, it } from 'vitest';
import { StudyFlow as F } from './load.mjs';

const S = 'subject-datos01';
const subjects = [{ id: S, archived: false }, { id: 'subject-viejo01', archived: true }];
const task = (extra) => ({ id: 'task-x0000001', subjectId: S, title: 'Tarea', day: '', minutes: 0, done: false, archived: false, ...extra });
const exam = (extra) => task({ id: 'task-examen01', kind: 'exam', day: '2026-12-15', ...extra });

describe('recommend', () => {
  it.each([3, 481, -5, 2.5, '30'])('rechaza %j minutos disponibles', (availableMinutes) => {
    expect(() => F.recommend({ subjects, today: '2026-12-09', availableMinutes })).toThrow(/entre 5 y 480/);
  });

  it.each(['2026-02-30', '2026-13-01', '9/12/2026', undefined])('rechaza el día %j', (today) => {
    expect(() => F.recommend({ subjects, today })).toThrow(/día válido/);
  });

  it('sin nada que hacer propone elegir', () => {
    expect(F.recommend({ subjects, today: '2026-12-09' }).kind).toBe('empty');
  });

  it('ignora tareas hechas, archivadas o de asignaturas archivadas', () => {
    const tasks = [task({ id: 'task-hecha0001', done: true }), task({ id: 'task-archiv001', archived: true }),
      task({ id: 'task-viejas001', subjectId: 'subject-viejo01' })];
    expect(F.recommend({ subjects, tasks, today: '2026-12-09' }).kind).toBe('empty');
  });

  it('la tarea con fecha más próxima va primero', () => {
    const tasks = [task({ id: 'task-luego0001', day: '2026-12-11' }), task({ id: 'task-antes0001', day: '2026-12-10' })];
    expect(F.recommend({ subjects, tasks, today: '2026-12-09' }).task.id).toBe('task-antes0001');
  });

  it('una tarea atrasada se marca para revisión', () => {
    const result = F.recommend({ subjects, tasks: [task({ day: '2026-12-01' })], today: '2026-12-09', availableMinutes: 30 });
    expect(result.requiresReview).toBe(true);
  });

  it('un examen dentro de 14 días se prioriza sobre retomar la última sesión', () => {
    const sessions = [{ id: 'sesion-001', subjectId: S, createdAt: '2026-12-08T10:00:00Z' }];
    const result = F.recommend({ subjects, tasks: [exam()], sessions, today: '2026-12-09', availableMinutes: 30 });
    expect(result.task.id).toBe('task-examen01');
    expect(result.reason).toMatch(/pendiente de contraste/);
  });

  it('un examen a más de 14 días no desplaza a retomar', () => {
    const sessions = [{ id: 'sesion-001', subjectId: S, createdAt: '2026-12-08T10:00:00Z' }];
    const result = F.recommend({ subjects, tasks: [exam({ day: '2027-01-30' })], sessions, today: '2026-12-09' });
    expect(result.kind).toBe('resume');
  });

  it('si la tarea no cabe, propone un bloque parcial con el tiempo disponible', () => {
    const result = F.recommend({ subjects, tasks: [task({ day: '2026-12-10', minutes: 90 })], today: '2026-12-09', availableMinutes: 25 });
    expect(result.partial).toBe(true);
    expect(result.minutes).toBe(25);
  });

  it('sin duración estimada lo dice', () => {
    const result = F.recommend({ subjects, tasks: [task({ day: '2026-12-10' })], today: '2026-12-09', availableMinutes: 25 });
    expect(result.unknownDuration).toBe(true);
    expect(result.reason).toMatch(/sin estimar/);
  });
});

describe('preparationPlan', () => {
  it('exige un examen con fecha', () => {
    expect(() => F.preparationPlan({ task: task(), today: '2026-12-09' })).toThrow(/examen/);
    expect(() => F.preparationPlan({ task: exam({ day: '' }), today: '2026-12-09' })).toThrow(/examen/);
  });

  it('solo planifica días entre hoy y el examen, en orden', () => {
    const plan = F.preparationPlan({ task: exam(), today: '2026-12-09', availability: [
      { day: '2026-12-12', minutes: 30 }, { day: '2026-12-08', minutes: 60 }, { day: '2026-12-10', minutes: 45 },
      { day: '2026-12-15', minutes: 60 }, { day: '2026-12-16', minutes: 60 }] });
    expect(plan.blocks.map((b) => b.day)).toEqual(['2026-12-10', '2026-12-12']);
    expect(plan.blocks[0].title).toMatch(/Diagnóstico/);
    expect(plan.requiresReview).toBe(true);
  });

  it('descuenta lo ya planificado y avisa si se supera el tiempo', () => {
    const plan = F.preparationPlan({ task: exam(), today: '2026-12-09',
      availability: [{ day: '2026-12-10', minutes: 30 }],
      tasks: [task({ id: 'task-otra0001', day: '2026-12-10', minutes: 40 })] });
    expect(plan.blocks).toEqual([]);
    expect(plan.warnings[0]).toMatch(/supera el tiempo/);
    expect(plan.missing[0]).toMatch(/No hay tiempo libre/);
  });

  it('no añade bloques un día con tareas sin duración', () => {
    const plan = F.preparationPlan({ task: exam(), today: '2026-12-09',
      availability: [{ day: '2026-12-10', minutes: 60 }], tasks: [task({ id: 'task-otra0001', day: '2026-12-10', minutes: 0 })] });
    expect(plan.blocks).toEqual([]);
    expect(plan.warnings[0]).toMatch(/sin duración/);
  });

  it.each([
    [[{ day: '2026-12-10', minutes: 30 }, { day: '2026-12-10', minutes: 20 }], /repetirse/],
    [[{ day: '2026-02-30', minutes: 30 }], /válido/],
    [[{ day: '2026-12-10', minutes: 500 }], /válido/],
    [[{ day: '2026-12-10', minutes: 3 }], /válido/],
  ])('rechaza disponibilidad no válida %#', (availability, message) => {
    expect(() => F.preparationPlan({ task: exam(), today: '2026-12-09', availability })).toThrow(message);
  });

  it('sin disponibilidad pide indicarla', () => {
    expect(F.preparationPlan({ task: exam(), today: '2026-12-09' }).missing[0]).toMatch(/Indica los días/);
  });
});

describe('orderedSessions y textos', () => {
  it('ordena por fecha y conserva el orden original si empatan o no hay fecha', () => {
    const sessions = [
      { id: 'b', subjectId: S, createdAt: '2026-12-09T10:00:00Z' },
      { id: 'a', subjectId: S, createdAt: '2026-12-01T10:00:00Z' },
      { id: 'c', subjectId: S, createdAt: '2026-12-09T10:00:00Z' },
      { id: 'otra', subjectId: 'subject-otra001', createdAt: '2026-12-02T10:00:00Z' },
    ];
    expect(F.orderedSessions(sessions, S).map((s) => s.id)).toEqual(['a', 'b', 'c']);
    expect(F.orderedSessions(sessions).map((s) => s.id)).toEqual(['a', 'otra', 'b', 'c']);
  });

  it('la preparación indica lo que falta en vez de inventarlo', () => {
    const text = F.preparation({});
    expect(text).toMatch(/pendiente de indicar/);
    expect(text).toMatch(/pendiente de aportar/);
    expect(F.preparation({ minutes: 30, exercise: 'Ejercicio 3' })).toMatch(/30 minutos[\s\S]*Ejercicio 3/);
  });

  it('los campos y sus etiquetas están emparejados', () => {
    expect(F.fields).toHaveLength(F.labels.length);
  });
});
