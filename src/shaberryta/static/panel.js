// 情報パネル。プラグインごとに、その更新間隔で結果を取りに行く。

const container = document.getElementById("info-panel");

export async function initPanel() {
  let plugins;
  try {
    const response = await fetch("/api/panel");
    if (!response.ok) throw new Error(`エラーが発生しました(${response.status})`);
    plugins = await response.json();
  } catch (error) {
    container.replaceChildren(errorText(errorMessage(error)));
    // 起動直後などで失敗したら、少し待ってやり直す
    setTimeout(initPanel, 10_000);
    return;
  }

  if (plugins.length === 0) {
    const empty = document.createElement("p");
    empty.className = "muted";
    empty.textContent = "表示する項目はありません";
    container.replaceChildren(empty);
    return;
  }

  container.replaceChildren(...plugins.map(startPlugin));
}

function startPlugin(plugin) {
  const section = document.createElement("div");
  section.className = "plugin";

  const title = document.createElement("h3");
  title.className = "plugin-title";
  title.textContent = plugin.title;

  const body = document.createElement("div");
  body.className = "plugin-body";
  const loading = document.createElement("p");
  loading.className = "muted";
  loading.textContent = "読み込み中…";
  body.append(loading);

  section.append(title, body);

  // 前の取得が終わってから次を予約し、遅いプラグインでも呼び出しが重ならないようにする
  const refresh = async () => {
    body.replaceChildren(...(await fetchResult(plugin.name)));
    setTimeout(refresh, plugin.interval * 1000);
  };
  refresh();
  return section;
}

async function fetchResult(name) {
  try {
    const response = await fetch(`/api/panel/${encodeURIComponent(name)}`);
    if (!response.ok) throw new Error(`エラーが発生しました(${response.status})`);
    const result = await response.json();
    if (result.error) return [errorText(result.error)];
    return [renderItems(result.items)];
  } catch (error) {
    return [errorText(errorMessage(error))];
  }
}

function renderItems(items) {
  if (items.length === 0) {
    const empty = document.createElement("p");
    empty.className = "muted";
    empty.textContent = "項目はありません";
    return empty;
  }
  const list = document.createElement("dl");
  list.className = "plugin-items";
  for (const item of items) {
    const label = document.createElement("dt");
    label.textContent = item.label;
    const value = document.createElement("dd");
    value.textContent = item.value;
    list.append(label, value);
  }
  return list;
}

function errorText(message) {
  const p = document.createElement("p");
  p.className = "error";
  p.textContent = message;
  return p;
}

function errorMessage(error) {
  // fetch 自体の失敗(サーバー停止など)は TypeError になる
  return error instanceof TypeError ? "サーバーに接続できません" : error.message;
}
