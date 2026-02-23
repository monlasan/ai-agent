/**
 * Grammy.js Telegram bot + push HTTP server.
 *
 * Architecture:
 *   Telegram <──Bot API──> Grammy bot (this process)
 *                               │ HTTP POST
 *                          api:8000/api/telegram/message
 *                               │ push reply
 *                          POST /push (local HTTP server on TELEGRAM_PUSH_PORT)
 *                               │
 *                          Telegram user
 */

import { Bot } from "grammy";
import { backend } from "./client.ts";

const BOT_TOKEN = process.env.TELEGRAM_BOT_TOKEN;
const PUSH_PORT = parseInt(process.env.TELEGRAM_PUSH_PORT ?? "8001", 10);

if (!BOT_TOKEN) {
  console.error("TELEGRAM_BOT_TOKEN is not set. Exiting.");
  process.exit(1);
}

const bot = new Bot(BOT_TOKEN);

// ── Session helper ──────────────────────────────────────────────────────────

function sessionId(chatId: number): string {
  return `telegram_${chatId}`;
}

// ── Commands ────────────────────────────────────────────────────────────────

bot.command("start", async (ctx) => {
  await ctx.reply(
    "Hello! I'm your personal AI assistant.\n\n" +
      "You can talk to me in text or send a voice note.\n" +
      "Use /clear to reset our conversation history."
  );
});

bot.command("clear", async (ctx) => {
  const sid = sessionId(ctx.chat.id);
  try {
    await backend.clearSession(sid);
    await ctx.reply("Conversation history cleared.");
  } catch {
    await ctx.reply("Couldn't clear history right now — please try again.");
  }
});

// ── Text messages ────────────────────────────────────────────────────────────

bot.on("message:text", async (ctx) => {
  const { text, chat } = ctx.message;
  try {
    // Show typing indicator while waiting
    await ctx.api.sendChatAction(chat.id, "typing");
    await backend.sendMessage(chat.id, text, sessionId(chat.id));
    // Reply is pushed via /push endpoint — no need to reply here directly.
    // If the backend doesn't push (e.g., push server unreachable), we catch below.
  } catch (err) {
    console.error("text handler error:", err);
    await ctx.reply("Sorry, something went wrong. Please try again.");
  }
});

// ── Voice messages ───────────────────────────────────────────────────────────

bot.on("message:voice", async (ctx) => {
  const { voice, chat } = ctx.message;
  try {
    await ctx.api.sendChatAction(chat.id, "typing");

    // Download the OGG voice file
    const file = await ctx.api.getFile(voice.file_id);
    const fileUrl = `https://api.telegram.org/file/bot${BOT_TOKEN}/${file.file_path}`;
    const audioRes = await fetch(fileUrl);
    const audioBuffer = await audioRes.arrayBuffer();

    // Transcribe via API
    const { text } = await backend.transcribeVoice(audioBuffer, "audio/ogg");
    if (!text.trim()) {
      await ctx.reply("I couldn't make out what you said. Please try again.");
      return;
    }

    // Echo transcription so the user knows what was heard
    await ctx.reply(`🎙️ _${text}_`, { parse_mode: "Markdown" });
    await backend.sendMessage(chat.id, text, sessionId(chat.id));
  } catch (err) {
    console.error("voice handler error:", err);
    await ctx.reply("Sorry, I couldn't process your voice message.");
  }
});

// ── Inline keyboard callbacks (approve/cancel tasks) ────────────────────────

bot.on("callback_query:data", async (ctx) => {
  const data = ctx.callbackQuery.data;
  try {
    if (data.startsWith("approve:") || data.startsWith("cancel:")) {
      const [action, taskId] = data.split(":");
      await backend.sendMessage(
        ctx.chat?.id ?? 0,
        `User ${action}d task ${taskId}`,
        sessionId(ctx.chat?.id ?? 0)
      );
      await ctx.answerCallbackQuery({ text: `${action === "approve" ? "Approved" : "Cancelled"}!` });
    } else {
      await ctx.answerCallbackQuery();
    }
  } catch (err) {
    console.error("callback error:", err);
    await ctx.answerCallbackQuery({ text: "Error handling request." });
  }
});

// ── Push HTTP server (receives replies from the Python backend) ──────────────

const server = Bun.serve({
  port: PUSH_PORT,
  async fetch(req) {
    if (req.method !== "POST" || new URL(req.url).pathname !== "/push") {
      return new Response("Not Found", { status: 404 });
    }

    let body: { chat_id: number; message: string };
    try {
      body = await req.json();
    } catch {
      return new Response("Bad Request", { status: 400 });
    }

    const { chat_id, message } = body;
    if (!chat_id || !message) {
      return new Response("Missing chat_id or message", { status: 400 });
    }

    try {
      await bot.api.sendMessage(chat_id, message, { parse_mode: "Markdown" });
      return new Response(JSON.stringify({ status: "sent" }), {
        headers: { "Content-Type": "application/json" },
      });
    } catch (err) {
      console.error("push send error:", err);
      return new Response(JSON.stringify({ status: "error", error: String(err) }), {
        status: 500,
        headers: { "Content-Type": "application/json" },
      });
    }
  },
});

console.log(`Push server listening on port ${server.port}`);

// ── Start the bot ────────────────────────────────────────────────────────────

console.log("Starting Telegram bot...");
bot.start({
  onStart: (info) => console.log(`Bot @${info.username} is running`),
});
