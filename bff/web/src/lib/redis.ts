/** Shared Redis clients for sessions, rate limiting, and SSE pub/sub. */
import { Redis } from "ioredis";
import { REDIS_URL } from "../config.js";

export const redis = new Redis(REDIS_URL);
export const subRedis = new Redis(REDIS_URL);
