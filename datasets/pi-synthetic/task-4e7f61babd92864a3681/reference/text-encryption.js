'use strict';

/**
 * text-encryption.js
 *
 * A small, dependency-free CommonJS library for encrypting and decrypting
 * UTF-8 strings with AES-256-GCM.
 *
 * Encrypted payloads use the format:
 *
 *     v1.<iv>.<authTag>.<ciphertext>
 *
 * where every component is encoded as unpadded base64url.
 *
 * Usage:
 *
 *     const { generateKey, encryptText, decryptText } = require('./text-encryption.js');
 *
 *     const key = generateKey();
 *     const token = encryptText('hello world', key);
 *     decryptText(token, key); // => 'hello world'
 */

const crypto = require('node:crypto');

const ALGORITHM = 'aes-256-gcm';
const VERSION = 'v1';
const KEY_BYTES = 32; // AES-256
const IV_BYTES = 12; // 96-bit nonce, the recommended size for GCM
const AUTH_TAG_BYTES = 16; // default GCM tag length

/**
 * Generate a fresh random 32-byte key suitable for AES-256-GCM.
 *
 * @returns {Buffer} A new 32-byte key (a distinct Buffer on every call).
 */
function generateKey() {
  return crypto.randomBytes(KEY_BYTES);
}

/**
 * Encrypt a string with AES-256-GCM.
 *
 * @param {string} plaintext The text to encrypt.
 * @param {Buffer|Uint8Array} key A 32-byte key, e.g. from {@link generateKey}.
 * @returns {string} `v1.<iv>.<authTag>.<ciphertext>` in unpadded base64url.
 */
function encryptText(plaintext, key) {
  if (typeof plaintext !== 'string') {
    throw new TypeError('encryptText: plaintext must be a string');
  }

  const rawKey = toKeyBuffer(key);

  const iv = crypto.randomBytes(IV_BYTES);
  const cipher = crypto.createCipheriv(ALGORITHM, rawKey, iv, {
    authTagLength: AUTH_TAG_BYTES,
  });

  const ciphertext = Buffer.concat([
    cipher.update(plaintext, 'utf8'),
    cipher.final(),
  ]);

  return [
    VERSION,
    toBase64Url(iv),
    toBase64Url(cipher.getAuthTag()),
    toBase64Url(ciphertext),
  ].join('.');
}

/**
 * Decrypt a string produced by {@link encryptText}.
 *
 * @param {string} payload `v1.<iv>.<authTag>.<ciphertext>` in unpadded base64url.
 * @param {Buffer|Uint8Array} key The same 32-byte key used for encryption.
 * @returns {string} The original plaintext.
 * @throws {TypeError} If the arguments or the payload format are invalid.
 * @throws {Error} If the authentication tag does not verify (wrong key or tampering).
 */
function decryptText(payload, key) {
  if (typeof payload !== 'string') {
    throw new TypeError('decryptText: payload must be a string');
  }

  const rawKey = toKeyBuffer(key);

  const parts = payload.split('.');
  if (parts.length !== 4) {
    throw new TypeError(
      'decryptText: payload must have the format v1.<iv>.<authTag>.<ciphertext>',
    );
  }

  const [version, ivPart, authTagPart, ciphertextPart] = parts;
  if (version !== VERSION) {
    throw new TypeError(`decryptText: unsupported version "${version}"`);
  }

  const iv = fromBase64Url(ivPart);
  const authTag = fromBase64Url(authTagPart);
  const ciphertext = fromBase64Url(ciphertextPart);

  if (iv.length !== IV_BYTES) {
    throw new TypeError(`decryptText: iv must be ${IV_BYTES} bytes`);
  }
  if (authTag.length !== AUTH_TAG_BYTES) {
    throw new TypeError(`decryptText: auth tag must be ${AUTH_TAG_BYTES} bytes`);
  }

  const decipher = crypto.createDecipheriv(ALGORITHM, rawKey, iv, {
    authTagLength: AUTH_TAG_BYTES,
  });
  decipher.setAuthTag(authTag);

  return Buffer.concat([decipher.update(ciphertext), decipher.final()]).toString(
    'utf8',
  );
}

/**
 * Validate and normalize a key argument to a 32-byte Buffer.
 *
 * @param {Buffer|Uint8Array} key
 * @returns {Buffer}
 */
function toKeyBuffer(key) {
  const rawKey = Buffer.isBuffer(key) ? key : Buffer.from(key ?? '');
  if (rawKey.length !== KEY_BYTES) {
    throw new TypeError(
      `key must be exactly ${KEY_BYTES} bytes (got ${rawKey.length})`,
    );
  }
  return rawKey;
}

/**
 * Encode a Buffer as unpadded base64url.
 *
 * @param {Buffer} buffer
 * @returns {string}
 */
function toBase64Url(buffer) {
  return buffer.toString('base64url');
}

/**
 * Decode an unpadded (or padded) base64url string to a Buffer.
 *
 * @param {string} value
 * @returns {Buffer}
 */
function fromBase64Url(value) {
  if (!/^[A-Za-z0-9_-]*$/.test(value)) {
    throw new TypeError('payload components must be base64url encoded');
  }
  return Buffer.from(value, 'base64url');
}

module.exports = {
  generateKey,
  encryptText,
  decryptText,
};
