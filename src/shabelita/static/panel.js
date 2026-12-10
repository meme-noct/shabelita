// 情報パネル。プラグインごとに、その更新間隔で結果を取りに行く。
// 1つのプラグインが失敗しても、その項目にエラーを表示するだけにする。
import { render } from "preact";
import { useEffect, useState } from "preact/hooks";
import { api } from "./api.js";
import { html } from "./ui.js";

// 一覧を取れなかったときに、やり直すまでの時間
const RETRY_MS = 10_000;

export function initPanel(container) {
  render(html`<${Panel} />`, container);
}

function Panel() {
  const [plugins, setPlugins] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    let timer = null;
    async function load() {
      try {
        setPlugins(await api("GET", "/api/panel"));
        setError(null);
      } catch (e) {
        // 起動直後などで失敗したら、少し待ってやり直す
        setError(e.message);
        timer = setTimeout(load, RETRY_MS);
      }
    }
    load();
    return () => clearTimeout(timer);
  }, []);

  if (error) return html`<p class="error">${error}</p>`;
  if (plugins === null) return null;
  if (plugins.length === 0) return html`<p class="muted">表示する項目はありません</p>`;
  return plugins.map((plugin) => html`<${Plugin} key=${plugin.name} plugin=${plugin} />`);
}

function Plugin({ plugin }) {
  const [result, setResult] = useState(null);

  useEffect(() => {
    let timer = null;
    let active = true;
    // 前の取得が終わってから次を予約し、遅いプラグインでも呼び出しが重ならないようにする
    async function refresh() {
      let next;
      try {
        next = await api("GET", `/api/panel/${encodeURIComponent(plugin.name)}`);
      } catch (e) {
        next = { error: e.message };
      }
      if (!active) return;
      setResult(next);
      timer = setTimeout(refresh, plugin.interval * 1000);
    }
    refresh();
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [plugin.name, plugin.interval]);

  return html`
    <div class="plugin">
      <h3 class="plugin-title">${plugin.title}</h3>
      <div class="plugin-body"><${PluginBody} result=${result} /></div>
    </div>
  `;
}

function PluginBody({ result }) {
  if (result === null) return html`<p class="muted">読み込み中…</p>`;
  if (result.error) return html`<p class="error">${result.error}</p>`;
  if (result.items.length === 0) return html`<p class="muted">項目はありません</p>`;
  return html`
    <dl class="plugin-items">
      ${result.items.map((item) => html`<dt>${item.label}</dt><dd>${item.value}</dd>`)}
    </dl>
  `;
}
