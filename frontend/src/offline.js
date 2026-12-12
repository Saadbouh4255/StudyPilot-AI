const DB_NAME = 'studypilot-offline';
const DB_VERSION = 2;
const PACK_STORE = 'packs';
const ATTEMPT_STORE = 'attempts';
const META_STORE = 'meta';
const FORMAT = 'sp-offline-v1';
const unlockedKeys = new Map(); // accountKey -> CryptoKey (memory only)

function openDb() {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, DB_VERSION);
    req.onupgradeneeded = () => {
      const db = req.result;
      if (!db.objectStoreNames.contains(PACK_STORE)) db.createObjectStore(PACK_STORE, { keyPath: 'key' });
      if (!db.objectStoreNames.contains(ATTEMPT_STORE)) db.createObjectStore(ATTEMPT_STORE, { keyPath: 'client_attempt_id' });
      if (!db.objectStoreNames.contains(META_STORE)) db.createObjectStore(META_STORE, { keyPath: 'key' });
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error || new Error('IndexedDB unavailable'));
  });
}

async function withStore(name, mode, fn) {
  const db = await openDb();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(name, mode);
    const store = tx.objectStore(name);
    let result;
    Promise.resolve(fn(store)).then((v) => { result = v; }).catch(reject);
    tx.oncomplete = () => { db.close(); resolve(result); };
    tx.onerror = () => { db.close(); reject(tx.error || new Error('IndexedDB transaction failed')); };
  });
}

const enc = new TextEncoder();
const dec = new TextDecoder();
const b64 = {
  encode(bytes) { return btoa(String.fromCharCode(...new Uint8Array(bytes))); },
  decode(str) { return Uint8Array.from(atob(str), c => c.charCodeAt(0)); },
};
const rand = (n) => crypto.getRandomValues(new Uint8Array(n));

async function deriveKey(passphrase, salt, iterations = 150000) {
  const base = await crypto.subtle.importKey('raw', enc.encode(passphrase), 'PBKDF2', false, ['deriveKey']);
  return crypto.subtle.deriveKey(
    { name: 'PBKDF2', salt, iterations, hash: 'SHA-256' },
    base,
    { name: 'AES-GCM', length: 256 },
    false,
    ['encrypt', 'decrypt'],
  );
}

async function encryptJson(key, value) {
  const iv = rand(12);
  const plaintext = enc.encode(JSON.stringify(value));
  const ciphertext = await crypto.subtle.encrypt({ name: 'AES-GCM', iv }, key, plaintext);
  return { format: FORMAT, alg: 'AES-GCM', iv: b64.encode(iv), ciphertext: b64.encode(ciphertext) };
}

async function decryptJson(key, payload) {
  if (!payload || payload.format !== FORMAT || payload.alg !== 'AES-GCM') throw new Error('Unsupported offline pack format.');
  const iv = b64.decode(payload.iv);
  const data = b64.decode(payload.ciphertext);
  const plaintext = await crypto.subtle.decrypt({ name: 'AES-GCM', iv }, key, data);
  return JSON.parse(dec.decode(plaintext));
}

async function getMeta(accountKey) {
  return withStore(META_STORE, 'readonly', (store) => new Promise((resolve, reject) => {
    const req = store.get(accountKey); req.onsuccess = () => resolve(req.result || null); req.onerror = () => reject(req.error);
  }));
}
async function setMeta(accountKey, meta) {
  return withStore(META_STORE, 'readwrite', (store) => store.put({ key: accountKey, ...meta }));
}

export function isPackUnlocked(accountKey) { return unlockedKeys.has(accountKey); }
export function lockPack(accountKey) { unlockedKeys.delete(accountKey); }
export function lockAllPacks() { unlockedKeys.clear(); }

export async function setupPackEncryption(accountKey, passphrase) {
  if (!passphrase || passphrase.length < 8) throw new Error('Passphrase must be at least 8 characters.');
  const salt = rand(16);
  const key = await deriveKey(passphrase, salt);
  const verifier = await encryptJson(key, { accountKey, check: 'studypilot-offline' });
  await setMeta(accountKey, { format: FORMAT, kdf: 'PBKDF2-SHA256', iterations: 150000, salt: b64.encode(salt), verifier, created_at: new Date().toISOString() });
  unlockedKeys.set(accountKey, key); // memory only
  return true;
}

export async function unlockPack(accountKey, passphrase) {
  const meta = await getMeta(accountKey);
  if (!meta?.salt || !meta?.verifier) throw new Error('No encrypted offline pack is configured for this account.');
  const key = await deriveKey(passphrase, b64.decode(meta.salt), meta.iterations || 150000);
  const check = await decryptJson(key, meta.verifier);
  if (check?.accountKey !== accountKey) throw new Error('Offline pack could not be unlocked.');
  unlockedKeys.set(accountKey, key);
  return true;
}

export async function hasEncryptedPack(accountKey) {
  const meta = await getMeta(accountKey);
  return !!(meta?.salt && meta?.verifier);
}

export async function savePack(accountKey, pack) {
  const key = unlockedKeys.get(accountKey);
  if (!key) throw new Error('Offline pack is locked. Unlock it before saving.');
  const encrypted = await encryptJson(key, pack);
  return withStore(PACK_STORE, 'readwrite', (store) => store.put({ key: accountKey, format: FORMAT, encrypted, saved_at: new Date().toISOString(), accountKey }));
}

export async function getPack(accountKey) {
  const row = await withStore(PACK_STORE, 'readonly', (store) => new Promise((resolve, reject) => {
    const req = store.get(accountKey); req.onsuccess = () => resolve(req.result || null); req.onerror = () => reject(req.error);
  }));
  if (!row) return null;
  // Never return legacy plaintext sensitive content; require encrypted format.
  if (!row.encrypted || row.format !== FORMAT) return { locked: true, legacy: true };
  const key = unlockedKeys.get(accountKey);
  if (!key) return { locked: true, saved_at: row.saved_at };
  return await decryptJson(key, row.encrypted);
}

export async function removePack(accountKey) {
  unlockedKeys.delete(accountKey);
  await withStore(PACK_STORE, 'readwrite', (store) => store.delete(accountKey));
  await withStore(META_STORE, 'readwrite', (store) => store.delete(accountKey));
}

export async function queueAttempt(accountKey, attempt) {
  const key = unlockedKeys.get(accountKey);
  const record = { ...attempt, accountKey, status: 'pending', queued_at: new Date().toISOString() };
  if (!key) {
    // store minimal non-content metadata only when locked? better require unlock
    throw new Error('Offline pack is locked. Unlock before saving attempts offline.');
  }
  const encrypted = await encryptJson(key, record);
  return withStore(ATTEMPT_STORE, 'readwrite', (store) => store.put({ client_attempt_id: attempt.client_attempt_id, accountKey, format: FORMAT, encrypted, status: 'pending', queued_at: record.queued_at }));
}

export async function listPendingAttempts(accountKey) {
  const rows = await withStore(ATTEMPT_STORE, 'readonly', (store) => new Promise((resolve, reject) => {
    const req = store.getAll(); req.onsuccess = () => resolve(req.result || []); req.onerror = () => reject(req.error);
  }));
  const key = unlockedKeys.get(accountKey);
  const out = [];
  for (const row of rows.filter((a) => a.accountKey === accountKey && a.status === 'pending')) {
    if (row.encrypted && key) {
      try { out.push(await decryptJson(key, row.encrypted)); } catch { /* locked/corrupt */ }
    } else if (!row.encrypted && row.quiz_id) {
      // legacy plaintext attempt (pre-encryption) - allow sync then remove; do not expose content elsewhere
      out.push(row);
    }
  }
  return out;
}

export async function markAttemptSynced(clientAttemptId, status = 'synced') {
  return withStore(ATTEMPT_STORE, 'readwrite', (store) => new Promise((resolve, reject) => {
    const req = store.get(clientAttemptId);
    req.onsuccess = () => {
      const row = req.result; if (!row) { resolve(null); return; }
      row.status = status; row.synced_at = new Date().toISOString(); row.encrypted = undefined; // remove payload after sync
      const put = store.put(row); put.onsuccess = () => resolve(row); put.onerror = () => reject(put.error);
    }; req.onerror = () => reject(req.error);
  }));
}

export async function clearAccountAttempts(accountKey) {
  const all = await withStore(ATTEMPT_STORE, 'readonly', (store) => new Promise((resolve, reject) => {
    const req = store.getAll(); req.onsuccess = () => resolve(req.result || []); req.onerror = () => reject(req.error);
  }));
  await withStore(ATTEMPT_STORE, 'readwrite', (store) => { all.filter((a) => a.accountKey === accountKey).forEach((a) => store.delete(a.client_attempt_id)); });
}

export async function countPendingAttempts(accountKey) {
  const all = await withStore(ATTEMPT_STORE, 'readonly', (store) => new Promise((resolve, reject) => {
    const req = store.getAll(); req.onsuccess = () => resolve(req.result || []); req.onerror = () => reject(req.error);
  }));
  return all.filter((a) => a.accountKey === accountKey && a.status === 'pending').length;
}

export async function clearAccountOfflineData(accountKey) {
  lockPack(accountKey);
  await removePack(accountKey).catch(() => {});
  await clearAccountAttempts(accountKey).catch(() => {});
}
