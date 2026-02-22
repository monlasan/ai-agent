"use strict";

/**
 * PCM audio utilities for 16kHz mono 16-bit LE audio (whisper.cpp input format).
 */

const SAMPLE_RATE = 16000;
const FRAME_DURATION_MS = 20;
const SAMPLES_PER_FRAME = (SAMPLE_RATE * FRAME_DURATION_MS) / 1000; // 320
const BYTES_PER_FRAME = SAMPLES_PER_FRAME * 2; // 640 (16-bit)

/**
 * Accumulates raw PCM frames and flushes to a single Buffer.
 */
class AudioBuffer {
  constructor() {
    this._chunks = [];
    this._totalBytes = 0;
  }

  push(chunk) {
    this._chunks.push(chunk);
    this._totalBytes += chunk.length;
  }

  flush() {
    const result = Buffer.concat(this._chunks, this._totalBytes);
    this._chunks = [];
    this._totalBytes = 0;
    return result;
  }

  get byteLength() {
    return this._totalBytes;
  }

  clear() {
    this._chunks = [];
    this._totalBytes = 0;
  }
}

/**
 * Wrap raw PCM bytes (16-bit LE, mono) in a WAV header.
 * @param {Buffer} pcmBuffer
 * @param {number} sampleRate
 * @returns {Buffer}
 */
function pcmToWav(pcmBuffer, sampleRate = SAMPLE_RATE) {
  const numChannels = 1;
  const bitsPerSample = 16;
  const byteRate = (sampleRate * numChannels * bitsPerSample) / 8;
  const blockAlign = (numChannels * bitsPerSample) / 8;
  const dataSize = pcmBuffer.length;
  const headerSize = 44;
  const buf = Buffer.alloc(headerSize + dataSize);

  buf.write("RIFF", 0);
  buf.writeUInt32LE(36 + dataSize, 4);
  buf.write("WAVE", 8);
  buf.write("fmt ", 12);
  buf.writeUInt32LE(16, 16); // PCM chunk size
  buf.writeUInt16LE(1, 20);  // PCM format
  buf.writeUInt16LE(numChannels, 22);
  buf.writeUInt32LE(sampleRate, 24);
  buf.writeUInt32LE(byteRate, 28);
  buf.writeUInt16LE(blockAlign, 32);
  buf.writeUInt16LE(bitsPerSample, 34);
  buf.write("data", 36);
  buf.writeUInt32LE(dataSize, 40);
  pcmBuffer.copy(buf, headerSize);

  return buf;
}

/**
 * Split a PCM buffer into frames of BYTES_PER_FRAME each.
 * @param {Buffer} pcmBuffer
 * @returns {Buffer[]}
 */
function splitFrames(pcmBuffer) {
  const frames = [];
  for (let i = 0; i + BYTES_PER_FRAME <= pcmBuffer.length; i += BYTES_PER_FRAME) {
    frames.push(pcmBuffer.subarray(i, i + BYTES_PER_FRAME));
  }
  return frames;
}

module.exports = {
  SAMPLE_RATE,
  FRAME_DURATION_MS,
  SAMPLES_PER_FRAME,
  BYTES_PER_FRAME,
  AudioBuffer,
  pcmToWav,
  splitFrames,
};
