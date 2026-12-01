// サーバーの API を呼ぶ共通処理。失敗したら、画面にそのまま出せる文言で例外を投げる。

export async function api(method, url, body) {
  const response = await request(method, url, body);
  return response.status === 204 ? null : response.json();
}

export function conversationUrl(id) {
  return `/api/conversations/${encodeURIComponent(id)}`;
}

// うちの子に話しかけ、返答の断片ごとに onDelta を呼ぶ。最後に届く done か error の行を返す。
// 最後まで受け取れなければ、会話欄に出す文言で例外を投げる
export async function streamChat(body, onDelta) {
  const response = await request("POST", "/api/chat", body);

  // 1 行に 1 件の JSON が届く
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    let chunk;
    try {
      chunk = await reader.read();
    } catch {
      throw new Error("通信が途中で切れました");
    }
    if (chunk.done) break;
    buffer += chunk.value;
    let newline;
    while ((newline = buffer.indexOf("\n")) >= 0) {
      const line = buffer.slice(0, newline);
      buffer = buffer.slice(newline + 1);
      if (!line.trim()) continue;
      let event;
      try {
        event = JSON.parse(line);
      } catch {
        throw new Error("サーバーの応答を読み取れませんでした");
      }
      if (event.type === "delta") onDelta(event.text);
      else if (event.type === "error" || event.type === "done") return event;
    }
  }
  throw new Error("通信が途中で切れました");
}

// 成功した応答を返す。接続できないときや失敗の応答は、画面に出す文言で例外を投げる
async function request(method, url, body) {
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
  return response;
}

async function errorMessage(response) {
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
