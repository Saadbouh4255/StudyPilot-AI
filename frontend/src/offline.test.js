import { beforeEach, describe, expect, it } from 'vitest'
import { webcrypto } from 'node:crypto'

class FakeReq { constructor(result) { this.result = result; this.onsuccess=null; this.onerror=null; this.onupgradeneeded=null } }
class FakeStore {
  constructor(map){ this.map=map }
  _req(fn){ const r=new FakeReq(); queueMicrotask(()=>{ try { r.result = fn(); r.onsuccess&&r.onsuccess() } catch(e){ r.error=e; r.onerror&&r.onerror() } }); return r }
  put(v){ return this._req(()=>{ this.map.set(v.key ?? v.client_attempt_id, structuredClone(v)); return v }) }
  get(k){ return this._req(()=> this.map.has(k) ? structuredClone(this.map.get(k)) : undefined) }
  delete(k){ return this._req(()=>{ this.map.delete(k) }) }
  getAll(){ return this._req(()=> [...this.map.values()].map(v=>structuredClone(v))) }
}
class FakeTx {
  constructor(stores){ this.stores=stores; this.onerror=null; this.oncomplete=null; this._pending=0; setTimeout(()=>this.oncomplete&&this.oncomplete(),0) }
  objectStore(name){ return new FakeStore(this.stores[name]) }
}
class FakeDB { constructor(){ this.stores={packs:new Map(), attempts:new Map(), meta:new Map()}; this.objectStoreNames={contains:(n)=>n in this.stores} } transaction(name){ return new FakeTx(this.stores) } close(){} createObjectStore(name){ this.stores[name]=new Map() } }

beforeEach(() => {
  const db = new FakeDB()
  globalThis.indexedDB = { open: () => { const r=new FakeReq(db); r.result=db; queueMicrotask(()=>{ if (r.onupgradeneeded) r.onupgradeneeded(); r.onsuccess&&r.onsuccess() }); return r } }
  if (!globalThis.crypto?.subtle) globalThis.crypto = webcrypto
})

describe('offline encrypted storage', () => {
  it('encrypts/decrypts pack and rejects wrong passphrase', async () => {
    const mod = await import('./offline.js')
    const account = 'studypilot.offline.alice'
    await mod.setupPackEncryption(account, 'correct horse battery')
    await mod.savePack(account, { key: account, pack_id: 'p1', course: { title: 'Physics', analysis: { summary: 'secret' } } })
    const loaded = await mod.getPack(account)
    expect(loaded.course.title).toBe('Physics')
    expect(loaded.course.analysis.summary).toBe('secret')
    mod.lockPack(account)
    const locked = await mod.getPack(account)
    expect(locked.locked).toBe(true)
    await expect(mod.unlockPack(account, 'wrong passphrase')).rejects.toThrow()
  })

  it('clears unlocked key from memory on lockAllPacks', async () => {
    const mod = await import('./offline.js')
    const account = 'studypilot.offline.bob'
    await mod.setupPackEncryption(account, 'correct horse battery')
    expect(mod.isPackUnlocked(account)).toBe(true)
    mod.lockAllPacks()
    expect(mod.isPackUnlocked(account)).toBe(false)
  })
})
