// Carga los scripts clásicos del navegador tal como los usa la aplicación.
import { createRequire } from 'node:module';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import path from 'node:path';

const require = createRequire(import.meta.url);
export const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..');

export const GradeBook = require(path.join(ROOT, 'web/app/core.js'));
export const StudyFlow = require(path.join(ROOT, 'flujo-estudio.js'));

/** Ejecuta web/app/storage.js con las globales que espera (window, indexedDB, GradeBook). */
export function loadStorage(indexedDB) {
  const window = {};
  const source = readFileSync(path.join(ROOT, 'web/app/storage.js'), 'utf8');
  new Function('window', 'indexedDB', 'GradeBook', source)(window, indexedDB, GradeBook);
  window.indexedDB = indexedDB;
  return { BookStorage: window.BookStorage, window };
}

export const SUBJECT = 'subject-datos01';

/** Cuaderno mínimo válido con una asignatura, un tema y una referencia. */
export function sampleBook() {
  const book = GradeBook.newBook('Cuaderno de prueba');
  book.subjects.push({
    id: SUBJECT, name: 'Datos', archived: false, checkpoint: '', nextPractice: '',
    references: [{ id: 'ref-material01', title: 'Relación 1', kind: 'web', location: 'https://example.invalid/r1', link: '', detail: '', archived: false }],
    topics: [{ id: 'topic-medias01', title: 'Medias', content: 'La media resume los datos.', filename: '', archived: false, origin: null }],
  });
  return book;
}
