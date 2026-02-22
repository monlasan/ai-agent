"use strict";

const fs = require("fs");

/**
 * Rolling short-term conversation memory with optional JSON persistence.
 */
class ConversationMemory {
  /**
   * @param {number} maxMessages - Maximum number of messages to retain.
   */
  constructor(maxMessages = 10) {
    this._maxMessages = maxMessages;
    this._messages = [];
  }

  /**
   * Add a message to the conversation history.
   * @param {"user"|"assistant"|"system"} role
   * @param {string} content
   */
  add(role, content) {
    this._messages.push({ role, content });
    if (this._messages.length > this._maxMessages) {
      this._messages.shift();
    }
  }

  /**
   * Return the current conversation context as an array of message objects.
   * @returns {{ role: string, content: string }[]}
   */
  getContext() {
    return [...this._messages];
  }

  clear() {
    this._messages = [];
  }

  get length() {
    return this._messages.length;
  }

  /**
   * Persist the current messages to a JSON file.
   * @param {string} path
   */
  persist(path = "memory.json") {
    fs.writeFileSync(path, JSON.stringify(this._messages, null, 2));
  }

  /**
   * Load messages from a JSON file (if it exists).
   * @param {string} path
   */
  load(path = "memory.json") {
    if (!fs.existsSync(path)) return;
    const messages = JSON.parse(fs.readFileSync(path, "utf8"));
    for (const msg of messages) {
      this._messages.push(msg);
      if (this._messages.length > this._maxMessages) {
        this._messages.shift();
      }
    }
  }
}

module.exports = { ConversationMemory };
