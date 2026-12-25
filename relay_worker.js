// Cloudflare Worker — релей к Telegram Bot API.
// Нужен, когда офисная сеть блокирует api.telegram.org, но обычный HTTPS работает.
//
// Как развернуть (5 минут, бесплатного тарифа хватает):
//   1. Зарегистрируйся на https://dash.cloudflare.com
//   2. Workers & Pages -> Create -> Worker, назови, например, tg-relay
//   3. Вставь этот код вместо примера, нажми Deploy
//   4. Settings -> Variables and Secrets -> добавь два секрета:
//        BOT_TOKEN   = токен бота (тот же, что в config.json)
//        RELAY_TOKEN = любая длинная случайная строка (придумай сам)
//   5. Скопируй адрес воркера, например https://tg-relay.username.workers.dev
//   6. В config.json на компьютере добавь:
//        "relay": "https://tg-relay.username.workers.dev/?token=ТВОЙ_RELAY_TOKEN"
//      и запусти: python bambu_watch.py --test
//
// Важно: токен бота живёт только в секретах воркера, в URL его нет.

export default {
  async fetch(request, env) {
    const url = new URL(request.url);

    if (request.method === "GET") {
      return new Response("tg-relay ok", { status: 200 });
    }
    if (request.method !== "POST") {
      return new Response("method not allowed", { status: 405 });
    }
    if (!env.RELAY_TOKEN || url.searchParams.get("token") !== env.RELAY_TOKEN) {
      return new Response("forbidden", { status: 403 });
    }

    const method = (url.searchParams.get("method") || "sendMessage").replace(/[^A-Za-z]/g, "");
    const target = `https://api.telegram.org/bot${env.BOT_TOKEN}/${method}`;

    const body = await request.arrayBuffer();
    const upstream = await fetch(target, {
      method: "POST",
      headers: { "content-type": request.headers.get("content-type") || "application/octet-stream" },
      body,
    });

    return new Response(await upstream.text(), {
      status: upstream.status,
      headers: { "content-type": "application/json; charset=utf-8" },
    });
  },
};
