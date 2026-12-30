/** Minimal path-safety helpers for BFF proxy routes.
 *
 * Domain validation (UUIDs, business codes, MIME media types, upload tokens)
 * resides authoritatively in each owning microservice.
 */
import type { FastifyReply } from "fastify";
import { problem } from "./http.js";

const SID_RE = /^[A-Za-z0-9_-]{24,128}$/;

export function isValidSid(val: unknown): val is string {
  return typeof val === "string" && SID_RE.test(val);
}

export function isSafePathSegment(val: unknown): val is string {
  return (
    typeof val === "string" &&
    val.length > 0 &&
    val.length <= 128 &&
    val !== "." &&
    val !== ".." &&
    !val.includes("/") &&
    !val.includes("\\") &&
    !val.includes("\0")
  );
}

export function requireSafeSegment(reply: FastifyReply, val: unknown, label = "id"): val is string {
  if (!isSafePathSegment(val)) {
    void problem(reply, 400, "ERR_INVALID_PATH_PARAM", `Invalid ${label}`);
    return false;
  }
  return true;
}
