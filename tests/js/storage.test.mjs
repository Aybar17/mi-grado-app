import { beforeEach, describe, expect, it } from 'vitest';
import { IDBFactory } from 'fake-indexeddb';
import { GradeBook as C, loadStorage, sampleBook } from './load.mjs';

let storage, db;

beforeEach(async () => {
  ({ BookStorage: storage } = loadStorage(new IDBFactory()));
  db = await storage.open();
});

describe('BookStorage', () => {
  it('sin cuaderno guardado devuelve null', async () => {
    expect(await storage.load(db)).toBeNull();
  });

  it('guarda, incrementa la revisión y vuelve a cargar', async () => {
    const first = await storage.save(db, sampleBook(), null);
    expect(first.rev).toBe(1);
    const second = await storage.save(db, first, first);
    expect(second.rev).toBe(2);
    expect(await storage.load(db)).toEqual(second);
  });

  it('detecta un cambio hecho desde otra pestaña', async () => {
    const first = await storage.save(db, sampleBook(), null);
    await storage.save(db, first, first);
    await expect(storage.save(db, first, first)).rejects.toThrow(/Otra pestaña/);
  });

  it('no sobrescribe sin la versión esperada', async () => {
    await storage.save(db, sampleBook(), null);
    await expect(storage.save(db, sampleBook(), null)).rejects.toThrow(/Otra pestaña/);
  });

  it('restaurar otro cuaderno guarda una copia del anterior', async () => {
    const current = await storage.save(db, sampleBook(), null);
    await storage.save(db, sampleBook(), current, 'before-restore');
    const history = await storage.history(db);
    expect(history).toHaveLength(1);
    expect(history[0].reason).toBe('before-restore');
    expect(history[0].book.id).toBe(current.id);
  });

  it('al abrir un cuaderno antiguo lo convierte y guarda el original', async () => {
    const old = { ...sampleBook(), version: 4 };
    await new Promise((resolve, reject) => {
      const tx = db.transaction('books', 'readwrite');
      tx.objectStore('books').put(old, 'current');
      tx.oncomplete = resolve; tx.onerror = () => reject(tx.error);
    });
    const loaded = await storage.load(db);
    expect(loaded.version).toBe(5);
    const [copy] = await storage.history(db);
    expect(copy.reason).toBe('before-upgrade');
    expect(copy.book.version).toBe(4);
  });

  it('no guarda un cuaderno no válido', async () => {
    await expect(storage.save(db, { ...sampleBook(), id: '../x' }, null)).rejects.toThrow('Identificador no válido.');
    expect(await storage.load(db)).toBeNull();
  });

  it('marca la última exportación por cuaderno', async () => {
    const book = await storage.save(db, sampleBook(), null);
    expect(await storage.exportInfo(db, book.id)).toBeNull();
    await storage.markExport(db, book);
    expect((await storage.exportInfo(db, book.id)).rev).toBe(book.rev);
  });

  it('el validador del almacenamiento es el de la aplicación', () => {
    expect(C.validate(sampleBook()).version).toBe(5);
  });
});

describe('sin IndexedDB', () => {
  it('explica que el navegador no permite guardar', async () => {
    const { BookStorage } = loadStorage(undefined);
    await expect(BookStorage.open()).rejects.toThrow(/navegación privada/);
  });
});
