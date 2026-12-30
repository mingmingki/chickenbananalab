// Where the projects are: a copy in this browser and, for the account, the list of what was edited on the server.
// Films, photos and sounds are never sent. On another device they are chosen again.
import { store } from "@cut/media";

export class Offline extends Error {}
export class Cloud {
  constructor(conf) { this.conf = conf; this.url = conf.api; this.me = String(conf.user || ""); this.state = "ok"; }
  async ask(way, id = "", body) {
    if (!this.url) throw new Offline(); let r; try { r = await fetch(this.url + (id ? id + "/" : ""), { method: way, headers: { "X-CSRFToken": this.token(), ...(body ? { "Content-Type": "application/json" } : {}) }, body: body ? JSON.stringify(body) : undefined, credentials: "same-origin", redirect: "manual", keepalive: !!body && JSON.stringify(body).length < 60000 }); } catch { throw new Offline(); }
    if (r.type === "opaqueredirect" || r.status === 401 || r.status === 403) { this.state = "out"; throw Object.assign(new Error("로그인이 끊겼습니다."), { out: true }); } const j = await r.json().catch(() => ({})); if (!r.ok) throw Object.assign(new Error(j.error || "서버에 저장하지 못했습니다."), { status: r.status, data: j }); this.state = "ok"; return j;
  }
  token() { return document.cookie.match(/(?:^|; )csrftoken=([^;]+)/)?.[1] || this.conf.csrf || ""; }
  /** All projects of this person, the newest first. */
  async list() {
    const mine = (await store.all("films").catch(() => [])).filter(f => !f.owner || f.owner === this.me); let far = null; try { far = (await this.ask("GET")).films; } catch (e) { if (!(e instanceof Offline) && !e.out) console.warn(e); } const out = [];
    for (const f of mine) { const s = far?.find(x => x.id === f.id); if (far && !s && f.rev && f.synced === f.changed) { await store.del("films", f.id).catch(() => {}); continue; } out.push({ ...f, json: undefined, here: true, newer: !!s && s.rev > (f.rev || 0), both: !!s && s.rev > (f.rev || 0) && f.synced !== f.changed, ...(s && s.rev > (f.rev || 0) && f.synced === f.changed ? { name: s.name, seconds: s.seconds, changed: Date.parse(s.changed) } : {}) }); }
    for (const s of far || []) if (!mine.some(f => f.id === s.id)) out.push({ id: s.id, name: s.name, seconds: s.seconds, changed: Date.parse(s.changed), rev: s.rev, here: false, newer: true }); return out.sort((a, b) => b.changed - a.changed);
  }
  local(id) { return store.get("films", id).catch(() => null); }
  async open(id, far) { const f = await this.local(id); if (f && !far) return f; const s = await this.ask("GET", id); const r = { id, name: s.name, json: s.film, changed: Date.parse(s.changed), synced: Date.parse(s.changed), seconds: s.seconds, rev: s.rev, owner: this.me, poster: f?.poster }; await store.put("films", id, r).catch(() => {}); return r; }
  /** Reads a film, changes it and writes it, one after the other. Two at once would lose what the first one wrote. */
  turn(id, f) { const go = async () => { const r = f(await this.local(id)); if (r) await store.put("films", id, r); return r; }; const mine = (this.last || Promise.resolve()).then(go, go); this.last = mine.catch(() => {}); return mine; }
  /** Writes into this browser. */
  keep(f) { return this.turn(f.id, old => ({ ...old, ...f, owner: this.me })); }
  /** Sends the project to the server. Gives "both" when another device was faster. */
  async push(id, force) {
    const f = await this.local(id); if (!f || (f.synced === f.changed && !force)) return "same"; const at = f.changed;
    try { const r = await this.ask("PUT", id, { name: f.name, seconds: f.seconds, rev: force ? -1 : f.rev || 0, film: f.json }); await this.turn(id, now => now && { ...now, rev: r.rev, synced: at }); return "sent"; } catch (e) { if (e.status === 409) return "both"; if (e.status === 413) return "big"; if (e.status === 429) return "full"; if (e.out) return "out"; return "off"; }
  }
  async remove(id) { await store.del("films", id).catch(() => {}); try { await this.ask("DELETE", id); } catch (e) { if (e.status !== 404 && !(e instanceof Offline)) throw e; } }
  /** Files that no project of this browser uses any more. */
  async tidy() { const l = await store.all("films").catch(() => null); if (!l) return; const used = new Set(); for (const f of l) for (const m of f.json?.matchAll(/"id":"([0-9A-F-]{36})"/gi) || []) used.add(m[1]); for (const k of await store.keys("files").catch(() => [])) if (!used.has(k) && ((await store.get("files", k).catch(() => null))?.at || 0) < Date.now() - 864e5) for (const s of ["files", "looks", "waves"]) await store.del(s, k).catch(() => {}); }
}
