// サーバーの API を呼ぶ共通処理。失敗したら、画面にそのまま出せる文言で例外を投げる。

export async function api(method, url, body) {
  let response;
  try {
    response = await fetch(url, {
      method,
      headers: body === undefined ? {} : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new Error("サーバーに接続できません");
  }
  if (!response.ok) {
    throw new Error(await errorMessage(response));
  }
  return response.status === 204 ? null : response.json();
}

export async function errorMessage(response) {
  try {
    const data = await response.json();
    // 入力チェックのエラーは detail が配列になる
    if (typeof data.detail === "string") return data.detail;
  } catch {
    // JSON でない応答はステータスだけ伝える
  }
  return response.status === 422
    ? "入力内容が正しくありません"
    : `エラーが発生しました(${response.status})`;
}
