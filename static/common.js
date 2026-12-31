const $ = (s, el = document) => el.querySelector(s);
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const store = {
  get(k, d) { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch {} }
};
async function api(path, body, token) {
  const headers = {};
  if (token) headers.Authorization = 'Bearer ' + token;
  const res = await fetch(path, body ? { method: 'POST', headers, body: JSON.stringify(body) } : { headers });
  const data = await res.json();
  if (!res.ok) throw Object.assign(new Error(data.error), { status: res.status });
  return data;
}
function toast(msg) {
  const el = document.createElement('div');
  el.className = 'toast'; el.textContent = msg;
  document.body.append(el);
  setTimeout(() => el.remove(), 3000);
}
function theme(s) {
  const r = document.documentElement.style;
  r.setProperty('--primary', s.primary); r.setProperty('--dark', s.dark); r.setProperty('--bg', s.background);
}
const mapLink = o => `https://www.openstreetmap.org/?mlat=${Number(o.lat)}&mlon=${Number(o.lng)}#map=18/${Number(o.lat)}/${Number(o.lng)}`;
/* Login screen shared by chef and admin. Calls start(token) when signed in. */
function login(role, start) {
  const token = store.get(role + 'Token');
  if (token) return start(token);
  document.body.innerHTML = `<form class="login panel"><h2>${role === 'chef' ? 'Chef' : 'Admin'} login</h2>
    <label>Password</label><input type="password" required autocomplete="current-password">
    <button class="btn wide">Log in</button></form>`;
  $('form').onsubmit = async e => {
    e.preventDefault();
    try {
      const { token } = await api('/api/login', { role, password: $('input').value });
      store.set(role + 'Token', token); location.reload();
    } catch (err) { toast(err.message); }
  };
}
function logout(role) { store.set(role + 'Token', null); location.reload(); }
